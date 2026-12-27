"""agent_sdk —— 仿 Claude Agent SDK 的多模型通用 Agent 框架。

快速开始：
    from agent_sdk import query, ClaudeAgentOptions, AssistantMessage, TextBlock, ResultMessage

    async for msg in query("把当前目录的 TODO 整理成 README",
                           options=ClaudeAgentOptions(model="deepseek/deepseek-chat",
                                                      permission_mode="acceptEdits")):
        if isinstance(msg, AssistantMessage):
            for b in msg.content:
                if isinstance(b, TextBlock): print(b.text)
        elif isinstance(msg, ResultMessage):
            print(msg.result, msg.usage)
"""
from .client import ClaudeSDKClient, query
from .hooks import HookContext, HookOutcome, run_hooks
from .mcp import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from .options import (
    AgentDefinition,
    ClaudeAgentOptions,
    HookMatcher,
    PermissionMode,
    PermissionResultAllow,
    PermissionResultDeny,
)
from .permissions import matches_any, pattern_matches
from .providers import (
    AnthropicProvider,
    LLMResponse,
    LiteLLMProvider,
    OpenAICompatProvider,
    Provider,
    ProviderError,
    ResolvedModel,
    ToolCall,
    load_dotenv,
    resolve_model,
)
from .session import SessionStore, list_sessions, sessions_dir
from .types import (
    AssistantMessage,
    ContentBlock,
    Message,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    TurnMessage,
    UserMessage,
)

__version__ = "0.1.0"

__all__ = [
    "query", "ClaudeSDKClient",
    "ClaudeAgentOptions", "AgentDefinition", "HookMatcher", "PermissionMode",
    "PermissionResultAllow", "PermissionResultDeny",
    "tool", "create_sdk_mcp_server", "SdkMcpTool", "McpSdkServerConfig",
    "HookContext", "HookOutcome", "run_hooks",
    "resolve_model", "load_dotenv", "Provider", "ProviderError", "ResolvedModel",
    "OpenAICompatProvider", "AnthropicProvider", "LiteLLMProvider",
    "LLMResponse", "ToolCall",
    "SystemMessage", "UserMessage", "AssistantMessage", "ResultMessage",
    "TextBlock", "ThinkingBlock", "ToolUseBlock", "ToolResultBlock", "TurnMessage", "Message", "ContentBlock",
    "SessionStore", "list_sessions", "sessions_dir",
    "matches_any", "pattern_matches",
    "__version__",
]