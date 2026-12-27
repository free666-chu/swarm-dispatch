"""agent_sdk 桥接层：把 agent_sdk（仿 Claude Agent SDK 的多模型 Agent 框架）接进蜂群系统。

- 一次性模型调用（架构师拆任务 / 使用说明 / 标准模式 Worker）走 agent_sdk 的 Provider 层；
- Harness 模式的自主循环走 agent_sdk 的 AgentEngine（原生工具调用、权限、钩子、会话 JSONL）。

模型名沿用界面里的写法（deepseek/…、openai/…、ollama/…、local/…），在这里翻译成 agent_sdk 的写法：
    local/xxx      → openai/xxx（run_swarm 已把本地 llama-server 地址写进 OPENAI_BASE_URL）
    lm_studio/xxx  → lmstudio/xxx
    dashscope/xxx  → qwen/xxx
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, List

from . import config

_SDK_ROOT: str | None = None

# 蜂群/界面里的供应商前缀 → agent_sdk 的供应商前缀
_ALIAS = {"lm_studio": "lmstudio", "dashscope": "qwen"}


def ensure_path() -> str:
    """找到 agent_sdk 目录并加入 sys.path。优先环境变量 SWARM_AGENT_SDK_PATH，其次程序目录的兄弟目录。"""
    global _SDK_ROOT
    if _SDK_ROOT:
        return _SDK_ROOT
    # 已经 pip install 过 agent_sdk 的情况：直接用装好的那份
    try:
        import importlib.util as _ilu

        _spec = _ilu.find_spec("agent_sdk")
        if _spec and _spec.origin:
            _SDK_ROOT = str(Path(_spec.origin).resolve().parent.parent)
            return _SDK_ROOT
    except Exception:  # noqa: BLE001
        pass
    cands: List[str] = []
    envp = (os.getenv("SWARM_AGENT_SDK_PATH") or "").strip()
    if envp:
        cands.append(envp)
    cands.append(str(config.HOME / "agent_sdk"))          # 发行包内自带的 agent_sdk/
    cands.append(str(config.HOME.parent / "agent_sdk"))   # 放在程序目录同级
    for c in cands:
        try:
            p = Path(c).expanduser().resolve()
        except OSError:
            continue
        if (p / "agent_sdk" / "__init__.py").is_file():
            if str(p) not in sys.path:
                sys.path.insert(0, str(p))
            _SDK_ROOT = str(p)
            return _SDK_ROOT
    raise ImportError("找不到 agent_sdk 框架：把它放在程序目录同级，或设置环境变量 SWARM_AGENT_SDK_PATH")


def sdk_model(name: str) -> str:
    """把蜂群模型名翻译成 agent_sdk 的模型名（provider/model）。"""
    name = (name or "").strip()
    if not name:
        return name
    if "/" in name:
        prefix, rest = name.split("/", 1)
        if prefix == "local":
            return "openai/" + rest
        return _ALIAS.get(prefix, prefix) + "/" + rest
    return name


def runtime_env(model: str) -> Dict[str, str]:
    """给本地模型（openai/local）补上 llama-server 地址；顺便把 venv 的 python 放进 PATH 供 Bash 工具使用。"""
    env: Dict[str, str] = {}
    m = (model or "").strip()
    if m.startswith("local/") or m.startswith("openai/local"):
        base = (os.environ.get("OPENAI_BASE_URL") or os.environ.get("OPENAI_API_BASE") or "").strip()
        if base:
            env["AGENT_SDK_BASE_URL"] = base
            env["AGENT_SDK_API_KEY"] = os.environ.get("OPENAI_API_KEY") or "sk-local"
    try:
        py_dir = str(Path(sys.executable).resolve().parent)
        path = os.environ.get("PATH", "")
        if py_dir and py_dir.lower() not in path.lower():
            env["PATH"] = py_dir + os.pathsep + path
    except Exception:
        pass
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _skills_text() -> str:
    """本轮勾选的 skill（已物化成 <SKILLS_DIR>/<slug>/SKILL.md），拼进系统提示词。"""
    d = getattr(config, "SKILLS_DIR", None)
    if not d:
        return ""
    root = Path(d)
    if not root.is_dir():
        return ""
    parts: List[str] = []
    for p in sorted(root.glob("*/SKILL.md")):
        try:
            parts.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "\n\n".join(parts).strip()[:8000]


def run_once(spec, prompt: str) -> str:
    """一次模型调用（不带工具）：走 agent_sdk 的 Provider 层，主模型失败按 MODEL_FALLBACK 降级。"""
    ensure_path()
    from agent_sdk.providers import resolve_model
    from agent_sdk.types import TextBlock, TurnMessage

    primary = config.model_for(spec)
    models: List[str] = []
    for m in [primary] + list(getattr(config, "MODEL_FALLBACK", []) or []):
        if isinstance(m, str) and m.strip() and m not in models:
            models.append(m)
    if not models:
        raise RuntimeError("没有配置模型（SWARM_MODEL 为空）")

    system = str(getattr(spec, "system_prompt", "") or "")
    skills = _skills_text()
    if skills:
        system = (system + "\n\n【本轮启用的 Skill（按需照做）】\n" + skills).strip()
    temperature = getattr(spec, "temperature", 0.3)
    history = [TurnMessage("user", [TextBlock(prompt)])]

    last_err: Exception | None = None
    for i, m in enumerate(models):
        try:
            rm = resolve_model(sdk_model(m), env=runtime_env(m))
            resp = rm.provider.complete(
                model=rm.model,
                system=system,
                history=history,
                tools=[],
                max_tokens=4096,
                temperature=float(temperature) if temperature is not None else None,
                timeout=300,
            )
            text = (resp.text or "").strip()
            if not text and resp.thinking:
                text = resp.thinking.strip()
            if i > 0:
                print(f"[降级] {getattr(spec, 'name', '?')}: {primary} 失败，改用 {m}")
            return text
        except Exception as e:  # noqa: BLE001
            last_err = e
            continue
    raise last_err if last_err is not None else RuntimeError("模型调用失败")