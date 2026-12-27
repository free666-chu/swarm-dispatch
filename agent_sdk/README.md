# agent_sdk —— 仿 Claude Agent SDK 的多模型通用 Agent 框架

按 Claude Agent SDK（Python 版）的编程模型写的一套本地 Agent 框架，但**模型供应商可替换**：
OpenAI 兼容接口（DeepSeek / 通义千问 / 智谱 / Kimi / 硅基流动 / OpenRouter / Groq / Gemini 兼容端点 / Ollama / vLLM…）、
Anthropic 原生接口、以及 litellm 兜底的 100+ 供应商，同一个循环、同一套工具，换模型只需换一个模型字符串。

核心概念与 Claude Agent SDK 一一对应：

| Claude Agent SDK | 本框架 |
|---|---|
| `query(prompt, options)` | ✅ 同名同形，async 迭代产出 `SystemMessage / AssistantMessage / UserMessage / ResultMessage` |
| `ClaudeSDKClient` | ✅ `connect / query / receive_response / receive_messages / interrupt / set_permission_mode / get_server_info / disconnect` |
| `ClaudeAgentOptions` | ✅ `tools / allowed_tools / disallowed_tools / system_prompt / mcp_servers / permission_mode / resume / continue_conversation / fork_session / max_turns / model / hooks / agents / include_partial_messages …` |
| 内置工具 Read/Write/Edit/Bash/Glob/Grep/WebFetch/WebSearch/TodoWrite/Task | ✅ 全部实现，Windows 上 Bash 走 PowerShell |
| Hooks（PreToolUse / PostToolUse / UserPromptSubmit / Stop / SubagentStop / SessionStart / SessionEnd / PreCompact） | ✅ 同上，`HookMatcher(matcher, hooks)` |
| 权限模式 `default / acceptEdits / plan / bypassPermissions` + `can_use_tool` 回调 | ✅ 同上 |
| 子智能体 `AgentDefinition` + `Task` 工具 | ✅ 同上，子智能体是独立循环、独立会话文件 |
| 会话 `resume / fork_session / continue_conversation`，JSONL 落盘 | ✅ 同上，另有 `auto_compact` 自动摘要压缩 |
| `@tool` + `create_sdk_mcp_server` 进程内自定义工具 | ✅ 同上，工具名 `mcp__<server>__<tool>` |

---

## 0. 安装

`powershell
cd agent-sdk
pip install -e .            # 可选：装完可在任意目录 import agent_sdk，并得到 agent-sdk 命令
`

也可不安装：在仓库根目录下运行，或把仓库根目录加入 `PYTHONPATH`。

依赖：Python ≥ 3.10 + `requests`；`litellm` 为可选项（兜底 100+ 供应商）。
## 1. 快速开始

依赖：Python ≥ 3.10，`requests`（已有环境一般都有；可选 `litellm` 用于兜底供应商）。

```powershell
# 方式一：命令行
cd agent-sdk
$env:DEEPSEEK_API_KEY = "sk-..."
python -m agent_sdk "在当前目录写 fib.py，再写 unittest 测试并跑通" `
    --model deepseek/deepseek-chat --cwd . --permission-mode acceptEdits --allowed-tools Bash
```

```python
# 方式二：Python 代码
import asyncio
from agent_sdk import query, ClaudeAgentOptions, AssistantMessage, ResultMessage, TextBlock

async def main():
    options = ClaudeAgentOptions(
        model="deepseek/deepseek-chat",
        cwd=".",
        permission_mode="acceptEdits",
        allowed_tools=["Bash"],
        max_turns=15,
    )
    async for msg in query("写 fib.py 和它的测试并跑通", options):
        if isinstance(msg, AssistantMessage):
            for b in msg.content:
                if isinstance(b, TextBlock):
                    print(b.text)
        elif isinstance(msg, ResultMessage):
            print(msg.result, msg.usage)

asyncio.run(main())
```

多轮会话：

```python
from agent_sdk import ClaudeSDKClient, ClaudeAgentOptions

