"""配置对象：ClaudeAgentOptions / AgentDefinition / HookMatcher / 权限结果。

字段命名对齐 Claude Agent SDK（Python 版），并额外支持：
    provider  直接传入自定义 Provider（测试或私有网关）
    session_dir  会话记录目录（默认 ~/.agent_sdk/projects/<cwd>）
    max_tokens / temperature  非 Claude 模型需要显式控制预算
    auto_compact / compact_threshold  上下文过长时自动压缩
    shell  自定义 Bash 工具的执行方式（默认 Windows 用 PowerShell，其它用 bash）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Literal, Optional, Union

PermissionMode = Literal["default", "acceptEdits", "plan", "bypassPermissions"]


@dataclass
class AgentDefinition:
    """子智能体定义：Task 工具按 subagent_type 找到它。"""

    description: str
    prompt: str
    tools: Optional[List[str]] = None      # 不填 = 继承父级工具（去掉 Task，避免递归）
    model: Optional[str] = None            # 不填 = 继承父级模型


@dataclass
class HookMatcher:
    """matcher 缺省或为 None 表示匹配该事件的所有调用；PreToolUse/PostToolUse 时按工具名正则匹配。"""

    matcher: Optional[str] = None
    hooks: List[Callable] = field(default_factory=list)


@dataclass
class PermissionResultAllow:
    behavior: str = "allow"
    updated_input: Optional[dict] = None


@dataclass
class PermissionResultDeny:
    behavior: str = "deny"
    message: str = ""
    interrupt: bool = False


@dataclass
class ClaudeAgentOptions:
    # ---- 与 Claude Agent SDK 同名的核心选项 ----
    tools: Optional[List[str]] = None
    allowed_tools: List[str] = field(default_factory=list)
    disallowed_tools: List[str] = field(default_factory=list)
    system_prompt: Optional[Union[str, dict]] = None
    mcp_servers: Dict[str, Any] = field(default_factory=dict)
    permission_mode: PermissionMode = "default"
    continue_conversation: bool = False
    resume: Optional[str] = None
    max_turns: Optional[int] = None
    model: Optional[str] = None
    fallback_model: Optional[str] = None
    cwd: Optional[str] = None
    env: Dict[str, str] = field(default_factory=dict)
    max_thinking_tokens: Optional[int] = None
    hooks: Dict[str, List[HookMatcher]] = field(default_factory=dict)
    agents: Dict[str, AgentDefinition] = field(default_factory=dict)
    output_format: Optional[dict] = None
    fork_session: bool = False
    include_partial_messages: bool = False
    can_use_tool: Optional[Callable] = None

    # ---- 本框架扩展项 ----
    max_tokens: int = 8192
    temperature: Optional[float] = None
    session_dir: Optional[str] = None
    auto_compact: bool = True
    compact_threshold: int = 80
    shell: Optional[list] = None           # 例：["pwsh", "-NoProfile", "-Command"]
    provider: Any = None                   # 自定义 Provider 实例（跳过 model 路由）
    restrict_to_cwd: bool = False          # True 时 Read/Write/Edit/Glob/Grep 只能访问 cwd 内的路径