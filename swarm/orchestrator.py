"""调度器：蜂群的心脏。派单、并发、超时回收、失败重试、投票、落盘。

设计要点
- 同一任务同一时刻只能被一个 Worker 领走（claim 带尝试号）；
- 任务超时不会杀死线程（Python 没法强杀），但旧结果会因为尝试号对不上被丢弃；
- 依赖失败的下游任务标 BLOCKED，不会无声消失。
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Dict, List, Optional, Set, Tuple

from . import config
from .guard import LazyDetector, PermissionDenied, PermissionGuard, fingerprint
from .judge import aggregate
from .models import DONE, PERM_WRITE, PERM_WRITE_FINAL, RUNNING, AgentSpec, Task
from .pool import TaskPool
from .telemetry import EventLog
from .workers import run_task


class Orchestrator:
    def __init__(self, pool: TaskPool, specs: List[AgentSpec],
                 events: EventLog, guard: PermissionGuard,
                 judge_spec: Optional[AgentSpec] = None):
        self.pool = pool
        self.specs = specs
        self.events = events
        self.guard = guard
        self.judge_spec = judge_spec or specs[-1]
        self.detector = LazyDetector()
        self._seen: Dict[str, Set[str]] = {}
        self._lock = threading.Lock()

    # ---------- 选人 ----------
    def _busy(self) -> Dict[str, int]:
        load: Dict[str, int] = {}
        for t in self.pool.tasks.values():
            if t.status == RUNNING and t.owner:
                load[t.owner] = load.get(t.owner, 0) + 1
        return load

    def choose_worker(self, task: Task, load: Dict[str, int],
                      ignore_perm: bool = False) -> Optional[AgentSpec]:
        """角色对得上、权限够、当前没被占满的 Worker 里挑最闲的。

        ignore_perm=True 是降级模式：没人有这个权限时先把活派出去，
        写入动作会被 guard 拦掉，只损失落盘，不损失任务结果。
        """
        cands = [
            s for s in self.specs
            if task.role in s.roles and (ignore_perm or s.can(task.required_perm))
        ]
        if not cands:
            return None
        cands.sort(key=lambda s: load.get(s.name, 0))
        if load.get(cands[0].name, 0) >= config.MAX_CONCURRENCY:
            return None
        return cands[0]

    # ---------- 上下文 ----------
    # 不同角色需要看到的上游详略不同：评审要看全，汇总要全，执行只要摘要
    CONTEXT_LIMIT = {"critic": 5000, "recorder": 8000, "planner": 2000}

    def _upstream(self, task: Task) -> str:
        limit = self.CONTEXT_LIMIT.get(task.role, 1200)
        chunks = []
        for d in task.deps:
            dep = self.pool.tasks.get(d)
            if not dep or not dep.answer:
                continue
            body = dep.answer
            if len(body) > limit:
                body = body[:limit] + f"\n……（原文过长已截断，原长 {len(dep.answer)} 字）"
            chunks.append(f"■ {dep.title}（{d}）：\n{body}")
        return "\n\n".join(chunks)

    def _strict_note(self, task: Task) -> str:
        if task.attempts <= 1:
            return ""
        return (
            f"你上一轮的回答被判为敷衍（{task.error}）。本次必须："
            "给出不少于 3 条具体措施，每条带明确参数、步骤或数值；禁止套话和复述。"
        )

    # ---------- 单个任务执行（跑在子线程里） ----------
    def _execute(self, task_id: str, spec: AgentSpec, attempt: int) -> None:
        task = self.pool.get(task_id)
        upstream = self._upstream(task)
        note = self._strict_note(task)

        try:
            if task.needs_vote:
                # 每次投票换一个立场，否则三票会高度雷同，表决失去意义
                angles = [
                    "本次请从【稳健优先】的角度作答：宁可保守，优先可用性和可维护性。",
                    "本次请从【性能优先】的角度作答：接受更高复杂度，追求效率与体验上限。",
                    "本次请从【成本优先】的角度作答：在人力/时间/合规约束下给最省事的方案。",
                ]
                votes: List[str] = []
                for i in range(config.VOTE_ROUNDS):
                    if not self.pool.is_current(task_id, attempt):
                        return  # 超时后的旧线程，停止白烧 token
                    angle = angles[i % len(angles)]
                    votes.append(run_task(spec, task, upstream, f"{note}\n{angle}".strip()))
                if not self.pool.is_current(task_id, attempt):
                    return  # 表决完成前被回收，不再叫裁判、不写 vote 事件
                answer, score, picked = aggregate(task, votes, self.judge_spec)
                self.events.write(
                    "vote", task=task_id, rounds=len(votes),
                    consensus=score, picked=picked,
                    lengths=[len(v) for v in votes],
                )
            else:
                votes, score = [], None
                answer = run_task(spec, task, upstream, note)

            # 超时后被重派的旧线程：结果一律丢弃，不再落盘 / 写事件 / 打回
            if not self.pool.is_current(task_id, attempt):
                return

            # 反偷懒闸门
            with self._lock:
                hist = self._seen.setdefault(task_id, set())
            lazy, why = self.detector.check(answer, list(hist))
            if lazy:
                self.pool.mark_lazy(task_id)
                self.events.write("lazy", task=task_id, owner=spec.name, reason=why)
                self.pool.retry(task_id, attempt, f"偷懒:{why}")
                return
            with self._lock:
                hist.add(fingerprint(answer))

            # 权限闸门 + 产出落盘
            if PERM_WRITE in spec.perms:
                try:
                    path = self.guard.write_note(
                        spec, f"{task_id}_{task.title}.md",
                        f"# {task.title}\n\n- 执行者：{spec.name}\n- 尝试次数：{attempt}\n\n{answer}\n",
                    )
                    self.events.write("artifact", task=task_id, path=str(path))
                except PermissionDenied as e:
                    self.events.write("security", task=task_id, detail=str(e))
            else:
                self.events.write("no_write_perm", task=task_id, owner=spec.name)

            # 汇总任务额外发布到正式交付目录（需要 write:final）
            if task.role == "recorder" and PERM_WRITE_FINAL in spec.perms:
                try:
                    pub = self.guard.publish_note(
                        spec, f"最终方案_{task_id}.md", answer
                    )
                    self.events.write("published", task=task_id, path=str(pub))
                except PermissionDenied as e:
                    self.events.write("security", task=task_id, detail=str(e))

            if self.pool.complete(task_id, attempt, answer, votes, score):
                self.events.write("done", task=task_id, owner=spec.name,
                                  chars=len(answer), attempt=attempt)
        except PermissionDenied as e:
            self.events.write("security", task=task_id, owner=spec.name, detail=str(e))
            self.pool.retry(task_id, attempt, f"权限被拒:{e}")
        except Exception as e:  # 模型报错、网络抖动
            self.events.write("worker_error", task=task_id, owner=spec.name,
                              detail=f"{type(e).__name__}: {e}"[:300])
            ok = self.pool.retry(task_id, attempt, f"{type(e).__name__}")
            if ok:
                time.sleep(min(config.RETRY_BACKOFF * attempt, 5))

    # ---------- 主循环 ----------
    def run(self) -> None:
        pending_futures: Dict[object, Tuple[str, int, float]] = {}
        self.events.write("run_start", tasks=len(self.pool.tasks),
                          concurrency=config.MAX_CONCURRENCY)
        with ThreadPoolExecutor(max_workers=config.MAX_CONCURRENCY) as ex:
            while True:
                for tid in self.pool.block_dependents():
                    self.events.write("blocked", task=tid)

                if self.pool.is_finished():
                    break

                # 派单：把能跑的任务铺满并发槽
                while len(pending_futures) < config.MAX_CONCURRENCY:
                    load = self._busy()
                    picked = None
                    for t in self.pool.ready_tasks():
                        spec = self.choose_worker(t, load)
                        if spec:
                            picked = (t, spec, False)
                            break
                    if not picked:  # 降级：没人有该权限，先派活，写入交给 guard 拦
                        for t in self.pool.ready_tasks():
                            spec = self.choose_worker(t, load, ignore_perm=True)
                            if spec:
                                picked = (t, spec, True)
                                break
                    if not picked:
                        break
                    task, spec, relaxed = picked
                    if relaxed:
                        self.events.write("perm_relaxed", task=task.task_id,
                                          need=task.required_perm, owner=spec.name)
                    attempt = self.pool.claim(task.task_id, spec.name)
                    if attempt is None:
                        continue
                    self.events.write("dispatch", task=task.task_id,
                                      owner=spec.name, attempt=attempt)
                    fut = ex.submit(self._execute, task.task_id, spec, attempt)
                    pending_futures[fut] = (task.task_id, attempt, time.time())

                if not pending_futures:
                    blocked = self.pool.block_dependents()
                    if not blocked and not self.pool.is_finished():
                        self.events.write("stall", ready=len(self.pool.ready_tasks()))
                    break

                done, _ = wait(list(pending_futures), timeout=1,
                               return_when=FIRST_COMPLETED)
                for f in done:
                    pending_futures.pop(f, None)

                # 超时回收：旧线程继续跑，但结果会被尝试号挡掉
                now = time.time()
                for f, (tid, attempt, started) in list(pending_futures.items()):
                    if now - started > config.TASK_TIMEOUT:
                        self.events.write("timeout", task=tid,
                                          seconds=round(now - started, 1))
                        self.pool.retry(tid, attempt, "超时")
                        pending_futures.pop(f, None)

        self.events.write("run_end", **self.pool.stats())