async with ClaudeSDKClient(options) as client:
    await client.query("先读一下 main.py")
    async for msg in client.receive_response():
        ...
    await client.query("现在把里面的 bug 修掉")
    async for msg in client.receive_response():
        ...
```

命令行参数：`--model -m`、`--cwd`、`--permission-mode`、`--allowed-tools`、`--disallowed-tools`、`--tools`、
`--max-turns`、`--max-tokens`、`--temperature`、`--resume <id|latest>`、`--continue`、`--fork-session`、
`--session-dir`、`--env-file`、`--interactive / -i`、`--show-thinking`、`--list-sessions`。

---

## 2. 支持的模型

模型写成 `供应商/模型名`，不带前缀时按名字自动识别。API Key 用各家标准环境变量，或统一用 `AGENT_SDK_API_KEY` / `AGENT_SDK_BASE_URL`。

| 前缀 | 说明 | 默认 base_url | Key 环境变量 |
|---|---|---|---|
| `openai/` | OpenAI | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| `anthropic/` | Claude 原生接口 | `https://api.anthropic.com` | `ANTHROPIC_API_KEY` |
| `deepseek/` | DeepSeek（如 `deepseek/deepseek-chat`） | `https://api.deepseek.com/v1` | `DEEPSEEK_API_KEY` |
| `qwen/` | 阿里通义千问 DashScope | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `DASHSCOPE_API_KEY` |
| `zhipu/` | 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4` | `ZHIPUAI_API_KEY` |
| `moonshot/` | Kimi | `https://api.moonshot.cn/v1` | `MOONSHOT_API_KEY` |
| `siliconflow/` | 硅基流动 | `https://api.siliconflow.cn/v1` | `SILICONFLOW_API_KEY` |
| `openrouter/` | OpenRouter（模型名可带斜杠：`openrouter/x-ai/grok-4`） | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `groq/`、`together/`、`mistral/`、`xai/` | 对应厂商 | 各自官方地址 | 各自 KEY |
| `gemini/` | Google Gemini（走 OpenAI 兼容端点） | `https://generativelanguage.googleapis.com/v1beta/openai` | `GEMINI_API_KEY` |
| `ollama/` | 本地 Ollama（`ollama/qwen2.5:7b`）；直接写 `qwen2.5:7b` 也认 | `http://localhost:11434/v1` | 不需要 |
| `lmstudio/`、`vllm/` | 本地 OpenAI 兼容服务 | `:1234/v1`、`:8000/v1` | 不需要 |
| `litellm/` | 交给 litellm：`litellm/anthropic/claude-…` | — | 由 litellm 决定 |
| `任意前缀/模型` | 配了 `AGENT_SDK_BASE_URL` 就按 OpenAI 兼容发完整名；没配则回退 litellm | — | `AGENT_SDK_API_KEY` |

全局环境变量：`AGENT_SDK_MODEL`（默认模型）、`AGENT_SDK_PROVIDER`（强制供应商）、`AGENT_SDK_BASE_URL`、`AGENT_SDK_API_KEY`、`AGENT_SDK_RETRIES`（默认 3）、`AGENT_SDK_HOME`（默认 `~/.agent_sdk`）、`AGENT_SDK_PRICE_IN/OUT`（每百万 token 美元单价，用来算 `total_cost_usd`）。

会自动读取 `~/.agent_sdk/.env` 和当前工作目录的 `.env`（不覆盖已有环境变量）；仓库外部的 `.env` 用 `load_dotenv(path)` 或 CLI 的 `--env-file`。

---

## 3. 消息与事件

```python
SystemMessage(subtype="init", data={model, provider, cwd, session_id, permission_mode, tools, warnings})
AssistantMessage(content=[ThinkingBlock | TextBlock | ToolUseBlock], model=...)
UserMessage(content=[ToolResultBlock(tool_use_id, content, is_error)])     # 工具结果回执
ResultMessage(subtype="success" | "error_max_turns" | "error_during_execution",
              duration_ms, duration_api_ms, is_error, num_turns, session_id,
              total_cost_usd, usage={"input_tokens","output_tokens",...}, result, stop_reason)
```

