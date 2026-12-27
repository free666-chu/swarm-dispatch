"""任务池：依赖 DAG、原子领取、超时回队、失败重试、断点续跑。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from . import config
from .models import (BLOCKED, DONE, FAILED, PENDING, RUNNING, Task)


class TaskPool:
    """线程安全的任务池。

    核心保证：
    - claim() 带锁 + 尝试号，同一任务不会被两个 Worker 同时领走；
    - 依赖没完成的任务不会出现在 ready_tasks() 里；
    - 每次状态变化都落盘，进程被杀后可以 load() 续跑。
    """

    def __init__(self, state_file: Path = config.STATE_FILE):
        self.state_file = Path(state_file)
        self._lock = threading.RLock()
        self.tasks: Dict[str, Task] = {}
        self.order: List[str] = []
        self.goal: Optional[str] = None

    # ---------- 装载 / 落盘 ----------
    def load(self) -> bool:
        if not self.state_file.exists():
            return False
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:
            return False
        self.order = data.get("order", [])
        self.tasks = {t["task_id"]: Task.from_dict(t) for t in data.get("tasks", [])}
        self.goal = data.get("goal")
        # 上次进程死在 RUNNING 状态的任务，回收成 PENDING 重新排队
        for t in self.tasks.values():
            if t.status == RUNNING:
                t.status = PENDING
                t.owner = None
        return True

    def save(self) -> None:
        with self._lock:
            payload = {
                "saved_at": time.time(),
                "order": self.order,
                "tasks": [self.tasks[i].to_dict() for i in self.order],
                "goal": self.goal,
            }
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.state_file)

    # ---------- 写入 ----------
    def add(self, tasks: List[Task]) -> None:
        with self._lock:
            for t in tasks:
                if t.task_id not in self.tasks:
                    self.tasks[t.task_id] = t
                    self.order.append(t.task_id)
            self.save()

    # ---------- 查询 ----------
    def get(self, task_id: str) -> Task:
        return self.tasks[task_id]

    def _deps_done(self, t: Task) -> bool:
        return all(
            self.tasks[d].status == DONE for d in t.deps if d in self.tasks
        )

    def _deps_failed(self, t: Task) -> bool:
        return any(
            self.tasks[d].status in (FAILED, BLOCKED)
            for d in t.deps
            if d in self.tasks
        )

    def ready_tasks(self) -> List[Task]:
        """依赖全完成、且自己处于 PENDING 的任务，按创建顺序返回。"""
        with self._lock:
            out = []
            for tid in self.order:
                t = self.tasks[tid]
                if t.status == PENDING and self._deps_done(t):
                    out.append(t)
            return out

    def failed_deps(self) -> List[Task]:
        """依赖已失败、本该被标记 BLOCKED 的任务。"""
        with self._lock:
            return [
                self.tasks[tid]
                for tid in self.order
                if self.tasks[tid].status == PENDING and self._deps_failed(self.tasks[tid])
            ]

    def is_finished(self) -> bool:
        with self._lock:
            return all(
                t.status in (DONE, FAILED, BLOCKED) for t in self.tasks.values()
            )

    # ---------- 状态流转 ----------
    def claim(self, task_id: str, owner: str) -> Optional[int]:
        """原子领取。返回本次尝试号；领不到返回 None。"""
        with self._lock:
            t = self.tasks[task_id]
            if t.status != PENDING or not self._deps_done(t):
                return None
            t.status = RUNNING
            t.owner = owner
            t.attempts += 1
            t.started_at = time.time()
            t.finished_at = None
            # 保留上一轮的错误原因（偷懒/超时），重试时 _strict_note 需要读它
            self.save()
            return t.attempts

    def is_current(self, task_id: str, attempt: int) -> bool:
        """该尝试号是否仍是当前有效执行（未被超时回收后重派）。"""
        with self._lock:
            t = self.tasks.get(task_id)
            return bool(t and t.status == RUNNING and t.attempts == attempt)

    def complete(self, task_id: str, attempt: int, answer: str,
                 votes: Optional[List[str]] = None,
                 consensus: Optional[float] = None) -> bool:
        """提交结果。attempt 不匹配说明是超时后被重派的旧结果，直接丢弃。"""
        with self._lock:
            t = self.tasks[task_id]
            if t.attempts != attempt or t.status != RUNNING:
                return False
            t.status = DONE
            t.answer = answer
            t.votes = votes or []
            t.consensus = consensus
            t.finished_at = time.time()
            t.error = None
            self.save()
            return True

    def retry(self, task_id: str, attempt: int, reason: str) -> bool:
        """失败/偷懒/超时回队。超次则判 FAILED。"""
        with self._lock:
            t = self.tasks[task_id]
            if t.attempts != attempt:
                return False
            t.error = reason
            t.finished_at = time.time()
            if t.attempts > config.MAX_RETRIES:
                t.status = FAILED
            else:
                t.status = PENDING
                t.owner = None
            self.save()
            return t.status == PENDING

    def mark_lazy(self, task_id: str) -> None:
        with self._lock:
            self.tasks[task_id].lazy_hits += 1
            self.save()

    def block_dependents(self) -> List[str]:
        """把依赖失败的任务标为 BLOCKED，返回被连带阻塞的任务 id。"""
        with self._lock:
            blocked = []
            for t in self.failed_deps():
                t.status = BLOCKED
                blocked.append(t.task_id)
            if blocked:
                self.save()
            return blocked

    # ---------- 统计 ----------
    def stats(self) -> Dict[str, object]:
        with self._lock:
            tasks = list(self.tasks.values())
            done = [t for t in tasks if t.status == DONE]
            durs = [t.duration for t in done if t.duration]
            return {
                "总数": len(tasks),
                "完成": len(done),
                "失败": len([t for t in tasks if t.status == FAILED]),
                "阻塞": len([t for t in tasks if t.status == BLOCKED]),
                "总尝试次数": sum(t.attempts for t in tasks),
                "偷懒命中": sum(t.lazy_hits for t in tasks),
                "平均耗时(s)": round(sum(durs) / len(durs), 2) if durs else 0,
            }
