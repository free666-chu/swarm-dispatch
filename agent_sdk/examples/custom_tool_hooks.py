"""进阶示例：自定义工具（@tool + create_sdk_mcp_server）、钩子（Hooks）、权限回调、子智能体。

用法（PowerShell）：
    $env:AGENT_SDK_MODEL = "deepseek/deepseek-chat"
    $env:DEEPSEEK_API_KEY = "sk-..."
    python examples/custom_tool_hooks.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent_sdk import (  # noqa: E402
    AgentDefinition,
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    UserMessage,
    create_sdk_mcp_server,
    tool,
)


# 1) 自定义工具：模型侧名字是 mcp__calc__compound_interest
@tool(
    "compound_interest",
    "复利计算：principal 本金，rate 年利率(小数)，years 年数，返回本息合计（保留 2 位小数）",
    {
        "type": "object",
        "properties": {
            "principal": {"type": "number"},
            "rate": {"type": "number"},
            "years": {"type": "number"},
        },
        "required": ["principal", "rate", "years"],
    },
)
def compound_interest(args: dict) -> dict:
    total = args["principal"] * (1 + args["rate"]) ** args["years"]
    return {"content": [{"type": "text", "text": f"本息合计 {total:.2f} 元"}]}


calc_server = create_sdk_mcp_server("calc", "1.0.0", [compound_interest])


# 2) 钩子：记录每次写文件，并拒绝删除类命令
written_files = []


def on_post_tool_use(input_data: dict, tool_use_id, context: HookContext) -> dict:
    if input_data["tool_name"] == "Write":
        written_files.append(input_data["tool_input"].get("file_path"))
    return {}


def guard_bash(input_data: dict) -> dict:
    cmd = str(input_data.get("tool_input", {}).get("command", ""))
    bad = ("rm ", "del ", "remove-item", "rmdir", "format ")
    if any(b in cmd.lower() for b in bad):
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "示例钩子：禁止删除类命令",
        }}
    return {}


# 3) 权限回调：写操作一律询问这个函数
async def can_use_tool(tool_name: str, input_data: dict, context) -> object:
    if tool_name in ("Write", "Edit"):
        return PermissionResultAllow()
    if tool_name == "Bash":
        return PermissionResultDeny(message="这个演示不开放 Bash")
    return PermissionResultAllow()


async def main() -> None:
    options = ClaudeAgentOptions(
        cwd=str(Path.cwd()),
        permission_mode="default",          # 默认模式下：只读工具自动放行，写工具走 can_use_tool
        can_use_tool=can_use_tool,
        mcp_servers={"calc": calc_server},
        allowed_tools=["mcp__calc__compound_interest"],
        hooks={
            "PostToolUse": [{"matcher": "Write", "hooks": [on_post_tool_use]}],
            "PreToolUse": [{"matcher": "Bash", "hooks": [guard_bash]}],
        },
        agents={
            "reviewer": AgentDefinition(
                description="代码审阅员",
                prompt="你只做代码审阅：指出 bug、边界条件和改进点，不修改文件。",
                tools=["Read", "Glob", "Grep"],
            )
        },
        max_turns=10,
    )

    prompt = ("本金 10000 元，年利率 5%，存 3 年，复利是多少？用 compound_interest 工具算。"
              "然后把结果写进 result.md（一句话即可）。")

    async with ClaudeSDKClient(options) as client:
        await client.query(prompt)
        async for msg in client.receive_response():
            if isinstance(msg, AssistantMessage):
                for b in msg.content:
                    if isinstance(b, TextBlock) and b.text.strip():
                        print("助手>", b.text)
                    elif isinstance(b, ToolUseBlock):
                        print(f"[工具] {b.name} {str(b.input)[:120]}")
            elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
                for b in msg.content:
                    print("  ↳", str(getattr(b, "content", ""))[:160])
            elif isinstance(msg, ResultMessage):
                print(f"\n[结束] 成功={not msg.is_error} 轮数={msg.num_turns} "
                      f"耗时={msg.duration_ms / 1000:.1f}s")
        info = await client.get_server_info()
        print("会话信息:", info["session_id"], info["model"], info["permission_mode"])
    print("Write 钩子记录到的文件:", written_files)


if __name__ == "__main__":
    asyncio.run(main())