一轮对话的消息顺序：`SystemMessage(init)` → `AssistantMessage` → `UserMessage(工具结果)` → `AssistantMessage` → … → `ResultMessage`。

内置兜底：思考型模型（如 deepseek 的 flash 系）把 `max_tokens` 全花在 `reasoning_content` 上导致正文为空时，自动翻倍预算重试（不计轮次），且**历史里不回落 `reasoning_content`**，避免第三方接口 400。

---

## 4. 工具

| 工具 | 参数 | 说明 |
|---|---|---|
| `Read` | `file_path, offset=1, limit=2000` | 带行号输出；二进制拒读 |
| `Write` | `file_path, content` | 覆盖写，自动建目录 |
| `Edit` | `file_path, old_string, new_string, replace_all=false` | 要求唯一匹配；先 Read 再 Edit |
| `Bash` | `command, timeout=120` | Windows 用 `pwsh`/`powershell`，其它用 bash；返回 `exit_code` + 输出 |
| `Glob` | `pattern, path?` | 按 mtime 倒序 |
| `Grep` | `pattern, path?, glob?, output_mode=files_with_matches\|content\|count, -i, -n, head_limit` | 正则搜内容 |
| `WebFetch` | `url, max_chars=8000` | 去标签正文 |
| `WebSearch` | `query, max_results=5` | 必应抓取 |
| `TodoWrite` | `todos=[{content,status,activeForm}]` | 待办清单，存 `ctx.state["todos"]` |
| `Task` | `description, prompt, subagent_type` | 派子智能体（仅当 `options.agents` 非空时提供） |

`options.tools=[...]` 可限定可用工具（默认全部内置）。

---

## 5. 权限

`permission_mode`：

- `default`：只读工具（Read/Glob/Grep/WebFetch/WebSearch/TodoWrite/Task）自动放行；写/执行类必须命中 `allowed_tools`，或交给 `can_use_tool` 回调，否则返回 `Permission denied` 工具错误。
- `acceptEdits`：额外自动放行 `Write` / `Edit`。
- `plan`：只读，写操作一律拒绝（提示计划模式）。
- `bypassPermissions`：全部放行。

`allowed_tools` 写法：`"Bash"`、`"Bash(git diff:*)"`、`"Read(src/**)"`、`"mcp__math__add"`、`"*"`。
`disallowed_tools` 优先级最高。

```python
from agent_sdk import PermissionResultAllow, PermissionResultDeny

async def can_use_tool(tool_name: str, input_data: dict, context) -> object:
    if tool_name == "Bash":
        return PermissionResultDeny(message="演示环境不开放 Bash")
    return PermissionResultAllow()          # 也可 PermissionResultAllow(updated_input={...})
```

---

## 6. 钩子 Hooks

```python
options = ClaudeAgentOptions(hooks={
    "PreToolUse": [{"matcher": "Bash", "hooks": [guard_bash]}],
    "PostToolUse": [HookMatcher(matcher="Write", hooks=[record])],
    "Stop": [on_stop],
})
```

回调签名 `fn(input_data, tool_use_id, context)`（可按参数个数裁剪成 2 或 1 个；sync / async 均可）。返回值都是可选 dict：

- `{"decision": "block", "reason": "..."}`：拦下（PreToolUse 拦工具 / Stop 阻止收工 / UserPromptSubmit 拦输入）
- `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"|"deny"|"ask", "permissionDecisionReason": "..."}}`
- `{"continue": false, "stopReason": "..."}`、`{"systemMessage": "..."}`

事件：`PreToolUse`、`PostToolUse`、`UserPromptSubmit`、`Stop`、`SubagentStop`、`SessionStart`、`SessionEnd`、`PreCompact`。

---

## 7. 子智能体

