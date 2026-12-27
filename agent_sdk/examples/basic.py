"""最小示例：一条需求 → 模型自己用工具完成。先设置好模型和 API Key：

    PowerShell:
        $env:AGENT_SDK_MODEL = "deepseek/deepseek-chat"
        $env:DEEPSEEK_API_KEY = "sk-..."
        python examples/basic.py "在当前目录写 hello.py 并运行它"
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent_sdk import (  # noqa: E402
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    TextBlock,
    ThinkingBlock,
    ToolUseBlock,
    UserMessage,
    query,
)


async def main() -> None:
    prompt = " ".join(sys.argv[1:]) or "查看当前目录有哪些文件，挑一个最大的，告诉我它有多少行、用了哪些函数。"
    options = ClaudeAgentOptions(
        cwd=str(Path(__file__).resolve().parent),
        permission_mode="acceptEdits",
        allowed_tools=["Bash"],
        max_turns=12,
    )
    async for msg in query(prompt, options):
        if isinstance(msg, AssistantMessage):
            for b in msg.content:
                if isinstance(b, TextBlock) and b.text.strip():
                    print("助手>", b.text)
                elif isinstance(b, ThinkingBlock) and b.thinking.strip():
                    print("[思考]", b.thinking[:200])
                elif isinstance(b, ToolUseBlock):
                    print(f"[工具] {b.name} {str(b.input)[:160]}")
        elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
            for b in msg.content:
                print("  ↳", str(getattr(b, "content", ""))[:200])
        elif isinstance(msg, ResultMessage):
            u = msg.usage or {}
            print(f"\n完成={not msg.is_error} 轮数={msg.num_turns} "
                  f"耗时={msg.duration_ms / 1000:.1f}s tokens={u.get('input_tokens')}/{u.get('output_tokens')}")


if __name__ == "__main__":
    asyncio.run(main())