"""Worker 执行层：把任务变成一次真实的模型调用。

注意：Agent 实例按线程缓存，一个线程一个实例，避免多线程共用同一份记忆造成串味。
"""
from __future__ import annotations

import json
import os
import re
import threading
from typing import Dict

# 关掉框架自带的日志和面板，输出交给我们自己的事件流
os.environ.setdefault("SWARMS_GLOBAL_LOGGER_ON", "False")
os.environ.setdefault("SWARMS_LOG_FILES", "False")
os.environ.setdefault("SWARMS_VERBOSE_GLOBAL", "False")

from . import config  # noqa: E402
from .models import AgentSpec, Task  # noqa: E402

_local = threading.local()

ROLE_TASKS = {
    "planner": "拆解需求、划定模块边界，给结构化要点。",
    "builder": "给出可落地的技术方案，含数据流、关键接口、参数取值。",
    "critic": "找漏洞：技术风险、合规风险、被忽略的边界条件。不要客气。",
    "recorder": "把多方产出合并成一份条理清晰的正式文档。",
}


def _new_agent(spec: AgentSpec, model: str | None = None):
    """新建一个干净的 swarms Agent 实例（仅在 agent_sdk 不可用时的兜底路径使用）。"""
    from swarms import Agent
    skills_dir = getattr(config, "SKILLS_DIR", None)
    agent = Agent(
        agent_name=spec.name,
        system_prompt=spec.system_prompt,
        model_name=model or config.model_for(spec),
        max_loops=1,
        temperature=spec.temperature,
        print_on=False,
        verbose=False,
        retry_attempts=2,
        **({"skills_dir": str(skills_dir)} if skills_dir else {}),
    )
    if skills_dir:
        try:
            # 勾选即用：把相似度阈值调到 0，选中的 skill 全部加载进 prompt
            agent.skills.similarity_threshold = 0.0
        except Exception:
            pass
    return agent


def _agent_for(spec: AgentSpec):
    cache: Dict[str, object] = getattr(_local, "agents", None) or {}
    if spec.name not in cache:
        cache[spec.name] = _new_agent(spec)
        _local.agents = cache
    return cache[spec.name]


def build_prompt(task: Task, upstream: str = "", strict_note: str = "") -> str:
    parts = [
        f"【任务】{task.title}",
        f"【角色要求】{ROLE_TASKS.get(task.role, '按专业标准完成。')}",
        f"【具体要求】{task.instruction}",
    ]
    if upstream:
        parts.append(f"【上游产出（供参考，不要照抄）】\n{upstream}")
    if strict_note:
        parts.append(f"【纠偏】{strict_note}")
    hint = config.plugins_hint()
    if hint:
        parts.append(f"【本机插件】{hint}")
    try:
        from . import modes as _modes
        _m = _modes.get(getattr(config, "MODE", "standard"))
        if _m.get("worker_extra"):
            parts.append(_m["worker_extra"])
    except Exception:
        pass
    parts.append(
        "输出要求（必须遵守）：\n"
        f"- 中文、条目化、直接给最终内容，不少于 {config.MIN_ANSWER_CHARS} 字。\n"
        "- 只交结果，不解释过程：不要写“我先/让我/接下来/下面我来/我需要先看看/首先我要…”"
        "这类思考、计划或步骤说明。\n"
        "- 不要复述任务、不要寒暄、不要“以下是…”“希望以上内容对你有帮助”这类包装语。\n"
        "- 不要把活推回给用户：禁止出现“请把上面内容写入某文件”“请自行执行”“请按上面步骤操作”。\n"
        "- 你的回答本身就是交付物：禁止写成操作汇报（“文件已写入”“已保存”“已落盘”“路径：…”“已确认”），"
        "正文必须是成品全文；即使已经用工具落盘，也要把完整成品贴在回答里。\n"
        "- 禁止附“交付文件/文件路径/字数自检/自查清单”这类表格或清单，也不要写绝对路径；"
        "成品正文写完就结束。"
    )
    return "\n\n".join(parts)


_NARRATION = re.compile(
    r"^(让我|我先|我来|我需要|接下来|下面我|首先我|现在(我|让)|好的[，,、]?|嗯[，,、]?|"
    r"ok[，,.、]?|OK[，,.、]?|thinking|let me|first[，,]|"
    r"我(们)?先|先(看|确认|检查|写|读|列)|考虑到)",
    re.I,
)


