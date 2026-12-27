"""用脚本化的假 Provider 把主循环 / 工具 / 权限 / 钩子 / 子智能体 / 会话全部跑一遍。

运行：python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_sdk import (  # noqa: E402
    AgentDefinition,
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    create_sdk_mcp_server,
    query,
    resolve_model,
    tool,
)
from agent_sdk.permissions import pattern_matches  # noqa: E402
from agent_sdk.providers import LLMResponse, Provider, ToolCall  # noqa: E402
from agent_sdk.tools import TOOLS, ToolContext  # noqa: E402


class FakeProvider(Provider):
    name = "fake"

    def __init__(self, script: List[LLMResponse]):
        self.script = list(script)
        self.calls: List[dict] = []

    def _complete(self, *, model, system, history, tools, max_tokens, temperature, timeout):
        self.calls.append({
            "model": model, "system": system, "history": list(history),
            "tools": [t["name"] for t in tools], "max_tokens": max_tokens,
        })
        if not self.script:
            raise AssertionError("脚本里的响应已经用完了")
        return self.script.pop(0)


def text(s: str) -> LLMResponse:
    return LLMResponse(text=s, stop_reason="end_turn",
                       usage={"input_tokens": 3, "output_tokens": 2})


def call(name: str, args: dict, cid: str = "call_1") -> LLMResponse:
    return LLMResponse(tool_calls=[ToolCall(cid, name, args)], stop_reason="tool_use",
                       usage={"input_tokens": 10, "output_tokens": 5})


async def collect(prompt: str, options: ClaudeAgentOptions, **kw):
    msgs = []
    async for m in query(prompt, options, **kw):
        msgs.append(m)
    return msgs


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def opts(self, provider, **kw) -> ClaudeAgentOptions:
        base = dict(
            model="fake/model", provider=provider, cwd=str(self.tmp),
            session_dir=str(self.tmp / ".sessions"), permission_mode="acceptEdits",
            max_turns=6,
        )
        base.update(kw)
        return ClaudeAgentOptions(**base)


class TestLoop(Base):
    async def test_write_then_answer(self):
        fake = FakeProvider([
            call("Write", {"file_path": "hello.txt", "content": "你好"}),
            text("写好了"),
        ])
        msgs = await collect("创建 hello.txt", self.opts(fake))
        kinds = [type(m).__name__ for m in msgs]
        self.assertEqual(kinds, ["SystemMessage", "AssistantMessage", "UserMessage",
                                 "AssistantMessage", "ResultMessage"])
        self.assertEqual((self.tmp / "hello.txt").read_text(encoding="utf-8"), "你好")

        first_assistant = msgs[1]
        self.assertTrue(any(isinstance(b, ToolUseBlock) and b.name == "Write"
                            for b in first_assistant.content))
        tool_result = msgs[2].content[0]
        self.assertIsInstance(tool_result, ToolResultBlock)
        self.assertFalse(tool_result.is_error)
        self.assertIn("hello.txt", tool_result.content)

        result = msgs[-1]
        self.assertEqual(result.subtype, "success")
        self.assertFalse(result.is_error)
        self.assertEqual(result.num_turns, 2)
        self.assertEqual(result.result, "写好了")
        self.assertEqual(result.usage["input_tokens"], 13)
        self.assertEqual(result.usage["output_tokens"], 7)
        self.assertTrue(result.session_id)

        # 第二次调用时，历史里应带着第一轮的工具结果
        hist2 = fake.calls[1]["history"]
        self.assertEqual(len(hist2), 3)
        self.assertEqual(hist2[1].role, "assistant")
        self.assertEqual(hist2[2].role, "user")

    async def test_thinking_model_empty_length_retry(self):
        fake = FakeProvider([
            LLMResponse(text="", stop_reason="max_tokens", usage={"input_tokens": 5, "output_tokens": 300}),
            text("最终答案"),
        ])
        msgs = await collect("hi", self.opts(fake))
        result = msgs[-1]
        self.assertEqual(result.result, "最终答案")
        self.assertEqual(result.num_turns, 1)          # 重试不算轮次
        self.assertEqual(fake.calls[1]["max_tokens"], 16384)
        self.assertEqual(result.usage["output_tokens"], 302)

    async def test_max_turns(self):
        fake = FakeProvider([call("Write", {"file_path": "a.txt", "content": "x"}),
                             text("不该走到这里")])
        msgs = await collect("hi", self.opts(fake, max_turns=1))
        self.assertEqual(msgs[-1].subtype, "error_max_turns")
        self.assertTrue(msgs[-1].is_error)


class TestPermissions(Base):
    async def test_default_mode_denies_write(self):
        fake = FakeProvider([
            call("Write", {"file_path": "x.txt", "content": "x"}),
            text("被拒了"),
        ])
        msgs = await collect("写文件", self.opts(fake, permission_mode="default"))
        self.assertFalse((self.tmp / "x.txt").exists())
        tr = msgs[2].content[0]
        self.assertTrue(tr.is_error)
        self.assertIn("Permission denied", tr.content)

    async def test_allowed_tools_grants_write(self):
        fake = FakeProvider([
            call("Write", {"file_path": "x.txt", "content": "ok"}),
            text("好了"),
        ])
        msgs = await collect("写文件", self.opts(fake, permission_mode="default",
                                               allowed_tools=["Write"]))
        self.assertTrue((self.tmp / "x.txt").exists())
        self.assertFalse(msgs[2].content[0].is_error)

    async def test_plan_mode_blocks_write_allows_read(self):
        (self.tmp / "notes.txt").write_text("line1\nline2\n", encoding="utf-8")
        fake = FakeProvider([
            call("Read", {"file_path": "notes.txt"}),
            call("Write", {"file_path": "new.txt", "content": "n"}, "call_2"),
            text("计划如下"),
        ])
        msgs = await collect("看看并改", self.opts(fake, permission_mode="plan"))
        results = [b for m in msgs if isinstance(m, UserMessage)
                   for b in (m.content if isinstance(m.content, list) else [])]
        self.assertFalse(results[0].is_error)
        self.assertIn("line1", results[0].content)
        self.assertTrue(results[1].is_error)
        self.assertIn("plan", results[1].content)
        self.assertFalse((self.tmp / "new.txt").exists())

    async def test_can_use_tool_callback(self):
        seen = []

        async def cb(name, input_data, context):
            seen.append(name)
            if name == "Write":
                return PermissionResultDeny(message="不允许写文件")
            return PermissionResultAllow()

        fake = FakeProvider([
            call("Write", {"file_path": "y.txt", "content": "y"}),
            text("ok"),
        ])
        msgs = await collect("写", self.opts(fake, permission_mode="default", can_use_tool=cb))
        self.assertEqual(seen, ["Write"])
        self.assertIn("不允许写文件", msgs[2].content[0].content)
        self.assertFalse((self.tmp / "y.txt").exists())

    def test_patterns(self):
        self.assertTrue(pattern_matches("Bash(git diff:*)", "Bash", {"command": "git diff HEAD"}))
        self.assertFalse(pattern_matches("Bash(git diff:*)", "Bash", {"command": "ls"}))
        self.assertTrue(pattern_matches("Bash", "Bash", {"command": "ls"}))
        self.assertTrue(pattern_matches("Read(src/**)", "Read", {"file_path": "src/a/b.py"}))
        self.assertFalse(pattern_matches("Read(src/**)", "Read", {"file_path": "docs/a.md"}))
        self.assertTrue(pattern_matches("mcp__math__add", "mcp__math__add", {}))
        self.assertTrue(pattern_matches("*", "Anything", {}))


class TestHooks(Base):
    async def test_pre_tool_use_block_and_post_record(self):
        post = []

        def pre(input_data, tool_use_id, context):
            if input_data["tool_name"] == "Bash":
                return {"decision": "block", "reason": "不许跑命令"}
            return {}

        async def on_post(input_data, tool_use_id, context):
            post.append(input_data["tool_name"])

        fake = FakeProvider([
            call("Bash", {"command": "echo SHOULD_NOT_RUN"}),
            text("好吧"),
        ])
        options = self.opts(fake, hooks={
            "PreToolUse": [HookMatcher(matcher="Bash", hooks=[pre])],
            "PostToolUse": [HookMatcher(hooks=[on_post])],
        })
        msgs = await collect("跑命令", options)
        tr = msgs[2].content[0]
        self.assertTrue(tr.is_error)
        self.assertIn("不许跑命令", tr.content)
        self.assertEqual(post, [])      # 被拦下的调用不会走 PostToolUse
        self.assertNotIn("SHOULD_NOT_RUN", tr.content)

    async def test_user_prompt_submit_block(self):
        def hook(input_data):
            return {"decision": "block", "reason": "今天不接受这个请求"}

        fake = FakeProvider([text("不该被调用")])
        msgs = await collect("hi", self.opts(fake, hooks={"UserPromptSubmit": [hook]}))
        self.assertEqual(len(fake.calls), 0)
        self.assertTrue(msgs[-1].is_error)
        self.assertIn("今天不接受", msgs[-1].result)

    async def test_stop_hook_blocks_once(self):
        state = {"n": 0}

        def on_stop(input_data, tool_use_id, context):
            state["n"] += 1
            if state["n"] == 1:
                return {"decision": "block", "reason": "还没跑测试"}
            return {}

        fake = FakeProvider([text("第一次想收工"), text("这次真的做完了")])
        msgs = await collect("做任务", self.opts(fake, hooks={"Stop": [on_stop]}))
        self.assertEqual(msgs[-1].result, "这次真的做完了")
        self.assertEqual(msgs[-1].num_turns, 2)


class TestSubagent(Base):
    async def test_task_tool(self):
        fake = FakeProvider([
            call("Task", {"description": "查一下", "prompt": "回答 6*7", "subagent_type": "helper"}),
            text("子智能体结论：42"),
            text("父智能体汇总：42"),
        ])
        options = self.opts(fake, agents={
            "helper": AgentDefinition(description="算术助手", prompt="你只做算术。"),
        })
        msgs = await collect("算 6*7", options)
        self.assertEqual(msgs[-1].result, "父智能体汇总：42")
        tr = msgs[2].content[0]
        self.assertFalse(tr.is_error)
        self.assertIn("42", tr.content)
        self.assertIn("Task", fake.calls[0]["tools"])
        self.assertNotIn("Task", fake.calls[1]["tools"])      # 子智能体默认不能递归派 Task
        self.assertEqual(fake.calls[1]["system"], "你只做算术。")
        self.assertEqual(fake.calls[1]["history"][0].blocks[0].text, "回答 6*7")

    async def test_unknown_subagent(self):
        fake = FakeProvider([
            call("Task", {"description": "x", "prompt": "y", "subagent_type": "nobody"}),
            text("重试结束"),
        ])
        options = self.opts(fake, agents={"helper": AgentDefinition(description="d", prompt="p")})
        msgs = await collect("hi", options)
        tr = msgs[2].content[0]
        self.assertTrue(tr.is_error)
        self.assertIn("nobody", tr.content)


class TestMcp(Base):
    async def test_custom_tool(self):
        @tool("add", "两数相加", {"type": "object",
                                   "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                                   "required": ["a", "b"]})
        def add(args):
            return {"content": [{"type": "text", "text": str(args["a"] + args["b"])}]}

        server = create_sdk_mcp_server("math", "1.0.0", [add])
        fake = FakeProvider([
            call("mcp__math__add", {"a": 2, "b": 3}),
            text("结果是 5"),
        ])
        options = self.opts(fake, permission_mode="default",
                            mcp_servers={"math": server},
                            allowed_tools=["mcp__math__add"])
        msgs = await collect("2+3", options)
        tr = msgs[2].content[0]
        self.assertFalse(tr.is_error)
        self.assertEqual(tr.content, "5")
        self.assertIn("mcp__math__add", fake.calls[0]["tools"])


class TestSession(Base):
    async def test_resume_carries_history(self):
        fake1 = FakeProvider([text("第一轮回答")])
        msgs1 = await collect("第一轮问题", self.opts(fake1))
        sid = msgs1[-1].session_id

        fake2 = FakeProvider([text("第二轮回答")])
        msgs2 = await collect("第二轮问题", self.opts(fake2, resume=sid))
        self.assertEqual(msgs2[-1].result, "第二轮回答")
        self.assertEqual(msgs2[-1].session_id, sid)
        hist = fake2.calls[0]["history"]
        self.assertEqual(hist[0].blocks[0].text, "第一轮问题")
        self.assertEqual(hist[1].blocks[0].text, "第一轮回答")
        self.assertEqual(hist[2].blocks[0].text, "第二轮问题")

    async def test_fork_session(self):
        fake1 = FakeProvider([text("A")])
        sid = (await collect("q1", self.opts(fake1)))[-1].session_id
        fake2 = FakeProvider([text("B")])
        msgs = await collect("q2", self.opts(fake2, resume=sid, fork_session=True))
        self.assertNotEqual(msgs[-1].session_id, sid)
        self.assertEqual(len(fake2.calls[0]["history"]), 3)

    async def test_auto_compact(self):
        fake = FakeProvider([
            call("Write", {"file_path": "c.txt", "content": "1"}),
            text("摘要：用户要求写 c.txt，已写入。"),
            text("完成"),
        ])
        options = self.opts(fake, compact_threshold=3, auto_compact=True)
        msgs = await collect("写 c.txt", options)
        self.assertTrue(any(isinstance(m, SystemMessage) and m.subtype == "compact" for m in msgs))
        self.assertEqual(msgs[-1].result, "完成")
        summary_call = fake.calls[1]
        self.assertEqual(summary_call["tools"], [])
        self.assertIn("压缩", summary_call["system"])
        hist = fake.calls[2]["history"]
        self.assertEqual(len(hist), 3)                     # 摘要(user) + 确认(assistant) + 本轮 user? 实际为摘要+确认，模型再答
        self.assertIn("早前对话摘要", hist[0].blocks[0].text)

    async def test_client_multi_turn(self):
        fake = FakeProvider([text("回答一"), text("回答二")])
        async with ClaudeSDKClient(self.opts(fake)) as client:
            await client.query("问题一")
            got1 = [m async for m in client.receive_response()]
            await client.query("问题二")
            got2 = [m async for m in client.receive_response()]
            info = await client.get_server_info()
        self.assertEqual(got1[-1].result, "回答一")
        self.assertEqual(got2[-1].result, "回答二")
        self.assertEqual(got1[-1].session_id, got2[-1].session_id)
        self.assertIn("session_id", info)
        hist2 = fake.calls[1]["history"]
        self.assertEqual(len(hist2), 3)


class TestBuiltinTools(unittest.TestCase):
    def ctx(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        return ToolContext(cwd=Path(self._tmp.name))

    def test_write_read_edit_grep_glob(self):
        c = self.ctx()
        out = TOOLS["Write"].handler({"file_path": "pkg/a.py", "content": "def foo():\n    return 1\n"}, c)
        self.assertIn("created", out)
        r = TOOLS["Read"].handler({"file_path": "pkg/a.py"}, c)
        self.assertIn("1\tdef foo():", r)
        e = TOOLS["Edit"].handler({"file_path": "pkg/a.py", "old_string": "return 1",
                                   "new_string": "return 2"}, c)
        self.assertIn("Edited", e)
        self.assertIn("return 2", (Path(c.cwd) / "pkg/a.py").read_text(encoding="utf-8"))
        with self.assertRaises(Exception):
            TOOLS["Edit"].handler({"file_path": "pkg/a.py", "old_string": "nope",
                                   "new_string": "x"}, c)
        g = TOOLS["Grep"].handler({"pattern": "return \\d", "output_mode": "content"}, c)
        self.assertIn("pkg/a.py:2:    return 2", g)
        gl = TOOLS["Glob"].handler({"pattern": "**/*.py"}, c)
        self.assertIn("pkg/a.py", gl)
        t = TOOLS["TodoWrite"].handler({"todos": [{"content": "写代码", "status": "in_progress"}]}, c)
        self.assertIn("写代码", t)
        self.assertEqual(c.state["todos"][0]["status"], "in_progress")

    def test_bash_echo(self):
        c = self.ctx()
        out = TOOLS["Bash"].handler({"command": "echo hi_from_bash"}, c)
        self.assertIn("hi_from_bash", out)
        self.assertIn("exit_code=0", out)


class TestProviderRouting(unittest.TestCase):
    def test_resolve(self):
        env = {"DEEPSEEK_API_KEY": "k1", "OPENAI_API_KEY": "k2", "ANTHROPIC_API_KEY": "k3",
               "DASHSCOPE_API_KEY": "k4", "GEMINI_API_KEY": "k5", "ZHIPUAI_API_KEY": "k6",
               "MOONSHOT_API_KEY": "k7", "OPENROUTER_API_KEY": "k8"}
        r = resolve_model("deepseek/deepseek-chat", env=env)
        self.assertEqual((r.provider.name, r.model), ("deepseek", "deepseek-chat"))
        self.assertEqual(r.provider.base_url, "https://api.deepseek.com/v1")
        self.assertEqual(resolve_model("openai/gpt-4o", env=env).model, "gpt-4o")
        r = resolve_model("anthropic/claude-sonnet-4-5", env=env)
        self.assertEqual((r.provider.name, r.model), ("anthropic", "claude-sonnet-4-5"))
        self.assertEqual(resolve_model("qwen/qwen-max", env=env).provider.name, "qwen")
        self.assertEqual(resolve_model("gemini/gemini-2.5-pro", env=env).provider.name, "gemini")
        self.assertEqual(resolve_model("glm-4.6", env=env).provider.name, "zhipu")
        self.assertEqual(resolve_model("kimi-k2", env=env).provider.name, "moonshot")
        r = resolve_model("ollama/qwen2.5:7b", env=env)
        self.assertEqual((r.provider.name, r.model), ("ollama", "qwen2.5:7b"))
        self.assertEqual(r.provider.api_key, "ollama")
        self.assertEqual(resolve_model("qwen2.5:7b", env=env).provider.name, "ollama")
        self.assertEqual(resolve_model("openrouter/x-ai/grok-4", env=env).model, "x-ai/grok-4")
        # 没有 key 要明确报错
        with self.assertRaises(Exception):
            resolve_model("openai/gpt-4o", env={})
        # 自建网关
        r = resolve_model("mygw/some-model", env={"AGENT_SDK_BASE_URL": "http://127.0.0.1:9000/v1"})
        self.assertEqual(r.provider.name, "mygw")
        self.assertEqual(r.model, "mygw/some-model")


if __name__ == "__main__":
    unittest.main()