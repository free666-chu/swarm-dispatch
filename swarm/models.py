"""数据结构：任务、Worker 档案、答案、权限。"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

# 任务状态机
PENDING = "pending"
RUNNING = "running"
DONE = "done"
FAILED = "failed"
BLOCKED = "blocked"  # 依赖的任务失败了

# 权限点
PERM_READ = "read:notes"          # 读自己沙箱里的文件
PERM_READ_ALL = "read:all"        # 读别人沙箱里的文件（评审/汇总才需要）
PERM_WRITE = "write:notes"        # 写自己的沙箱
PERM_WRITE_FINAL = "write:final"  # 写正式交付目录
PERM_NET = "net:fetch"            # 允许联网抓取


@dataclass
class Task:
    task_id: str
    title: str
    role: str  # 需要什么角色执行
    instruction: str
    deps: List[str] = field(default_factory=list)
    required_perm: Optional[str] = None
    needs_vote: bool = False
    status: str = PENDING
    attempts: int = 0
    owner: Optional[str] = None
    answer: Optional[str] = None
    votes: List[str] = field(default_factory=list)
    consensus: Optional[float] = None
    lazy_hits: int = 0
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Task":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})

    @property
    def duration(self) -> Optional[float]:
        if self.started_at and self.finished_at:
            return round(self.finished_at - self.started_at, 2)
        return None


@dataclass
class AgentSpec:
    """一个 Worker 的档案：会什么角色、有哪些权限、用哪个温度、用哪个模型。"""

    name: str
    roles: List[str]
    perms: List[str]
    system_prompt: str
    temperature: float = 0.3
    model: Optional[str] = None  # None = 跟随全局主模型，可给每个 Agent 单独指定

    def can(self, perm: Optional[str]) -> bool:
        return perm is None or perm in self.perms


def new_id(prefix: str = "t") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6]}"
