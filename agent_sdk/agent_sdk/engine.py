"""Agent 主循环：模型 ↔ 工具 → 观察 → 继续，直到给出最终回答。

一个 AgentEngine 持有一条会话（history + transcript）；run_turn(prompt) 是
async generator，按顺序产出 SystemMessage / AssistantMessage / UserMessage /
ResultMessage —— 与 Claude Agent SDK 的 query() 行为一致。
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import platform
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, AsyncIterator, List, Optional, Tuple

from .hooks import HookContext, run_hooks
from .options import (
    ClaudeAgentOptions,
    PermissionResultAllow,
    PermissionResultDeny,
)
from .permissions import matches_any
from .providers import ProviderError, autoload_env, resolve_model
from .session import SessionStore, latest_session_id, sessions_dir
from .tools import BUILTIN_NAMES, ToolContext, ToolError, build_registry
from .types import (
    AssistantMessage,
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

EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

DEFAULT_SYSTEM_PROMPT = """你是一个运行在用户本机的编程智能体（coding agent）。你用工具读写文件、执行命令、搜索资料，把任务真正做完，而不是只给建议。

当前工作目录：{cwd}
操作系统：{platform}

做事原则：
- 先看现状再动手：用 Glob / Grep / Read 了解已有代码，改文件前先读它。
- 用工具真正改文件、跑命令，不要只在回答里贴代码。
- 修改尽量小且可验证；改完就跑测试或命令确认结果。
- 不要臆造文件内容、命令输出或 API。
- 最后用用户的语言简洁汇报：做了什么、结果如何。"""


class AgentEngine:
    def __init__(self, options: Optional[ClaudeAgentOptions] = None):
        self.options = options or ClaudeAgentOptions()
        opts = self.options
        self.cwd = Path(opts.cwd or os.getcwd()).expanduser().resolve()
        if not self.cwd.exists():
            raise FileNotFoundError(f"工作目录不存在: {self.cwd}")
        autoload_env(str(self.cwd))

        self._warnings: List[str] = []
        self._started = False
        self._ended = False
        self._resumed = False
        self.state: dict = {"todos": []}

        # 模型与供应商
        if opts.provider is not None:
            self.provider = opts.provider
            self.model = opts.model or "custom"
        else:
            rm = resolve_model(opts.model, env=opts.env)
            self.provider = rm.provider
            self.model = rm.model

        self.tools = build_registry(opts)
        self.system_prompt = self._build_system_prompt()

        # 会话
        self._init_session()
        self.ctx = ToolContext(cwd=self.cwd, session_id=self.session_id,
                               state=self.state, options=opts)
        self.hook_ctx = HookContext(session_id=self.session_id, cwd=str(self.cwd),
                                    options=opts)

    # ------------------------------------------------------------ 初始化辅助
    def _build_system_prompt(self) -> str:
        default = DEFAULT_SYSTEM_PROMPT.format(cwd=str(self.cwd), platform=platform.platform())
        sp = self.options.system_prompt
        if sp is None:
            return default
        if isinstance(sp, dict):
            append = str(sp.get("append") or "").strip()
            if sp.get("preset") or sp.get("type") == "preset":
                return (default + ("\n\n" + append if append else "")).strip()
            return append or default
        return str(sp)

    def _init_session(self) -> None:
        opts = self.options
        base_dir = opts.session_dir
        sdir = sessions_dir(self.cwd, base_dir)
        rid = opts.resume.strip() if isinstance(opts.resume, str) else ""
        existing_id = None
        if opts.continue_conversation or rid == "latest":
            existing_id = latest_session_id(self.cwd, base_dir)
            if not existing_id:
                self._warnings.append("没有可继续的会话，已新建")
        elif rid:
            if (sdir / f"{rid}.jsonl").exists():
                existing_id = rid
            else:
                self._warnings.append(f"找不到会话 {rid}，已新建会话")

        if existing_id:
            old_store = SessionStore(self.cwd, existing_id, base_dir)
            history = old_store.load_history()
            if opts.fork_session:
                self.store = SessionStore(self.cwd, None, base_dir)
                self.store.rewrite([{k: v for k, v in r.items() if k != "ts"}
                                    for r in old_store.read_records()])
                self.session_id = self.store.session_id
                self._warnings.append(f"已从会话 {existing_id} 分叉出新会话 {self.session_id}")
            else:
                self.store = old_store
                self.session_id = existing_id
            self.history: List[TurnMessage] = history
            self._resumed = True
        else:
            self.store = SessionStore(self.cwd, None, base_dir)
            self.session_id = self.store.session_id
            self.history = []

    # ------------------------------------------------------------ 小工具
    @staticmethod
    def _add_usage(total: dict, usage: dict) -> None:
        for k, v in (usage or {}).items():
            try:
                total[k] = int(total.get(k, 0)) + int(v)
            except (TypeError, ValueError):
                pass

    @staticmethod
    def _cost(usage: dict) -> Optional[float]:
        pi = os.environ.get("AGENT_SDK_PRICE_IN")
        po = os.environ.get("AGENT_SDK_PRICE_OUT")
        if not (pi and po):
            return None
        try:
            return (usage.get("input_tokens", 0) / 1e6 * float(pi)
                    + usage.get("output_tokens", 0) / 1e6 * float(po))
        except ValueError:
            return None

    def _tools_payload(self) -> List[dict]:
        return [{"name": t.name, "description": t.description,
                 "input_schema": t.input_schema} for t in self.tools.values()]

    def _complete_once(self, max_tokens: int):
        return self.provider.complete(
            model=self.model,
            system=self.system_prompt,
            history=self.history,
            tools=self._tools_payload(),
            max_tokens=max_tokens,
            temperature=self.options.temperature,
        )

    def _call_provider(self, max_tokens: int):
        try:
            return self._complete_once(max_tokens)
        except Exception:
            fb = self.options.fallback_model
            if fb and fb != self.model and self.options.provider is None:
                rm = resolve_model(fb, env=self.options.env)
                self.provider, self.model = rm.provider, rm.model
                return self._complete_once(max_tokens)
            raise

    # ------------------------------------------------------------ 主循环
    async def run_turn(self, prompt: str) -> AsyncIterator[Message]:
        t_start = time.monotonic()
        api_ms = 0.0
        turns = 0
        usage_total: dict = {"input_tokens": 0, "output_tokens": 0}
        max_tokens = int(self.options.max_tokens or 8192)
        max_turns = self.options.max_turns

        if not self._started:
            self._started = True
            await run_hooks(self.options, "SessionStart", {
                "session_id": self.session_id, "cwd": str(self.cwd),
                "transcript_path": str(self.store.path),
                "source": "resume" if self._resumed else "startup",
            }, context=self.hook_ctx)
            yield SystemMessage("init", {
                "model": self.model,
                "provider": getattr(self.provider, "name", "custom"),
                "cwd": str(self.cwd),
                "session_id": self.session_id,
                "permission_mode": self.options.permission_mode,
                "tools": list(self.tools.keys()),
                "warnings": list(self._warnings),
            })

        # 用户提交提示词
        h = await run_hooks(self.options, "UserPromptSubmit", {
            "session_id": self.session_id, "cwd": str(self.cwd),
            "transcript_path": str(self.store.path), "prompt": prompt,
        }, context=self.hook_ctx)
        if h.blocked or h.stop:
            reason = h.reason or "用户输入被 UserPromptSubmit hook 拦下"
            yield SystemMessage("warning", {"message": reason})
            yield ResultMessage(subtype="error_during_execution", is_error=True,
                                num_turns=0, session_id=self.session_id, result=reason)
            return

        user_turn = TurnMessage("user", [TextBlock(prompt)])
        self.history.append(user_turn)
        self.store.append_turn(user_turn)

        subtype = "success"
        is_error = False
        final_text = ""
        stop_reason = "end_turn"

        try:
            while True:
                if max_turns is not None and turns >= int(max_turns):
                    subtype = "error_max_turns"
                    is_error = True
                    break
                turns += 1

                call_t0 = time.monotonic()
                resp = await asyncio.to_thread(self._call_provider, max_tokens)
                api_ms += (time.monotonic() - call_t0) * 1000
                self._add_usage(usage_total, resp.usage)

                # 思考型模型可能把预算全花在 reasoning 上、正文为空：自动翻倍重试
                if (resp.stop_reason == "max_tokens" and not (resp.text or "").strip()
                        and not resp.tool_calls and max_tokens < 32000):
                    max_tokens = min(max_tokens * 2, 32000)
                    turns -= 1
                    continue

                blocks: list = []
                if resp.thinking:
                    blocks.append(ThinkingBlock(resp.thinking))
                if resp.text:
                    blocks.append(TextBlock(resp.text))
                for tc in resp.tool_calls:
                    blocks.append(ToolUseBlock(tc.id, tc.name, tc.arguments or {}))
                if blocks:
                    yield AssistantMessage(content=blocks, model=self.model)
                    turn = TurnMessage("assistant", blocks)
                    self.history.append(turn)
                    self.store.append_turn(turn)

                if not resp.tool_calls:
                    final_text = resp.text or ""
                    stop_reason = resp.stop_reason or "end_turn"
                    stop_hook = await run_hooks(self.options, "Stop", {
                        "session_id": self.session_id, "cwd": str(self.cwd),
                        "stop_hook_active": False, "last_assistant_message": final_text,
                    }, context=self.hook_ctx)
                    if stop_hook.blocked and (max_turns is None or turns < int(max_turns)):
                        note = TurnMessage("user", [TextBlock(
                            "[Stop hook] 还不能结束：" + (stop_hook.reason or "请继续") + "。继续用工具推进，直到真正完成。"
                        )])
                        self.history.append(note)
                        self.store.append_turn(note)
                        final_text = ""
                        continue
                    break

                # 执行工具（一个模型回合里的多个 tool_call 依次跑）
                result_blocks = []
                for tc in resp.tool_calls:
                    result_blocks.append(await self._handle_tool_call(tc))
                res_turn = TurnMessage("user", result_blocks)
                self.history.append(res_turn)
                self.store.append_turn(res_turn)
                yield UserMessage(content=result_blocks)

                compacted = await self._maybe_compact()
                if compacted is not None:
                    yield SystemMessage("compact", {"summary": compacted[:2000]})

        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            subtype = "error_during_execution"
            is_error = True
            final_text = f"{type(e).__name__}: {e}"
            yield SystemMessage("error", {"error": final_text[:1500]})

        result = ResultMessage(
            subtype=subtype,
            duration_ms=int((time.monotonic() - t_start) * 1000),
            duration_api_ms=int(api_ms),
            is_error=is_error,
            num_turns=turns,
            session_id=self.session_id,
            total_cost_usd=self._cost(usage_total),
            usage=dict(usage_total),
            result=final_text if subtype != "error_max_turns" else (final_text or None),
            stop_reason=stop_reason,
        )
        self.store.append({"type": "result", **dict(result.__dict__)})
        yield result

    # ------------------------------------------------------------ 工具
    async def _handle_tool_call(self, tc) -> ToolResultBlock:
        name = tc.name or ""
        inp = tc.arguments if isinstance(tc.arguments, dict) else {}
        tool = self.tools.get(name)

        def err(msg: str) -> ToolResultBlock:
            return ToolResultBlock(tool_use_id=tc.id, content=msg, is_error=True)

        if tool is None:
            return err(f"Unknown tool: {name}. 可用工具：{', '.join(self.tools) or '（无）'}")

        payload = {
            "session_id": self.session_id, "cwd": str(self.cwd),
            "transcript_path": str(self.store.path),
            "tool_name": name, "tool_input": inp, "tool_use_id": tc.id,
        }
        pre = await run_hooks(self.options, "PreToolUse", payload, tool_name=name,
                              context=self.hook_ctx)
        if pre.blocked or pre.permission == "deny":
            return err(f"Tool {name} blocked: {pre.reason or 'PreToolUse hook 拒绝'}")

        allowed, reason, updated = await self._check_permission(name, inp, tool, pre.permission)
        if not allowed:
            return err(f"Permission denied for {name}: {reason}")
        if updated is not None:
            inp = updated

        try:
            if name == "Task":
                out = await self._run_subagent(inp)
            elif inspect.iscoroutinefunction(tool.handler):
                out = await tool.handler(inp, self.ctx)
            else:
                out = await asyncio.to_thread(tool.handler, inp, self.ctx)
            if isinstance(out, str):
                text = out
            elif isinstance(out, (dict, list)):
                text = json.dumps(out, ensure_ascii=False, default=str)
            else:
                text = str(out)
            is_error = False
        except ToolError as e:
            text = f"Error: {e}"
            is_error = True
        except TypeError as e:
            text = f"Error: 工具参数不正确（{e}）。请对照工具的参数 schema 重新调用。"
            is_error = True
        except Exception as e:  # noqa: BLE001
            text = f"Error: {type(e).__name__}: {e}"
            is_error = True

        await run_hooks(self.options, "PostToolUse", {
            **payload, "tool_input": inp, "tool_response": text[:4000],
        }, tool_name=name, context=self.hook_ctx)
        return ToolResultBlock(tool_use_id=tc.id, content=text, is_error=is_error)

    async def _check_permission(self, name: str, inp: dict, tool,
                                hook_perm: Optional[str]) -> Tuple[bool, str, Optional[dict]]:
        opts = self.options
        mode = opts.permission_mode
        if matches_any(opts.disallowed_tools, name, inp):
            return False, "disallowed_tools 禁止了该工具", None
        if hook_perm == "allow":
            return True, "", None
        if hook_perm == "deny":
            return False, "PreToolUse hook 拒绝", None
        if mode == "bypassPermissions":
            return True, "", None
        if mode == "plan" and not tool.read_only:
            return False, "plan 模式只读，不允许调用 " + name, None
        if hook_perm != "ask":
            if tool.read_only:
                return True, "", None
            if matches_any(opts.allowed_tools, name, inp):
                return True, "", None
            if mode == "acceptEdits" and name in EDIT_TOOLS:
                return True, "", None
        if opts.can_use_tool is None:
            hint = "plan 模式只读" if mode == "plan" else "需要授权"
            return False, (f"{hint}。把 {name} 加入 allowed_tools，或切换 permission_mode，"
                           "或提供 can_use_tool 回调"), None
        res = await self._call_permission_cb(opts.can_use_tool, name, inp)
        return res

    async def _call_permission_cb(self, cb, name: str, inp: dict):
        try:
            n = len([p for p in inspect.signature(cb).parameters.values()
                     if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        except (TypeError, ValueError):
            n = 3
        try:
            if n >= 3:
                res = cb(name, inp, self.hook_ctx)
            elif n == 2:
                res = cb(name, inp)
            else:
                res = cb(name)
            if inspect.isawaitable(res):
                res = await res
        except Exception as e:  # noqa: BLE001
            return False, f"can_use_tool 回调出错: {type(e).__name__}: {e}", None
        if isinstance(res, PermissionResultAllow):
            return True, "", res.updated_input
        if isinstance(res, PermissionResultDeny):
            return False, res.message or "can_use_tool 拒绝", None
        if isinstance(res, dict):
            behavior = str(res.get("behavior") or res.get("decision") or "").lower()
            if behavior in ("allow", "approve", "allow_once"):
                return True, "", res.get("updated_input") or res.get("updatedInput")
            return False, str(res.get("message") or res.get("reason") or "can_use_tool 拒绝"), None
        if isinstance(res, bool):
            return (res, "" if res else "can_use_tool 拒绝", None)
        return False, "can_use_tool 返回值无法识别（需要 PermissionResultAllow / Deny）", None

    # ------------------------------------------------------------ 子智能体
    async def _run_subagent(self, inp: dict) -> str:
        agents = self.options.agents or {}
        stype = str(inp.get("subagent_type") or "").strip()
        defn = agents.get(stype)
        if defn is None and not stype and len(agents) == 1:
            defn = next(iter(agents.values()))
        if defn is None:
            raise ToolError(f"未知的 subagent_type「{stype}」。可用："
                            + (", ".join(agents) if agents else "（没有定义 options.agents）"))
        prompt = str(inp.get("prompt") or "").strip() or str(inp.get("description") or "").strip()
        if not prompt:
            raise ToolError("Task 需要 prompt")

        if defn.tools is not None:
            child_tools = list(defn.tools)
        else:
            base_names = (list(self.options.tools) if self.options.tools is not None
                          else [n for n in BUILTIN_NAMES if n != "Task"])
            child_tools = [n for n in base_names if n != "Task"]

        child_opts = replace(
            self.options,
            system_prompt=defn.prompt,
            model=defn.model or self.options.model,
            tools=child_tools,
            agents={},
            hooks={},
            session_dir=str(self.store.dir / "subagents"),
            resume=None,
            continue_conversation=False,
            fork_session=False,
            max_turns=self.options.max_turns or 30,
        )
        child = AgentEngine(child_opts)
        final = ""
        failed = ""
        async for msg in child.run_turn(prompt):
            if isinstance(msg, ResultMessage):
                final = msg.result or ""
                if msg.is_error:
                    failed = msg.result or msg.subtype
        await child.end_session()
        await run_hooks(self.options, "SubagentStop", {
            "session_id": self.session_id, "cwd": str(self.cwd),
            "subagent_type": stype or (defn.description or "subagent"),
            "result": final[:2000],
        }, context=self.hook_ctx)
        if failed and not final:
            raise ToolError(f"子智能体执行失败: {failed}")
        return final or "（子智能体没有给出结论）"

    # ------------------------------------------------------------ 上下文压缩
    async def _maybe_compact(self) -> Optional[str]:
        if not self.options.auto_compact:
            return None
        threshold = int(self.options.compact_threshold or 80)
        if len(self.history) < threshold:
            return None
        await run_hooks(self.options, "PreCompact", {
            "session_id": self.session_id, "cwd": str(self.cwd), "trigger": "auto",
        }, context=self.hook_ctx)
        ask = TurnMessage("user", [TextBlock(
            "请用要点总结以上对话：用户目标、已做的关键修改与结论、涉及的文件、尚未完成的事项。不要客套话。"
        )])
        try:
            resp = await asyncio.to_thread(
                self.provider.complete,
                model=self.model,
                system="你负责压缩对话记录，输出简洁准确的中文要点摘要。",
                history=self.history + [ask],
                tools=[],
                max_tokens=2000,
                temperature=None,
            )
            summary = (resp.text or "").strip()
        except Exception:  # noqa: BLE001
            return None
        if not summary:
            return None
        self.history = [
            TurnMessage("user", [TextBlock("（早前对话摘要）\n" + summary)]),
            TurnMessage("assistant", [TextBlock("明白，我已了解早前进展，继续。")]),
            TurnMessage("user", [TextBlock("请基于以上摘要继续完成当前任务。")]),
        ]
        self.store.rewrite([{"type": "summary", "text": summary}])
        return summary

    # ------------------------------------------------------------ 结束
    async def end_session(self) -> None:
        if self._ended:
            return
        self._ended = True
        await run_hooks(self.options, "SessionEnd", {
            "session_id": self.session_id, "cwd": str(self.cwd),
            "transcript_path": str(self.store.path),
        }, context=self.hook_ctx)