def clean_output(text: str) -> str:
    """把模型的“过程叙述”清掉，只留成品内容。

    只做保守处理，不动正文：
    1. 整段就是一个 ``` 围栏时，解包成纯正文；
    2. 正文开头连续的自言自语行（“让我…”“我先…”）删掉；
    3. 结尾的“希望以上有帮助/如需…请告诉我”删掉。
    """
    s = (text or "").strip()
    if not s:
        return s

    # 1) 整段被一个围栏包住 → 解包
    m = re.fullmatch(r"```[a-zA-Z0-9_+-]*\s*\n([\s\S]*?)\n?```", s)
    if m:
        s = m.group(1).strip()

    lines = s.splitlines()
    # 2) 开头的过程叙述行
    k = 0
    while k < len(lines) and k < 8:
        t = lines[k].strip()
        if not t:
            k += 1
            continue
        if t.startswith(("#", ">", "-", "*", "|", "1.", "2.", "3.")) or len(t) > 80:
            break
        if _NARRATION.match(t):
            k += 1
            continue
        break
    lines = lines[k:]

    # 3) 结尾的客套收尾
    while lines:
        t = lines[-1].strip()
        if not t:
            lines.pop()
            continue
        if len(t) <= 60 and re.search(r"(希望(以上|这些|本文)|如有(需要|疑问)|如需(要)?(进一步|更多)|请(随时)?告诉我|欢迎(继续)?提问)", t):
            lines.pop()
            continue
        break
    return "\n".join(lines).strip()


def _flatten(out) -> str:
    if isinstance(out, list):  # 极少数情况下框架回传消息列表
        out = " ".join(
            str(m.get("content", "")) if isinstance(m, dict) else str(m) for m in out
        )
    return str(out).strip()


def _legacy_run_once(spec: AgentSpec, prompt: str) -> str:
    """旧的 swarms.Agent 调用（仅当 agent_sdk 框架找不到时兜底）。"""
    try:
        return _flatten(_new_agent(spec).run(prompt))
    except Exception as e:  # noqa: BLE001
        fallbacks = [m for m in getattr(config, "MODEL_FALLBACK", []) or [] if m]
        if not fallbacks:
            raise
        err = e
        for fb in fallbacks:
            try:
                print(f"[降级] {spec.name}: {config.model_for(spec)} 失败，改用 {fb}")
                return _flatten(_new_agent(spec, fb).run(prompt))
            except Exception as e2:  # noqa: BLE001
                err = e2
        raise err


def _run_once(spec: AgentSpec, prompt: str) -> str:
    """跑一次模型：走 agent_sdk 的 Provider 层（多模型通用），主模型失败按 MODEL_FALLBACK 降级。"""
    from . import agent_sdk_bridge as bridge
    try:
        bridge.ensure_path()
    except ImportError:
        return _legacy_run_once(spec, prompt)
    return bridge.run_once(spec, prompt)


def run_task(spec: AgentSpec, task: Task, upstream: str = "",
             strict_note: str = "") -> str:
    """执行一个任务：模型可以按 [[TOOL]] 协议调用真实工具，结果回填后继续。"""
    base = build_prompt(task, upstream, strict_note)

    def _finalize(raw: str) -> str:
        """清洗过程叙述；若清洗后几乎为空，说明原文本身就是交付物，保留原文。"""
        c = clean_output(raw)
        if len(c) < 20 and len((raw or "").strip()) >= 20:
            return raw.strip()
        return c

    if not getattr(config, "TOOLS_ENABLED", True):
        return _finalize(_run_once(spec, base))

    from . import tools as tools_mod
    prompt = base + "\n\n" + tools_mod.TOOL_GUIDE
    out = ""
    history = []
    for _step in range(max(1, config.TOOL_MAX_STEPS)):
        # 每一步都用全新 Agent：避免旧 memory 把上一次的 [[TOOL]] 带回来
        out = _run_once(spec, prompt)
        call = tools_mod.parse_tool_call(out)
        if not call:
            return _finalize(out)
        result = tools_mod.execute(call["name"], call.get("arguments") or {})
        history.append((call["name"], call.get("arguments") or {}, result))
        log = "\n".join(
            f"[{i}] {name}({json.dumps(args, ensure_ascii=False)[:200]})\n→ {res[:1800]}"
            for i, (name, args, res) in enumerate(history, 1)
        )
        prompt = (
            base + "\n\n" + tools_mod.TOOL_GUIDE
            + "\n\n【已执行的工具调用与结果】\n" + log
            + "\n\n请基于以上结果继续；如果已经完成，直接给出最终答案（不要再输出 [[TOOL]]）。"
        )
    # 工具步数用尽：先要一个收尾答案；仍然是空的就退化成“只用已有结果写成品”，不许再调工具
    final = _run_once(spec, prompt + "\n\n（工具步数已用尽，请直接给最终答案，不要再调用工具。）")
    if not (final or "").strip():
        final = _run_once(
            spec,
            base + "\n\n（不要调用任何工具）直接把最终成品正文写出来，不少于 "
            + str(config.MIN_ANSWER_CHARS) + " 字。",
        )
    return _finalize(final)
