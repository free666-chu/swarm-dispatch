"""会话持久化：每轮对话逐行写 JSONL，支持 resume / fork / 摘要压缩。

目录：~/.agent_sdk/projects/<cwd 转义>/<session_id>.jsonl
可用环境变量 AGENT_SDK_HOME 或 options.session_dir 改位置。

记录类型：
    {"type": "message", "role": "user"|"assistant", "blocks": [...]}
    {"type": "result", ...ResultMessage 字段}
    {"type": "summary", "text": "..."}      压缩后旧消息被摘要取代
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, List, Optional

from .types import (
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    TurnMessage,
)


def agent_sdk_home() -> Path:
    return Path(os.environ.get("AGENT_SDK_HOME") or (Path.home() / ".agent_sdk")).expanduser()


def _slug(cwd: Path) -> str:
    s = str(cwd.resolve())
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-")
    return (s[-60:] or "root").lower()


def sessions_dir(cwd, base_dir: Optional[str] = None) -> Path:
    if base_dir:
        return Path(base_dir).expanduser().resolve()
    return agent_sdk_home() / "projects" / _slug(Path(cwd))


def new_session_id() -> str:
    return uuid.uuid4().hex


# ---------------------------------------------------------------- 块序列化
def block_to_dict(b: Any) -> dict:
    if isinstance(b, TextBlock):
        return {"type": "text", "text": b.text}
    if isinstance(b, ThinkingBlock):
        return {"type": "thinking", "thinking": b.thinking, "signature": b.signature}
    if isinstance(b, ToolUseBlock):
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    if isinstance(b, ToolResultBlock):
        content = b.content if isinstance(b.content, str) else json.dumps(b.content, ensure_ascii=False, default=str)
        return {"type": "tool_result", "tool_use_id": b.tool_use_id,
                "content": content, "is_error": bool(b.is_error)}
    return {"type": "text", "text": str(b)}


def block_from_dict(d: dict) -> Any:
    if not isinstance(d, dict):
        return TextBlock(str(d))
    kind = d.get("type")
    if kind == "text":
        return TextBlock(str(d.get("text") or ""))
    if kind == "thinking":
        return ThinkingBlock(str(d.get("thinking") or ""), str(d.get("signature") or ""))
    if kind == "tool_use":
        return ToolUseBlock(str(d.get("id") or ""), str(d.get("name") or ""),
                            d.get("input") if isinstance(d.get("input"), dict) else {})
    if kind == "tool_result":
        return ToolResultBlock(str(d.get("tool_use_id") or ""), d.get("content") or "",
                               bool(d.get("is_error")))
    return None


class SessionStore:
    def __init__(self, cwd, session_id: Optional[str] = None, base_dir: Optional[str] = None):
        self.cwd = Path(cwd).resolve()
        self.dir = sessions_dir(self.cwd, base_dir)
        self.session_id = session_id or new_session_id()
        self.path = self.dir / f"{self.session_id}.jsonl"

    def append(self, record: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        rec = {"ts": round(time.time(), 3), **{k: v for k, v in record.items() if k != "ts"}}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def append_turn(self, turn: TurnMessage) -> None:
        self.append({"type": "message", "role": turn.role,
                     "blocks": [block_to_dict(b) for b in turn.blocks]})

    def rewrite(self, records: List[dict]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            for r in records:
                rec = {"ts": round(time.time(), 3), **{k: v for k, v in r.items() if k != "ts"}}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def read_records(self) -> List[dict]:
        return read_records(self.path)

    def load_history(self) -> List[TurnMessage]:
        return history_from_records(self.read_records())


def read_records(path: Path) -> List[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out: List[dict] = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def history_from_records(records: List[dict]) -> List[TurnMessage]:
    history: List[TurnMessage] = []
    for rec in records:
        kind = rec.get("type")
        if kind == "summary":
            summary = str(rec.get("text") or "")
            history = [
                TurnMessage("user", [TextBlock("（早前对话摘要）\n" + summary)]),
                TurnMessage("assistant", [TextBlock("明白，我已了解早前进展，继续。")]),
            ]
        elif kind == "message":
            blocks = []
            for b in rec.get("blocks") or []:
                blk = block_from_dict(b)
                if blk is not None:
                    blocks.append(blk)
            if blocks:
                history.append(TurnMessage(rec.get("role") or "user", blocks))
    return history


def session_file(cwd, session_id: str, base_dir: Optional[str] = None) -> Path:
    return sessions_dir(cwd, base_dir) / f"{session_id}.jsonl"


def latest_session_id(cwd, base_dir: Optional[str] = None) -> Optional[str]:
    d = sessions_dir(cwd, base_dir)
    if not d.is_dir():
        return None
    files = sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0].stem if files else None


def list_sessions(cwd=None, base_dir: Optional[str] = None) -> List[dict]:
    """列出某个工作目录下的历史会话（按最近修改时间倒序）。"""
    d = sessions_dir(Path(cwd or os.getcwd()), base_dir)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True):
        recs = read_records(p)
        preview = ""
        n_msg = 0
        n_tools = 0
        for rec in recs:
            if rec.get("type") != "message":
                continue
            n_msg += 1
            blocks = rec.get("blocks") or []
            if rec.get("role") == "user" and not preview:
                texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
                if texts:
                    preview = " ".join(texts)[:80]
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    n_tools += 1
        out.append({
            "session_id": p.stem,
            "path": str(p),
            "mtime": p.stat().st_mtime,
            "messages": n_msg,
            "tool_calls": n_tools,
            "preview": preview,
        })
    return out