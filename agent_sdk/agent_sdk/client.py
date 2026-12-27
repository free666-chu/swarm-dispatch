"""对外入口：query() 一次性调用；ClaudeSDKClient 多轮会话客户端。"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator, Optional

from .engine import AgentEngine
from .options import ClaudeAgentOptions
from .types import Message, ResultMessage, SystemMessage


async def query(prompt: str, options: Optional[ClaudeAgentOptions] = None) -> AsyncIterator[Message]:
    """一次性跑一个提问，按顺序产出消息流。

        async for msg in query("...", options=ClaudeAgentOptions(model="deepseek/deepseek-chat")):
            if isinstance(msg, AssistantMessage): ...
            if isinstance(msg, ResultMessage): print(msg.result)
    """
    try:
        engine = AgentEngine(options)
    except Exception as e:  # noqa: BLE001
        text = f"{type(e).__name__}: {e}"
        yield SystemMessage("error", {"error": text})
        yield ResultMessage(subtype="error_during_execution", is_error=True, result=text)
        return
    try:
        async for msg in engine.run_turn(prompt):
            yield msg
    finally:
        await engine.end_session()


class ClaudeSDKClient:
    """多轮交互客户端（async context manager）。

        async with ClaudeSDKClient(options) as client:
            await client.query("第一句")
            async for msg in client.receive_response():
                ...
            await client.query("第二句")
            async for msg in client.receive_response():
                ...
    会话状态（history / session_id / transcript）在同一个 client 里全程保留；
    需要跨进程续跑时用 options.resume 或 options.continue_conversation。
    """

    def __init__(self, options: Optional[ClaudeAgentOptions] = None):
        self.options = options or ClaudeAgentOptions()
        self._engine: Optional[AgentEngine] = None
        self._task: Optional[asyncio.Task] = None
        self._queue: "asyncio.Queue[Optional[Message]]" = asyncio.Queue()
        self._connected = False

    async def connect(self, prompt: Optional[str] = None) -> None:
        if self._connected:
            return
        self._engine = AgentEngine(self.options)
        self._connected = True
        if prompt:
            await self.query(prompt)

    async def query(self, prompt: str) -> None:
        if not self._connected:
            await self.connect()
        if self._task is not None and not self._task.done():
            await self._task
        self._task = asyncio.create_task(self._run(prompt))

    async def _run(self, prompt: str) -> None:
        try:
            async for msg in self._engine.run_turn(prompt):  # type: ignore[union-attr]
                await self._queue.put(msg)
        except asyncio.CancelledError:
            await self._queue.put(ResultMessage(subtype="error_during_execution", is_error=True,
                                                result="已中断"))
            raise
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
            await self._queue.put(SystemMessage("error", {"error": err}))
            await self._queue.put(ResultMessage(subtype="error_during_execution", is_error=True,
                                                result=err))

    async def receive_messages(self) -> AsyncIterator[Message]:
        """产出本轮到结束的全部消息（以 ResultMessage 收尾）。"""
        if self._task is None:
            return
        while True:
            msg = await self._queue.get()
            yield msg
            if isinstance(msg, ResultMessage):
                break

    async def receive_response(self) -> AsyncIterator[Message]:
        """同 receive_messages（收到 ResultMessage 结束）。"""
        async for msg in self.receive_messages():
            yield msg

    async def interrupt(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()

    async def set_permission_mode(self, mode: str) -> None:
        if self._engine is not None:
            self._engine.options.permission_mode = mode  # type: ignore[assignment]

    async def get_server_info(self) -> dict:
        if self._engine is None:
            return {}
        return {
            "session_id": self._engine.session_id,
            "model": self._engine.model,
            "provider": getattr(self._engine.provider, "name", "custom"),
            "cwd": str(self._engine.cwd),
            "tools": list(self._engine.tools.keys()),
            "permission_mode": self._engine.options.permission_mode,
        }

    async def disconnect(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if self._engine is not None:
            await self._engine.end_session()
        self._connected = False

    async def __aenter__(self) -> "ClaudeSDKClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.disconnect()