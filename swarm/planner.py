"""任务拆分：主模型当架构师，把一句话需求拆成若干可并行的模块任务。

拆不动就退回单任务，不阻塞运行。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from .models import AgentSpec

PLAN_RULES = """你是软件架构师。用户给一句话需求，你把它拆成若干模块任务，交给不同的执行体分头实现，
最后拼成一个能跑的东西。

硬性要求：
1. 任务数 2-5 个。如果需求本身只有一个模块，就只给 1 个任务，不要硬拆。
2. 其中恰好一个是"集成任务"：deps 列出其它所有任务 id，负责把各模块接起来、写入口和冒烟测试。
3. 每个任务只拥有互不重叠的文件，文件名用相对路径（如 storage.py）。两个任务不许写同一个文件。
4. 除集成任务外，其余任务之间不要有依赖，让它们能并行。
5. 非集成任务必须在 instruction 里写死接口：函数名、参数、返回值。下游会照此调用，接口名不许改。
6. outputs 是该任务必须交出的文件列表；工程类任务每个文件都要能被 python 直接跑或 import。
7. 不要拆出"写文档""做评审"这种任务，只拆能产出文件的活。

只输出一个 JSON，不要任何解释文字：
{"tasks":[{"id":"t1","title":"模块名","instruction":"要实现什么 + 接口签名 + 只能写哪些文件",
 "outputs":["storage.py"],"deps":[],"weight":2}]}"""


def _strip(text: str) -> Dict[str, Any] | None:
    text = re.sub(r"```[a-zA-Z]*", "", text or "").strip()
    depth, start = 0, -1
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    return json.loads(text[start:i + 1])
                except json.JSONDecodeError:
                    start = -1
    return None


def validate(tasks: List[Dict[str, Any]]) -> List[str]:
    errs: List[str] = []
    if not tasks:
        return ["没有任务"]
    if len(tasks) > 5:
        errs.append("任务超过 5 个")
    ids = [t.get("id") for t in tasks]
    if len(set(ids)) != len(ids):
        errs.append("任务 id 重复")
    id_set = set(ids)
    outs = [f for t in tasks for f in t.get("outputs", [])]
    if len(set(outs)) != len(outs):
        dup = sorted({f for f in outs if outs.count(f) > 1})
        errs.append("文件被多个任务重复拥有: " + "、".join(dup))
    for t in tasks:
        for d in t.get("deps", []):
            if d not in id_set:
                errs.append("%s 依赖不存在的 %s" % (t.get("id"), d))
        if not t.get("outputs"):
            errs.append("%s 没有 outputs" % t.get("id"))
    seen, stack = set(), []

    def dfs(tid: str) -> None:
        if tid in stack:
            errs.append("依赖成环: " + " → ".join(stack + [tid]))
            return
        if tid in seen:
            return
        stack.append(tid)
        node = next((t for t in tasks if t.get("id") == tid), None) or {}
        for d in node.get("deps", []):
            dfs(d)
        stack.pop()
        seen.add(tid)

    for tid in ids:
        dfs(tid)
    return errs


def plan(goal: str, events=None) -> List[Dict[str, Any]]:
    """返回任务列表；拆不出来就退化为单任务。"""
    spec = AgentSpec(
        name="架构师",
        roles=["planner"],
        perms=[],
        system_prompt="你是软件架构师，负责模块划分和接口定义。",
        temperature=0.2,
    )
    from .workers import _run_once

    prompt = "【需求】" + goal + "\n\n" + PLAN_RULES
    fallback = [{
        "id": "h1", "title": "整体实现", "instruction": goal,
        "outputs": [], "deps": [], "weight": 1,
    }]
    for _ in range(2):
        try:
            doc = _strip(_run_once(spec, prompt))
        except Exception as e:  # noqa: BLE001
            if events is not None:
                events.write("plan_error", detail=f"{type(e).__name__}: {e}"[:200])
            return fallback
        if not doc or not isinstance(doc.get("tasks"), list):
            prompt += "\n\n上次输出不是合法 JSON，重新只输出 JSON。"
            continue
        tasks = doc["tasks"]
        if len(tasks) == 1:
            return tasks
        errs = validate(tasks)
        if not errs:
            return tasks
        prompt += "\n\n上次的划分有问题：\n- " + "\n- ".join(errs) + "\n修正后重新只输出 JSON。"
    return fallback
