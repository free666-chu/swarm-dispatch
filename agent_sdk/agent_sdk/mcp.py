"""进程内自定义工具（对应 Claude Agent SDK 的 @tool / create_sdk_mcp_server）。

用法：
    from agent_sdk import tool, create_sdk_mcp_server, ClaudeAgentOptions

    @tool("add", "两个数相加", {"type": "object",
                               "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                               "required": ["a", "b"]})
    def add(args):
        return {"content": [{"type": "text", "text": str(args["a"] + args["b"])}]}

    server = create_sdk_mcp_server("math", "1.0.0", [add])
    options = ClaudeAgentOptions(mcp_servers={"math": server}, allowed_tools=["mcp__math__add"])
模型侧看到的工具名是  mcp__<server_key>__<tool_name>。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, List


@dataclass
class SdkMcpTool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict], Any]


@dataclass
class McpSdkServerConfig:
    name: str
    version: str = "1.0.0"
    tools: List[SdkMcpTool] = field(default_factory=list)


def tool(name: str, description: str, input_schema: dict):
    """装饰器：把普通函数（同步/异步都可以）变成可注册的工具。"""

    def deco(fn: Callable) -> SdkMcpTool:
        return SdkMcpTool(name=name, description=description,
                          input_schema=input_schema or {"type": "object", "properties": {}},
                          handler=fn)

    return deco


def create_sdk_mcp_server(name: str, version: str = "1.0.0",
                          tools: List[SdkMcpTool] | None = None) -> McpSdkServerConfig:
    return McpSdkServerConfig(name=name, version=version, tools=list(tools or []))