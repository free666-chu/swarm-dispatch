"""权限规则：allowed_tools / disallowed_tools 的匹配。

支持写法（与 Claude Code 一致）：
    "Bash"                 精确匹配工具名
    "Bash(git diff:*)"     命令以 "git diff" 开头
    "Bash(npm run test:*)" 同上
    "Read(src/**)"         路径通配（fnmatch）
    "Edit"                 所有 Edit 调用
    "mcp__math__add"       自定义 MCP 工具
    "*"                    全部
"""
from __future__ import annotations

import fnmatch
from typing import Any, Iterable


def _primary_target(input_data: dict) -> str:
    for key in ("command", "file_path", "path", "url", "query", "pattern", "notebook_path"):
        v = input_data.get(key)
        if isinstance(v, str):
            return v
    return ""


def pattern_matches(spec: str, tool_name: str, input_data: dict) -> bool:
    spec = (spec or "").strip()
    if not spec:
        return False
    if spec == "*":
        return True
    if "(" in spec and spec.endswith(")"):
        base, inner = spec[:-1].split("(", 1)
        if base.strip() != tool_name:
            return False
        inner = inner.strip()
        target = _primary_target(input_data or {})
        # "cmd:*" / "cmd:" → 前缀匹配
        suffix_prefix = inner.endswith(":*") or inner.endswith(": *")
        if suffix_prefix:
            inner = inner[:-2].strip()
        elif inner.endswith(":"):
            inner = inner[:-1].strip()
        if suffix_prefix or inner.endswith("*") or "?" in inner or "[" in inner:
            if fnmatch.fnmatch(target, inner):
                return True
            if not inner.endswith("*") and fnmatch.fnmatch(target, inner + "*"):
                return True
            return False
        if target == inner:
            return True
        return target.startswith(inner + " ") or target.startswith(inner + "/") or target.startswith(inner + "\\")
    return spec == tool_name


def matches_any(specs: Iterable[str] | None, tool_name: str, input_data: Any) -> bool:
    if not specs:
        return False
    data = input_data if isinstance(input_data, dict) else {}
    return any(pattern_matches(str(s), tool_name, data) for s in specs)