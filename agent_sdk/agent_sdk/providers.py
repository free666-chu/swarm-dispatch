"""模型接入层：一套内部消息格式，三种接入方式，覆盖市面上的大多数模型。

    1. OpenAICompatProvider  —— 任何 OpenAI /chat/completions 兼容接口：
       OpenAI、DeepSeek、通义千问(DashScope)、智谱 GLM、Kimi(Moonshot)、硅基流动、
       OpenRouter、Groq、Together、xAI、Mistral、Gemini(OpenAI 兼容端点)、
       Ollama / LM Studio / vLLM 等本地服务
    2. AnthropicProvider    —— Claude 原生 /v1/messages 接口
    3. LiteLLMProvider      —— 装了 litellm 就交给它兜底（100+ 供应商）

模型写法：  "provider/model"，例如
    deepseek/deepseek-chat     openai/gpt-4o        anthropic/claude-sonnet-4-5
    qwen/qwen-max              zhipu/glm-4.6         gemini/gemini-2.5-pro
    ollama/qwen2.5:7b          openrouter/xxx       litellm/<litellm 的模型串>
不带前缀时按模型名猜供应商。

环境变量：
    AGENT_SDK_MODEL        默认模型
    AGENT_SDK_BASE_URL     覆盖 base_url（自建网关）
    AGENT_SDK_API_KEY      覆盖 api_key
    AGENT_SDK_PROVIDER     强制供应商
    以及各家自己的 KEY：OPENAI_API_KEY / DEEPSEEK_API_KEY / DASHSCOPE_API_KEY /
    ZHIPUAI_API_KEY / MOONSHOT_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY ...
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import requests

from .types import (
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    TurnMessage,
)


# ---------------------------------------------------------------- 通用数据结构
@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str = ""
    thinking: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    stop_reason: str = ""          # end_turn | tool_use | max_tokens | other
    usage: dict = field(default_factory=dict)   # input_tokens / output_tokens / cache_*
    raw: Optional[dict] = None


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, status: int = 0, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


# ---------------------------------------------------------------- .env 读取
def load_dotenv(path) -> Dict[str, str]:
    """读取 KEY=VALUE 形式的 .env 文件，写进 os.environ（已存在的不覆盖）。返回新增的键值。"""
    from pathlib import Path

    p = Path(path).expanduser()
    added: Dict[str, str] = {}
    if not p.is_file():
        return added
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        if k and k not in os.environ:
            os.environ[k] = v
            added[k] = v
    return added


def autoload_env(cwd: str) -> None:
    """自动加载 ~/.agent_sdk/.env 与 cwd/.env（不覆盖已有环境变量）。"""
    from pathlib import Path

    load_dotenv(Path.home() / ".agent_sdk" / ".env")
    load_dotenv(Path(cwd) / ".env")


# ---------------------------------------------------------------- 消息转换
def _result_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                else:
                    parts.append(json.dumps(item, ensure_ascii=False))
            else:
                parts.append(str(item))
        return "\n".join(parts)
    return str(content)


def to_openai_messages(system: str, history: List[TurnMessage]) -> List[dict]:
    msgs: List[dict] = []
    if system:
        msgs.append({"role": "system", "content": system})
    for turn in history:
        if turn.role == "assistant":
            texts = [b.text for b in turn.blocks if isinstance(b, TextBlock)]
            # 第三方接口普遍拒收历史里的 thinking / reasoning_content，这里直接丢弃
            calls = [b for b in turn.blocks if isinstance(b, ToolUseBlock)]
            m: dict = {"role": "assistant", "content": "\n".join(texts) if texts else ""}
            if calls:
                m["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.name,
                            "arguments": json.dumps(c.input or {}, ensure_ascii=False),
                        },
                    }
                    for c in calls
                ]
            msgs.append(m)
        else:
            texts: List[str] = []
            for b in turn.blocks:
                if isinstance(b, ToolResultBlock):
                    msgs.append({
                        "role": "tool",
                        "tool_call_id": b.tool_use_id,
                        "content": _result_text(b.content),
                    })
                elif isinstance(b, TextBlock):
                    if b.text:
                        texts.append(b.text)
            if texts:
                msgs.append({"role": "user", "content": "\n".join(texts)})
    return msgs


def to_openai_tools(tools: List[dict]) -> List[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
            },
        }
        for t in tools
    ]


def _openai_content_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for p in content:
            if isinstance(p, dict):
                out.append(str(p.get("text") or p.get("content") or ""))
            else:
                out.append(str(p))
        return "".join(out)
    return str(content)


def parse_openai_response(data: dict) -> LLMResponse:
    if "choices" not in data:
        err = data.get("error")
        raise ProviderError("响应里没有 choices：" + json.dumps(err or data, ensure_ascii=False)[:400])
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    text = _openai_content_text(msg.get("content"))
    thinking = str(msg.get("reasoning_content") or msg.get("reasoning") or msg.get("thinking") or "")
    calls: List[ToolCall] = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments")
        if isinstance(raw_args, dict):
            args = raw_args
        elif isinstance(raw_args, str):
            try:
                args = json.loads(raw_args) if raw_args.strip() else {}
                if not isinstance(args, dict):
                    args = {"value": args}
            except ValueError:
                args = {"_raw_arguments": raw_args}
        else:
            args = {}
        calls.append(ToolCall(
            id=str(tc.get("id") or ("call_" + uuid.uuid4().hex[:12])),
            name=str(fn.get("name") or ""),
            arguments=args,
        ))
    fin = str(choice.get("finish_reason") or "")
    stop = {"stop": "end_turn", "length": "max_tokens",
            "tool_calls": "tool_use", "function_call": "tool_use"}.get(fin, fin or "end_turn")
    if calls and stop == "end_turn":
        stop = "tool_use"
    usage_raw = data.get("usage") or {}
    usage = {
        "input_tokens": int(usage_raw.get("prompt_tokens") or 0),
        "output_tokens": int(usage_raw.get("completion_tokens") or 0),
    }
    if usage_raw.get("prompt_cache_hit_tokens"):
        usage["cache_read_input_tokens"] = int(usage_raw["prompt_cache_hit_tokens"])
    details = usage_raw.get("prompt_tokens_details") or {}
    if isinstance(details, dict) and details.get("cached_tokens"):
        usage["cache_read_input_tokens"] = int(details["cached_tokens"])
    return LLMResponse(text=text, thinking=thinking, tool_calls=calls,
                       stop_reason=stop, usage=usage, raw=data)


# ---------------------------------------------------------------- Provider 基类
class Provider:
    name = "provider"

    def _complete(self, *, model: str, system: str, history: List[TurnMessage],
                  tools: List[dict], max_tokens: int,
                  temperature: Optional[float], timeout: float) -> LLMResponse:
        raise NotImplementedError

    def complete(self, *, model: str, system: str, history: List[TurnMessage],
                 tools: List[dict], max_tokens: int = 8192,
                 temperature: Optional[float] = None, timeout: float = 180) -> LLMResponse:
        attempts = 3
        try:
            attempts = max(1, int(os.environ.get("AGENT_SDK_RETRIES", "3")))
        except ValueError:
            pass
        last: Optional[ProviderError] = None
        for i in range(attempts):
            try:
                return self._complete(model=model, system=system, history=history,
                                      tools=tools, max_tokens=max_tokens,
                                      temperature=temperature, timeout=timeout)
            except ProviderError as e:
                last = e
                if not e.retryable or i == attempts - 1:
                    raise
                time.sleep(1.5 * (i + 1))
        raise last or ProviderError("未知错误")


def _post_json(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as e:
        raise ProviderError(f"请求失败 {url}: {type(e).__name__}: {e}", retryable=True)
    if r.status_code >= 400:
        body = r.text[:600]
        retryable = r.status_code in (408, 409, 425, 429, 500, 502, 503, 504, 529)
        raise ProviderError(f"HTTP {r.status_code} {url}: {body}", status=r.status_code, retryable=retryable)
    try:
        return r.json()
    except ValueError:
        raise ProviderError(f"响应不是 JSON（{url}）: {r.text[:300]}")


# ---------------------------------------------------------------- OpenAI 兼容
class OpenAICompatProvider(Provider):
    def __init__(self, base_url: str, api_key: str = "", name: str = "openai",
                 extra: Optional[dict] = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.name = name
        self.extra = dict(extra or {})

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _complete(self, *, model: str, system: str, history: List[TurnMessage],
                  tools: List[dict], max_tokens: int,
                  temperature: Optional[float], timeout: float) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"
        payload: Dict[str, Any] = {
            "model": model,
            "messages": to_openai_messages(system, history),
            "max_tokens": int(max_tokens),
        }
        if tools:
            payload["tools"] = to_openai_tools(tools)
            payload["tool_choice"] = "auto"
        if temperature is not None:
            payload["temperature"] = float(temperature)
        payload.update(self.extra)

        try:
            data = _post_json(url, self._headers(), payload, timeout)
        except ProviderError as e:
            msg = str(e)
            if e.status == 400 and "temperature" in msg and "temperature" in payload:
                payload.pop("temperature", None)
                data = _post_json(url, self._headers(), payload, timeout)
            elif e.status == 400 and "max_tokens" in msg and "max_tokens" in payload:
                payload["max_completion_tokens"] = payload.pop("max_tokens")
                data = _post_json(url, self._headers(), payload, timeout)
            else:
                raise
        return parse_openai_response(data)


# ---------------------------------------------------------------- Anthropic 原生
def _to_anthropic_messages(history: List[TurnMessage]) -> List[dict]:
    out: List[dict] = []
    for turn in history:
        blocks: List[dict] = []
        if turn.role == "assistant":
            for b in turn.blocks:
                if isinstance(b, TextBlock) and b.text:
                    blocks.append({"type": "text", "text": b.text})
                elif isinstance(b, ToolUseBlock):
                    blocks.append({"type": "tool_use", "id": b.id, "name": b.name,
                                   "input": b.input or {}})
        else:
            for b in turn.blocks:
                if isinstance(b, ToolResultBlock):
                    blocks.append({
                        "type": "tool_result",
                        "tool_use_id": b.tool_use_id,
                        "content": _result_text(b.content),
                        **({"is_error": True} if b.is_error else {}),
                    })
                elif isinstance(b, TextBlock) and b.text:
                    blocks.append({"type": "text", "text": b.text})
        if not blocks:
            continue
        if out and out[-1]["role"] == turn.role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": turn.role, "content": blocks})
    return out


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, base_url: str = "https://api.anthropic.com", api_key: str = ""):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _complete(self, *, model: str, system: str, history: List[TurnMessage],
                  tools: List[dict], max_tokens: int,
                  temperature: Optional[float], timeout: float) -> LLMResponse:
        url = f"{self.base_url}/v1/messages"
        payload: Dict[str, Any] = {
            "model": model,
            "max_tokens": int(max_tokens),
            "messages": _to_anthropic_messages(history),
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [
                {"name": t["name"], "description": t.get("description", ""),
                 "input_schema": t.get("input_schema") or {"type": "object", "properties": {}}}
                for t in tools
            ]
        if temperature is not None:
            payload["temperature"] = float(temperature)
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        data = _post_json(url, headers, payload, timeout)
        texts, thinks, calls = [], [], []
        for blk in data.get("content") or []:
            if not isinstance(blk, dict):
                continue
            kind = blk.get("type")
            if kind == "text":
                texts.append(str(blk.get("text") or ""))
            elif kind == "thinking":
                thinks.append(str(blk.get("thinking") or ""))
            elif kind == "tool_use":
                calls.append(ToolCall(
                    id=str(blk.get("id") or ("toolu_" + uuid.uuid4().hex[:12])),
                    name=str(blk.get("name") or ""),
                    arguments=blk.get("input") if isinstance(blk.get("input"), dict) else {},
                ))
        stop_raw = str(data.get("stop_reason") or "")
        stop = {"end_turn": "end_turn", "tool_use": "tool_use",
                "max_tokens": "max_tokens", "stop_sequence": "end_turn"}.get(stop_raw, stop_raw or "end_turn")
        if calls and stop == "end_turn":
            stop = "tool_use"
        u = data.get("usage") or {}
        usage = {
            "input_tokens": int(u.get("input_tokens") or 0),
            "output_tokens": int(u.get("output_tokens") or 0),
        }
        if u.get("cache_read_input_tokens"):
            usage["cache_read_input_tokens"] = int(u["cache_read_input_tokens"])
        if u.get("cache_creation_input_tokens"):
            usage["cache_creation_input_tokens"] = int(u["cache_creation_input_tokens"])
        return LLMResponse(text="\n".join(t for t in texts if t),
                           thinking="\n".join(t for t in thinks if t),
                           tool_calls=calls, stop_reason=stop, usage=usage, raw=data)


# ---------------------------------------------------------------- LiteLLM 兜底
class LiteLLMProvider(Provider):
    name = "litellm"

    def __init__(self, model_id: str, api_key: Optional[str] = None, api_base: Optional[str] = None):
        self.model_id = model_id
        self.api_key = api_key
        self.api_base = api_base

    def _complete(self, *, model: str, system: str, history: List[TurnMessage],
                  tools: List[dict], max_tokens: int,
                  temperature: Optional[float], timeout: float) -> LLMResponse:
        try:
            import litellm  # type: ignore
        except ImportError:
            raise ProviderError("未安装 litellm：pip install litellm，或改用带前缀的模型写法")
        kwargs: Dict[str, Any] = {
            "model": self.model_id,
            "messages": to_openai_messages(system, history),
            "max_tokens": int(max_tokens),
            "timeout": timeout,
        }
        if tools:
            kwargs["tools"] = to_openai_tools(tools)
            kwargs["tool_choice"] = "auto"
        if temperature is not None:
            kwargs["temperature"] = float(temperature)
        if self.api_key:
            kwargs["api_key"] = self.api_key
        if self.api_base:
            kwargs["api_base"] = self.api_base
        try:
            resp = litellm.completion(**kwargs)
        except Exception as e:  # noqa: BLE001
            text = str(e).lower()
            retryable = any(k in text for k in ("rate", "429", "timeout", "timed out", "503", "502", "overload", "connection"))
            raise ProviderError(f"litellm 调用失败: {type(e).__name__}: {e}", retryable=retryable)
        data = resp.model_dump() if hasattr(resp, "model_dump") else (resp.dict() if hasattr(resp, "dict") else resp)
        return parse_openai_response(data)


# ---------------------------------------------------------------- 供应商表与路由
@dataclass
class ProviderPreset:
    key: str
    base_url: str
    key_envs: tuple = ()
    default_key: str = ""
    style: str = "openai"     # openai | anthropic


PRESETS: Dict[str, ProviderPreset] = {
    "openai": ProviderPreset("openai", "https://api.openai.com/v1", ("OPENAI_API_KEY",)),
    "anthropic": ProviderPreset("anthropic", "https://api.anthropic.com",
                                ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), style="anthropic"),
    "deepseek": ProviderPreset("deepseek", "https://api.deepseek.com/v1", ("DEEPSEEK_API_KEY",)),
    "qwen": ProviderPreset("qwen", "https://dashscope.aliyuncs.com/compatible-mode/v1",
                           ("DASHSCOPE_API_KEY", "QWEN_API_KEY")),
    "zhipu": ProviderPreset("zhipu", "https://open.bigmodel.cn/api/paas/v4",
                            ("ZHIPUAI_API_KEY", "ZHIPU_API_KEY")),
    "moonshot": ProviderPreset("moonshot", "https://api.moonshot.cn/v1", ("MOONSHOT_API_KEY",)),
    "siliconflow": ProviderPreset("siliconflow", "https://api.siliconflow.cn/v1", ("SILICONFLOW_API_KEY",)),
    "openrouter": ProviderPreset("openrouter", "https://openrouter.ai/api/v1", ("OPENROUTER_API_KEY",)),
    "groq": ProviderPreset("groq", "https://api.groq.com/openai/v1", ("GROQ_API_KEY",)),
    "together": ProviderPreset("together", "https://api.together.xyz/v1", ("TOGETHER_API_KEY",)),
    "mistral": ProviderPreset("mistral", "https://api.mistral.ai/v1", ("MISTRAL_API_KEY",)),
    "xai": ProviderPreset("xai", "https://api.x.ai/v1", ("XAI_API_KEY",)),
    "gemini": ProviderPreset("gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
                             ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
    "ollama": ProviderPreset("ollama", "http://localhost:11434/v1", (), default_key="ollama"),
    "lmstudio": ProviderPreset("lmstudio", "http://localhost:1234/v1", (), default_key="lm-studio"),
    "vllm": ProviderPreset("vllm", "http://localhost:8000/v1", (), default_key="vllm"),
}


def _first_env(env: Dict[str, str], names) -> str:
    for n in names:
        v = (env.get(n) or "").strip()
        if v:
            return v
    return ""


@dataclass
class ResolvedModel:
    provider: Provider
    model: str
    note: str = ""


def _make_openai(preset: ProviderPreset, model_id: str, env: Dict[str, str],
                 base_override: str, key_override: str) -> ResolvedModel:
    base = base_override or preset.base_url
    # openai/ 前缀也尊重 OPENAI_BASE_URL / OPENAI_API_BASE（本地 llama.cpp、vLLM、自建网关都用它）
    if preset.key == "openai" and not (base_override or "").strip():
        env_base = (env.get("OPENAI_BASE_URL") or env.get("OPENAI_API_BASE") or "").strip()
        if env_base:
            base = env_base
    if preset.key == "ollama" and not base_override and env.get("OLLAMA_HOST"):
        host = env["OLLAMA_HOST"].strip().rstrip("/")
        base = host if host.endswith("/v1") else host + "/v1"
    key = key_override or _first_env(env, preset.key_envs) or preset.default_key
    if not key:
        raise ProviderError(
            f"缺少 {preset.key} 的 API Key：请设置环境变量 {' / '.join(preset.key_envs)}，"
            "或设置 AGENT_SDK_API_KEY"
        )
    return ResolvedModel(OpenAICompatProvider(base_url=base, api_key=key, name=preset.key), model_id)


def _make_anthropic(model_id: str, env: Dict[str, str],
                    base_override: str, key_override: str) -> ResolvedModel:
    preset = PRESETS["anthropic"]
    base = base_override or preset.base_url
    key = key_override or _first_env(env, preset.key_envs)
    if not key:
        raise ProviderError("缺少 ANTHROPIC_API_KEY")
    return ResolvedModel(AnthropicProvider(base_url=base, api_key=key), model_id)


def resolve_model(model: Optional[str] = None,
                  env: Optional[Dict[str, str]] = None) -> ResolvedModel:
    """把 'provider/model' 解析成 (Provider, 实际发给接口的模型名)。"""
    merged: Dict[str, str] = dict(os.environ)
    if env:
        merged.update({k: str(v) for k, v in env.items()})
    name = (model or merged.get("AGENT_SDK_MODEL") or "").strip()
    if not name:
        raise ProviderError("没有指定模型：设置 options.model 或环境变量 AGENT_SDK_MODEL")

    base_override = (merged.get("AGENT_SDK_BASE_URL") or "").strip()
    key_override = (merged.get("AGENT_SDK_API_KEY") or "").strip()
    forced = (merged.get("AGENT_SDK_PROVIDER") or "").strip().lower()

    prefix = ""
    rest = name
    if "/" in name:
        prefix, rest = name.split("/", 1)
        prefix = prefix.lower()

    if forced in PRESETS and forced != "litellm":
        preset = PRESETS[forced]
        mid = rest if prefix == forced else name
        if preset.style == "anthropic":
            return _make_anthropic(mid, merged, base_override, key_override)
        return _make_openai(preset, mid, merged, base_override, key_override)
    if forced == "litellm":
        return ResolvedModel(LiteLLMProvider(name), merged.get("AGENT_SDK_API_KEY"),
                             merged.get("AGENT_SDK_BASE_URL"))

    if prefix == "litellm":
        return ResolvedModel(LiteLLMProvider(rest), key_override or None, base_override or None)

    if prefix in PRESETS:
        preset = PRESETS[prefix]
        if preset.style == "anthropic":
            return _make_anthropic(rest, merged, base_override, key_override)
        return _make_openai(preset, rest, merged, base_override, key_override)

    if prefix:
        # 不认识的 "xxx/model"：有自建网关地址就按 OpenAI 兼容发完整名，否则交给 litellm
        if base_override:
            key = key_override or merged.get("OPENAI_API_KEY", "") or "sk-none"
            return ResolvedModel(OpenAICompatProvider(base_override, key, name=prefix), name)
        return ResolvedModel(LiteLLMProvider(name))

    # 没有前缀：按名字猜
    low = name.lower()
    if ":" in low:   # qwen2.5:7b 之类，按 Ollama 标签处理
        return _make_openai(PRESETS["ollama"], name, merged, base_override, key_override)
    rules = [
        (("claude",), "anthropic"),
        (("gpt-", "gpt4", "gpt5", "chatgpt", "o1-", "o3-", "o4-"), "openai"),
        (("deepseek",), "deepseek"),
        (("qwen", "qwq", "dashscope"), "qwen"),
        (("glm", "zhipu", "chatglm"), "zhipu"),
        (("kimi", "moonshot"), "moonshot"),
        (("gemini",), "gemini"),
        (("grok",), "xai"),
        (("mistral", "mixtral", "codestral", "magistral", "devstral"), "mistral"),
    ]
    for keys, pkey in rules:
        if any(k in low for k in keys):
            preset = PRESETS[pkey]
            if preset.style == "anthropic":
                return _make_anthropic(name, merged, base_override, key_override)
            return _make_openai(preset, name, merged, base_override, key_override)
    if any(k in low for k in ("llama", "gemma", "phi-", "qwen", "glm", "mistral")):
        return _make_openai(PRESETS["ollama"], name, merged, base_override, key_override)
    if base_override:
        key = key_override or merged.get("OPENAI_API_KEY", "") or "sk-none"
        return ResolvedModel(OpenAICompatProvider(base_override, key, name="openai-compat"), name)
    return ResolvedModel(LiteLLMProvider(name))