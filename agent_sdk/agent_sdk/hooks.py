"""钩子系统：在智能体循环的关键节点插入回调。

支持的事件（与 Claude Agent SDK 同名）：
    PreToolUse          工具调用前；可返回 permissionDecision: allow / deny / ask
    PostToolUse         工具调用后
    UserPromptSubmit    用户提交提示词后、模型调用前；可 block
    Stop                模型准备结束回答时；可 block 让循环继续
    SubagentStop        子智能体结束时
    SessionStart        会话开始
    SessionEnd          会话结束
    PreCompact          上下文压缩前
    Notification        预留

回调签名（同步或 async 均可，按参数个数自动适配）：
    async def hook(input_data: dict, tool_use_id: str | None, context: HookContext) -> dict

返回值（dict，全部可选）：
    {"decision": "block", "reason": "..."}
    {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                            "permissionDecision": "allow" | "deny" | "ask",
                            "permissionDecisionReason": "..."}}
    {"continue": False, "stopReason": "..."}
    {"systemMessage": "..."}
"""
from __future__ import annotations

import inspect
import re
from dataclasses import dataclass, field
from typing import Any, List, Optional

from .options import HookMatcher


@dataclass
class HookContext:
    session_id: str = ""
    cwd: str = ""
    options: Any = None


@dataclass
class HookOutcome:
    blocked: bool = False
    reason: str = ""
    permission: Optional[str] = None      # allow | deny | ask | None
    system_messages: List[str] = field(default_factory=list)
    stop: bool = False


def _normalize(matchers) -> List[HookMatcher]:
    out: List[HookMatcher] = []
    for m in matchers or []:
        if isinstance(m, HookMatcher):
            out.append(m)
        elif callable(m):
            out.append(HookMatcher(matcher=None, hooks=[m]))
        elif isinstance(m, dict):
            out.append(HookMatcher(matcher=m.get("matcher"), hooks=list(m.get("hooks") or [])))
        elif isinstance(m, (list, tuple)):
            out.append(HookMatcher(matcher=None, hooks=list(m)))
    return out


def _matches(matcher: Optional[str], tool_name: Optional[str]) -> bool:
    if not matcher or matcher == "*":
        return True
    if not tool_name:
        return True
    try:
        return re.search(matcher, tool_name) is not None
    except re.error:
        return matcher == tool_name


def _arity(fn) -> int:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return 3
    n = 0
    for p in sig.parameters.values():
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD):
            n += 1
        elif p.kind == p.VAR_POSITIONAL:
            return 3
    return n


def _absorb(outcome: HookOutcome, res: Any) -> None:
    if not isinstance(res, dict):
        return
    if res.get("systemMessage"):
        outcome.system_messages.append(str(res["systemMessage"]))
    if res.get("continue") is False:
        outcome.stop = True
        outcome.reason = outcome.reason or str(res.get("stopReason") or "hook stopped")
    dec = res.get("decision")
    if dec == "block":
        outcome.blocked = True
        outcome.reason = str(res.get("reason") or outcome.reason or "blocked by hook")
    elif dec == "approve":
        outcome.permission = "allow"
    hso = res.get("hookSpecificOutput")
    if isinstance(hso, dict):
        pd = hso.get("permissionDecision")
        if pd in ("allow", "deny", "ask"):
            outcome.permission = pd
            if hso.get("permissionDecisionReason"):
                outcome.reason = str(hso["permissionDecisionReason"])


async def run_hooks(options: Any, event: str, payload: dict, tool_name: Optional[str] = None,
                    context: Optional[HookContext] = None) -> HookOutcome:
    outcome = HookOutcome()
    hooks = getattr(options, "hooks", None) or {}
    for m in _normalize(hooks.get(event)):
        if not _matches(m.matcher, tool_name):
            continue
        for fn in m.hooks:
            data = dict(payload)
            data.setdefault("hook_event_name", event)
            try:
                n = _arity(fn)
                if n >= 3:
                    res = fn(data, payload.get("tool_use_id"), context)
                elif n == 2:
                    res = fn(data, payload.get("tool_use_id"))
                elif n == 1:
                    res = fn(data)
                else:
                    res = fn()
                if inspect.isawaitable(res):
                    res = await res
            except Exception as e:  # noqa: BLE001
                outcome.system_messages.append(f"Hook {event} 执行出错: {type(e).__name__}: {e}")
                continue
            _absorb(outcome, res)
    return outcome