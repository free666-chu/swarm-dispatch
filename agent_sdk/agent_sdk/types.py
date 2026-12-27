"""消息与内容块类型 —— 对外命名与 Claude Agent SDK 保持一致。

对外消息（query / client 产出）：
    SystemMessage   会话级提示（subtype: init / warning / error / compact ...）
    UserMessage     工具结果（content 为 ToolResultBlock 列表）或用户文本
    AssistantMessage 模型这一轮说的话（TextBlock / ThinkingBlock / ToolUseBlock）
    ResultMessage   一轮结束时的统计与结果

内部历史（发给模型用）：
    TurnMessage      role + blocks 的简单容器
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional, Union


@dataclass
class TextBlock:
    text: str


@dataclass
class ThinkingBlock:
    thinking: str
    signature: str = ""


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict


@dataclass
class ToolResultBlock:
    tool_use_id: str
    content: Any = ""
    is_error: bool = False


ContentBlock = Union[TextBlock, ThinkingBlock, ToolUseBlock, ToolResultBlock]


@dataclass
class SystemMessage:
    subtype: str
    data: dict = field(default_factory=dict)


@dataclass
class UserMessage:
    content: Any  # str，或 list[TextBlock | ToolResultBlock]


@dataclass
class AssistantMessage:
    content: list
    model: str = ""


@dataclass
class ResultMessage:
    subtype: str
    duration_ms: int = 0
    duration_api_ms: int = 0
    is_error: bool = False
    num_turns: int = 0
    session_id: str = ""
    total_cost_usd: Optional[float] = None
    usage: dict = field(default_factory=dict)
    result: Optional[str] = None
    stop_reason: Optional[str] = None


Message = Union[SystemMessage, UserMessage, AssistantMessage, ResultMessage]


@dataclass
class TurnMessage:
    """内部历史里的一轮：role 为 'user' 或 'assistant'。"""

    role: Literal["user", "assistant"]
    blocks: list = field(default_factory=list)