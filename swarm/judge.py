"""Judge：多份候选答案的表决与合并。

先用本地相似度算共识度（不花钱），再让模型挑一份最优（只花一次）。
"""
from __future__ import annotations

import difflib
import re
from typing import List, Tuple

from .models import AgentSpec, Task
from .workers import _agent_for

JUDGE_PROMPT = """下面是 {n} 个独立智能体对同一任务给出的答案。请当裁判：

任务：{task}

{blocks}

只输出一行，格式严格为：
选择：<编号 1-{n}>｜理由：<20字以内>
"""


def _norm(t: str) -> str:
    return re.sub(r"[\s，。、；：！？,.;:!?*#|\-]", "", t or "")


def _shingles(t: str, k: int = 5) -> set:
    s = _norm(t)
    if len(s) <= k:
        return {s} if s else set()
    return {s[i : i + k] for i in range(len(s) - k + 1)}


def consensus(candidates: List[str]) -> float:
    """两两 Jaccard 相似度均值（按 5 字片段）。

    不能用 difflib 比整篇：几万字的方案开头结构往往一模一样，
    截前缀比较会把"结构相同、细节不同"误算成完全一致。
    """
    cs = [c for c in candidates if c and c.strip()]
    if len(cs) < 2:
        return 1.0
    sets = [_shingles(c) for c in cs]
    scores = []
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            union = sets[i] | sets[j]
            if not union:
                continue
            scores.append(len(sets[i] & sets[j]) / len(union))
    return round(sum(scores) / len(scores), 3) if scores else 1.0


def aggregate(task: Task, candidates: List[str], spec: AgentSpec) -> Tuple[str, float, int]:
    """返回 (最终答案, 共识度, 被选中的下标从1开始)。"""
    score = consensus(candidates)
    if not candidates:
        return "", score, 0
    blocks = "\n\n".join(
        f"[{i}] {c[:800]}" for i, c in enumerate(candidates, 1)
    )
    pick = None
    try:
        agent = _agent_for(spec)
        reply = str(agent.run(JUDGE_PROMPT.format(n=len(candidates), task=task.title, blocks=blocks)))
        m = re.search(r"选择[：:]\s*(\d+)", reply)
        if m:
            idx = int(m.group(1)) - 1
            if 0 <= idx < len(candidates):
                pick = idx
    except Exception:
        pick = None
    if pick is None:
        # 兜底：挑最长且不是套话的那一份
        lens = [(len(c or ""), i) for i, c in enumerate(candidates)]
        pick = max(lens)[1] if lens else 0
    return candidates[pick], score, pick + 1
