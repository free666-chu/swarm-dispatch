"""Queen：把一句需求拆成带依赖关系的任务 DAG。

真实做法是让模型输出 JSON；解析失败就退回内置模板，保证骨架永远能跑。
"""
from __future__ import annotations

import json
import re
from typing import List

from . import config
from .models import PERM_WRITE, Task, new_id
from .workers import _agent_for
from .models import AgentSpec

QUEEN_PROMPT = """你是蜂群里的 Queen（总规划者）。把用户需求拆成 4-7 个子任务，形成有依赖的任务图。

只输出 JSON 数组，不要解释，不要 markdown 代码块。每个元素：
{"id":"t1","title":"短标题","role":"planner|builder|critic|recorder","instruction":"给执行者的具体要求，要具体到能直接干活","deps":["依赖的任务id"],"requires_write":true/false,"needs_vote":true/false}

规则：
- role 只能是 planner / builder / critic / recorder 之一；
- 第一个任务必须 role=planner 且 deps 为空；
- 必须有一个 critic 任务，依赖前面至少两个 builder 任务；
- 必须有一个 recorder 任务，依赖 critic，requires_write=true；
- 需要多方案表决的任务把 needs_vote 设为 true；
- deps 只能引用前面已出现过的 id。

【需求含糊时怎么办】如果用户需求很虚、缺关键信息（比如没说目标用户、交付物形式、约束），不要空想跑偏：
- 第一个 planner 任务里必须写明：3-5 条关键假设、需要向用户确认的问题清单、以及本轮采用的范围边界；然后按最合理的假设继续推进，不要停下来等回答。
- 把"用户确认"当成可选，先给出可用默认值并标注"假设"。

【执行者能用的真实工具】Worker 可以真正调用：
web_search / web_fetch（联网查实时资料）、run_python / run_shell（跑代码、跑测试）、
browser_dom / browser_screenshot（用浏览器打开网页）、make_pptx / make_xlsx / make_image（生成 PPT/Excel/图片到 published/）。
需要在任务 instruction 里明确要求使用这些工具：涉及实时信息→web_search/web_fetch；涉及代码/验证→run_python；
涉及 PPT/Excel/图片→make_pptx/make_xlsx/make_image。

【instruction 写法硬约束】instruction 只描述"要产出什么"，不要要求执行者汇报过程：
- 禁止出现"回报路径""给出文件路径""附上字数自检""列出交付文件表""说明你做了什么"这类要求，交付由系统自动收文件；
- 要求的是成品本身（正文、表格、图表、代码），执行者的回答就是成品。
"""


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start : end + 1])
    except Exception:
        return None


def _to_tasks(raw: List[dict]) -> List[Task]:
    tasks: List[Task] = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        role = item.get("role", "builder")
        if role not in ("planner", "builder", "critic", "recorder"):
            role = "builder"
        deps = item.get("deps", []) or []
        if not isinstance(deps, list):
            deps = []
        # 依赖只能引用已出现的 id；引用未知 id 说明模型产出非法，整份退回内置剧本
        if any(d not in seen for d in deps):
            return []
        task_id = item.get("id") or new_id()
        if task_id in seen:
            return []  # 重复 id 会被任务池静默吞掉，退回内置剧本
        tasks.append(
            Task(
                task_id=task_id,
                title=str(item.get("title", "未命名任务"))[:40],
                role=role,
                instruction=str(item.get("instruction", "")),
                deps=list(deps),
                required_perm=PERM_WRITE if item.get("requires_write") else None,
                needs_vote=bool(item.get("needs_vote")),
            )
        )
        seen.add(task_id)
    return tasks


def fallback_plan(goal: str) -> List[Task]:
    """模型不给力时的兜底剧本，保证调度链路可演示。"""
    return [
        Task("t1", "需求拆解", "planner",
             f"把需求拆成功能模块，列出模块边界与数据流：{goal}"),
        Task("t2", "抓取与采集方案", "builder",
             "设计数据采集方案。给出接口/页面解析思路、反爬应对、失败重试策略、参数取值。",
             deps=["t1"], required_perm=PERM_WRITE),
        Task("t3", "数据模型与规则引擎", "builder",
             "设计数据结构与校验规则。给出字段、索引、冲突检测算法与阈值。",
             deps=["t1"], required_perm=PERM_WRITE),
        Task("t4", "交互与提醒链路", "builder",
             "设计用户侧交互与提醒。给出触发时机、通道、失败降级方案。",
             deps=["t1"], required_perm=PERM_WRITE, needs_vote=True),
        Task("t5", "交叉评审", "critic",
             "评审 t2/t3/t4 的产出，指出技术风险、合规风险、遗漏的边界条件。",
             deps=["t2", "t3", "t4"]),
        Task("t6", "汇总成文", "recorder",
             "把上游所有产出合并成一份落地文档，含架构图文字描述、迭代计划、验收标准。",
             deps=["t5"], required_perm=PERM_WRITE),
    ]


def plan(goal: str, spec: AgentSpec) -> List[Task]:
    agent = _agent_for(spec)
    prompt = f"{QUEEN_PROMPT}\n\n用户需求：{goal}"
    hint = config.plugins_hint()
    if hint:
        prompt += f"\n\n{hint}"
    try:
        from . import modes as _modes
        _m = _modes.get(getattr(config, "MODE", "standard"))
        if _m.get("queen_extra"):
            prompt += f"\n\n{_m['queen_extra']}"
    except Exception:
        pass
    try:
        raw = agent.run(prompt)
        data = _extract_json(str(raw))
        tasks = _to_tasks(data) if data else []
    except Exception:
        tasks = []
    roles = {t.role for t in tasks}
    # 首个 planner + 必须有 critic 和 recorder，否则拿不到评审与正式交付
    if (len(tasks) < 3 or tasks[0].role != "planner"
            or "critic" not in roles or "recorder" not in roles):
        tasks = fallback_plan(goal)
        tasks[0].instruction = f"{tasks[0].instruction}\n目标：{goal}"
    return tasks