```python
options = ClaudeAgentOptions(
    agents={
        "reviewer": AgentDefinition(description="代码审阅员",
                                    prompt="你只做代码审阅……",
                                    tools=["Read", "Glob", "Grep"],   # 不填=继承父级（去掉 Task）
                                    model="deepseek/deepseek-reasoner"),  # 不填=继承父级模型
    },
)
```

模型调用 `Task(subagent_type="reviewer", prompt="...")` 时，引擎新建一个完整独立引擎（自己的循环、自己的会话文件 `subagents/`、自己的系统提示词与工具集）跑完，把最终结论作为 `Task` 的工具结果返回。子智能体默认不能再派 `Task`，防止递归失控。

---

## 8. 会话

- 位置：`~/.agent_sdk/projects/<cwd 转义>/<session_id>.jsonl`（`options.session_dir` 或 `AGENT_SDK_HOME` 可改）
- 每轮消息、工具调用、工具结果、ResultMessage 逐行落盘
- `resume="<id>"` / `resume="latest"` 续接；`fork_session=True` 从历史分叉新会话；`continue_conversation=True` 接该目录最近会话
- `auto_compact=True`（默认，`compact_threshold=80` 条消息）：超出后让模型把历史压成摘要并重写会话文件
- `list_sessions(cwd)` / `python -m agent_sdk --list-sessions`

---

## 9. 自定义工具（进程内）

```python
from agent_sdk import tool, create_sdk_mcp_server

@tool("add", "两数相加", {"type": "object",
                          "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                          "required": ["a", "b"]})
def add(args):
    return {"content": [{"type": "text", "text": str(args["a"] + args["b"])}]}

server = create_sdk_mcp_server("math", "1.0.0", [add])
options = ClaudeAgentOptions(mcp_servers={"math": server},
                             allowed_tools=["mcp__math__add"])
```

函数可以是 sync 或 async；返回值可以是 `{"content":[{"type":"text","text":...}]}`、普通字符串或 dict。

---

## 10. 目录结构

```
agent-sdk\
  agent_sdk\
    types.py        消息与内容块（SystemMessage/AssistantMessage/UserMessage/ResultMessage…）
    options.py      ClaudeAgentOptions / AgentDefinition / HookMatcher / 权限结果
    providers.py    OpenAI 兼容、Anthropic 原生、LiteLLM 兜底 + 模型路由 + .env 加载
    engine.py       Agent 主循环（工具调用、权限、钩子、子智能体、压缩、重试）
    client.py       query() 与 ClaudeSDKClient
    tools.py        内置工具
    permissions.py  allowed_tools 模式匹配
    hooks.py        钩子调度
    mcp.py          @tool / create_sdk_mcp_server
    session.py      会话 JSONL 落盘、resume、fork、list_sessions
    cli.py          python -m agent_sdk 命令行
  examples\
    basic.py                最小示例
    custom_tool_hooks.py    自定义工具 + 钩子 + 权限回调 + 子智能体定义
  tests\
    test_agent.py           21 个用例（用脚本化假 Provider 跑全链路，不花 token）
  examples\demo_run\        真实模型跑出来的产物（fib.py / test_fib.py / result.md）
  README.md
```

运行测试：

```powershell
cd agent-sdk
python -m unittest discover -s tests -v      # 21 tests OK
```

---

## 11. 与 Claude Agent SDK 的差异 / 已知限制

- 只支持**进程内** MCP server（`create_sdk_mcp_server`），不连接外部 stdio / HTTP MCP server。
- 不产出 `StreamEvent`（`include_partial_messages` 仅保留字段，未实现流式增量）。
- `Read` 只读文本，不解析图片/PDF；`WebSearch` 是必应页面抓取，无官方搜索 API。
- `total_cost_usd` 需要自己设置 `AGENT_SDK_PRICE_IN/OUT` 才会计算，否则为 `None`。
- `output_format` 字段保留未实现。
- Bash 在 Windows 上用 PowerShell（不是 Git Bash），跨平台脚本请写成两条或只依赖 python。
- 思考型模型的历史会丢弃 thinking 块（避免第三方接口拒收）；Anthropic 原生接口同理不回落 thinking。