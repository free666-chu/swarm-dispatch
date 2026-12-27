"""命令行入口：python -m agent_sdk "你的需求" --model deepseek/deepseek-chat"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import List, Optional

from .client import ClaudeSDKClient, query
from .options import ClaudeAgentOptions
from .providers import LLMResponse, load_dotenv
from .session import list_sessions
from .types import (
    AssistantMessage,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)


def _one_line(s: str, n: int = 220) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _short_input(name: str, data: dict) -> str:
    if name in ("Write", "Edit") and isinstance(data, dict):
        fp = data.get("file_path") or data.get("path") or ""
        extra = ""
        if name == "Write":
            extra = f", {len(str(data.get('content') or ''))} 字符"
        return f"{fp}{extra}"
    return _one_line(json.dumps(data, ensure_ascii=False, default=str), 160)


def print_message(msg, show_thinking: bool = False) -> None:
    if isinstance(msg, SystemMessage):
        if msg.subtype == "init":
            d = msg.data
            print(f"[init] provider={d.get('provider')} model={d.get('model')} "
                  f"cwd={d.get('cwd')}\nsession={d.get('session_id')} mode={d.get('permission_mode')} "
                  f"tools={','.join(d.get('tools') or [])}")
            for w in d.get("warnings") or []:
                print(f"[warn] {w}")
        elif msg.subtype == "compact":
            print("\n[compact] 上下文已压缩为摘要")
        else:
            print(f"[{msg.subtype}] {_one_line(json.dumps(msg.data, ensure_ascii=False, default=str), 500)}")
    elif isinstance(msg, AssistantMessage):
        for b in msg.content:
            if isinstance(b, TextBlock):
                if b.text.strip():
                    print(f"\n助手> {b.text}")
            elif isinstance(b, ThinkingBlock):
                if show_thinking and b.thinking.strip():
                    print(f"\n[思考] {_one_line(b.thinking, 400)}")
            elif isinstance(b, ToolUseBlock):
                print(f"\n[工具] {b.name}({_short_input(b.name, b.input)})")
    elif isinstance(msg, UserMessage):
        content = msg.content
        if isinstance(content, list):
            for b in content:
                if isinstance(b, ToolResultBlock):
                    flag = "ERR" if b.is_error else "OK "
                    print(f"   [{flag}] {_one_line(str(b.content), 220)}")
    elif isinstance(msg, ResultMessage):
        u = msg.usage or {}
        cost = "" if msg.total_cost_usd is None else f" cost=${msg.total_cost_usd:.4f}"
        print(f"\n[result] {msg.subtype} error={msg.is_error} turns={msg.num_turns} "
              f"{msg.duration_ms / 1000:.1f}s in={u.get('input_tokens', 0)} out={u.get('output_tokens', 0)}{cost}")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m agent_sdk", description="多模型通用 Agent 框架 CLI")
    p.add_argument("prompt", nargs="?", help="要交给智能体的需求")
    p.add_argument("--model", "-m", help="模型，如 deepseek/deepseek-chat、openai/gpt-4o、anthropic/claude-sonnet-4-5")
    p.add_argument("--cwd", default=".", help="工作目录（默认当前目录）")
    p.add_argument("--system-prompt", help="覆盖系统提示词")
    p.add_argument("--permission-mode", default="default",
                   choices=["default", "acceptEdits", "plan", "bypassPermissions"])
    p.add_argument("--allowed-tools", help="逗号分隔，如 Write,Edit,Bash")
    p.add_argument("--disallowed-tools", help="逗号分隔")
    p.add_argument("--tools", help="限定可用内置工具，逗号分隔；不填=全部内置工具")
    p.add_argument("--max-turns", type=int, default=None)
    p.add_argument("--max-tokens", type=int, default=8192)
    p.add_argument("--temperature", type=float, default=None)
    p.add_argument("--resume", help="会话 id，或 latest")
    p.add_argument("--continue", dest="continue_conversation", action="store_true", help="继续该目录下最近的会话")
    p.add_argument("--fork-session", action="store_true", help="配合 --resume，分叉成新会话")
    p.add_argument("--session-dir", help="会话记录目录")
    p.add_argument("--env-file", help="从 .env 文件加载 API Key 等环境变量")
    p.add_argument("--interactive", "-i", action="store_true", help="进入多轮交互模式")
    p.add_argument("--show-thinking", action="store_true", help="打印模型的思考内容")
    p.add_argument("--list-sessions", action="store_true", help="列出该工作目录的历史会话")
    return p


def _make_options(a) -> ClaudeAgentOptions:
    def split(v: Optional[str]) -> List[str]:
        return [x.strip() for x in (v or "").split(",") if x.strip()]

    return ClaudeAgentOptions(
        model=a.model,
        cwd=str(Path(a.cwd).expanduser().resolve()),
        system_prompt=a.system_prompt,
        permission_mode=a.permission_mode,
        allowed_tools=split(a.allowed_tools),
        disallowed_tools=split(a.disallowed_tools),
        tools=split(a.tools) if a.tools else None,
        max_turns=a.max_turns,
        max_tokens=a.max_tokens,
        temperature=a.temperature,
        resume=a.resume,
        continue_conversation=a.continue_conversation,
        fork_session=a.fork_session,
        session_dir=a.session_dir,
    )


async def _run_once(prompt: str, options: ClaudeAgentOptions, show_thinking: bool) -> int:
    code = 1
    async for msg in query(prompt, options):
        print_message(msg, show_thinking)
        if isinstance(msg, ResultMessage):
            code = 0 if not msg.is_error else 1
    return code


async def _interactive(options: ClaudeAgentOptions, show_thinking: bool) -> int:
    print("交互模式：直接输入需求；/mode <default|acceptEdits|plan|bypassPermissions> 切换权限；/exit 退出")
    async with ClaudeSDKClient(options) as client:
        while True:
            try:
                line = await asyncio.to_thread(input, "\n你> ")
            except (EOFError, KeyboardInterrupt):
                break
            line = line.strip()
            if not line:
                continue
            if line in ("/exit", "/quit"):
                break
            if line.startswith("/mode "):
                await client.set_permission_mode(line.split(" ", 1)[1].strip())
                print("权限模式已切换为", line.split(" ", 1)[1].strip())
                continue
            await client.query(line)
            async for msg in client.receive_response():
                print_message(msg, show_thinking)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    a = _build_parser().parse_args(argv)
    if a.env_file:
        load_dotenv(a.env_file)
    if a.list_sessions:
        rows = list_sessions(Path(a.cwd).expanduser())
        if not rows:
            print("（没有历史会话）")
        for r in rows:
            print(f"{r['session_id']}  msgs={r['messages']:<3} tools={r['tool_calls']:<3} {r['preview']}")
        return 0
    options = _make_options(a)
    if a.interactive:
        return asyncio.run(_interactive(options, a.show_thinking))
    if not a.prompt:
        _build_parser().print_help()
        return 2
    return asyncio.run(_run_once(a.prompt, options, a.show_thinking))


if __name__ == "__main__":
    raise SystemExit(main())