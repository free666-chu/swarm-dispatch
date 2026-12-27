"""两道闸门：权限隔离（PermissionGuard）和反偷懒（LazyDetector）。"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config
from .models import PERM_READ, PERM_READ_ALL, PERM_WRITE, PERM_WRITE_FINAL, AgentSpec


class PermissionDenied(Exception):
    """越权访问。会被调度器捕获并记成安全事件。"""


class PermissionGuard:
    """按 Agent 档案里的 perms 放行；文件写入还必须落在自己的沙箱目录内。

    两层校验：
    1. 动作层：没有 write:notes 就不许写，没有 net:fetch 就不许联网；
    2. 路径层：即使有写权限，也只能写 sandbox/<agent_name>/ 下面，
       防止 A 智能体覆盖 B 的产出，也防止穿越到 D 盘其它目录。
    """

    def __init__(self, sandbox: Path = config.SANDBOX, allow_all: bool = False):
        self.sandbox = Path(sandbox).resolve()
        self.sandbox.mkdir(parents=True, exist_ok=True)
        self.allow_all = allow_all

    def _agent_dir(self, agent: str) -> Path:
        d = (self.sandbox / agent).resolve()
        if self.sandbox not in d.parents:
            raise PermissionDenied(f"{agent} 的沙箱目录越界")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write_note(self, spec: AgentSpec, filename: str, content: str) -> Path:
        if PERM_WRITE not in spec.perms and not self.allow_all:
            raise PermissionDenied(
                f"{spec.name} 没有 {PERM_WRITE} 权限，拒绝写入 {filename}"
            )
        safe = re.sub(r"[^\w\u4e00-\u9fa5.\-]", "_", filename)
        path = (self._agent_dir(spec.name) / safe).resolve()
        if self.sandbox not in path.parents:
            raise PermissionDenied(f"路径穿越被拦截: {path}")
        path.write_text(content, encoding="utf-8")
        return path

    def read_note(self, spec: AgentSpec, path: Path) -> str:
        """读文件。默认只能读自己沙箱：跨智能体读必须单独给 read:all。"""
        if self.allow_all:
            return Path(path).resolve().read_text(encoding="utf-8")
        if PERM_READ not in spec.perms and PERM_READ_ALL not in spec.perms:
            raise PermissionDenied(f"{spec.name} 没有读权限，拒绝读取")
        p = Path(path).resolve()
        own = (self.sandbox / spec.name).resolve()
        published = self.published_dir()
        if PERM_READ_ALL in spec.perms:
            allowed = [self.sandbox, published]
        else:
            allowed = [own, published]
        if not any(p == a or a in p.parents for a in allowed):
            scope = "沙箱外文件" if PERM_READ_ALL in spec.perms else "自己沙箱以外的文件（缺 read:all）"
            raise PermissionDenied(f"{spec.name} 试图读取{scope}: {p}")
        return p.read_text(encoding="utf-8")

    def published_dir(self) -> Path:
        # 跟着当前运行目录走（控制台每个会话一个运行目录），不能写死成某个全局路径
        d = (Path(config.RUN_DIR) / "published").resolve()
        d.mkdir(parents=True, exist_ok=True)
        if self.sandbox not in d.parents and d.parent != self.sandbox.parent:
            raise PermissionDenied("published 目录不在运行目录下")
        return d

    def publish_note(self, spec: AgentSpec, filename: str, content: str) -> Path:
        """写入正式交付目录，需要 write:final。"""
        if PERM_WRITE_FINAL not in spec.perms and not self.allow_all:
            raise PermissionDenied(f"{spec.name} 没有 {PERM_WRITE_FINAL} 权限，拒绝发布")
        if not content or not content.strip():
            raise PermissionDenied("空内容不允许发布")
        safe = re.sub(r"[^\w\u4e00-\u9fa5.\-]", "_", filename)
        path = (self.published_dir() / safe).resolve()
        if self.published_dir() not in path.parents:
            raise PermissionDenied(f"发布路径越界: {path}")
        path.write_text(content, encoding="utf-8")
        return path

    def check_perm(self, spec: AgentSpec, perm: Optional[str]) -> None:
        if self.allow_all:
            return
        if perm and perm not in spec.perms:
            raise PermissionDenied(f"{spec.name} 缺少权限 {perm}")


LAZY_PATTERNS = [
    "无法完成", "无法回答", "作为一个ai", "作为人工智能", "抱歉",
    "无法提供", "我不能", "请自行", "以上是全部", "仅供参考",
]


class LazyDetector:
    """识别“糊弄式回答”：太短、复读、套话、没给具体东西。

    返回 (是否偷懒, 原因)。命中后任务会带着更严格的指令重新排队。
    """

    def __init__(self, min_chars: int = config.MIN_ANSWER_CHARS):
        self.min_chars = min_chars

    def check(self, text: str, history: List[str]) -> Tuple[bool, str]:
        t = (text or "").strip()
        if not t:
            return True, "空回答"
        if len(t) < self.min_chars:
            return True, f"过短（{len(t)} < {self.min_chars} 字）"
        h = hashlib.md5(re.sub(r"\s+", "", t).encode()).hexdigest()
        if h in history:
            return True, "复读之前某一轮的回答"
        # 长文档只查空答/复读：几万字的方案不可能靠凑字数糊弄
        if len(t) > 3000:
            return False, ""
        low = t.lower()
        for p in LAZY_PATTERNS:
            if p in low and len(t) < self.min_chars * 2:
                return True, f"套话兜圈（命中“{p}”）"
        reason = self._repetition(t)
        return (True, reason) if reason else (False, "")

    @staticmethod
    def _repetition(t: str) -> str:
        """只抓“同一句复读到离谱”的情况，正常文档里的相似小标题不算。"""
        sents = [s.strip() for s in re.split(r"[。！？\n]", t) if len(s.strip()) >= 15]
        if len(sents) < 4:
            return ""
        top, cnt = Counter(sents).most_common(1)[0]
        if cnt >= 4 and cnt / len(sents) >= 0.4:
            return f"同一句重复 {cnt} 次"
        run = 1
        for a, b in zip(sents, sents[1:]):
            run = run + 1 if a == b else 1
            if run >= 3:
                return "连续复读同一句"
        return ""


def fingerprint(text: str) -> str:
    return hashlib.md5(re.sub(r"\s+", "", text or "").encode()).hexdigest()
