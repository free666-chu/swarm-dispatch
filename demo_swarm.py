# -*- coding: utf-8 -*-
r"""
真实多 Agent 协作演示（DeepSeek）
用法：python demo_swarm.py
"""
from pathlib import Path

from dotenv import load_dotenv

_HOME = Path(__file__).resolve().parent
for _f in (_HOME.parent / "swarm_data" / ".env", _HOME / "swarms" / ".env", _HOME / ".env"):
    if _f.is_file():
        load_dotenv(_f, override=False)

from swarms import Agent, ConcurrentWorkflow, AgentRearrange  # noqa: E402

MODEL = "deepseek/deepseek-flash"

analyst = Agent(
    agent_name="Analyst",
    system_prompt="你是技术分析师，回答控制在80字以内，只讲要点",
    model_name=MODEL,
    max_loops=1,
    temperature=0.3,
)
critic = Agent(
    agent_name="Critic",
    system_prompt="你是批判者，指出方案的漏洞，回答控制在80字以内",
    model_name=MODEL,
    max_loops=1,
    temperature=0.3,
)
planner = Agent(
    agent_name="Planner",
    system_prompt="你是规划者，给出可执行的三步计划，回答控制在120字以内",
    model_name=MODEL,
    max_loops=1,
    temperature=0.3,
)

TOPIC = "大学生用多智能体做课程表自动化助手"

print("=" * 62)
print("1. ConcurrentWorkflow 并发：分析师 + 批判者 同时开工")
print("=" * 62)
concurrent = ConcurrentWorkflow(agents=[analyst, critic], max_loops=1)
res = concurrent.run(f"针对主题「{TOPIC}」，给出你的判断")
for item in res:
    print(f"[{item.get('role')}] {item.get('content', '')[:200]}")

print()
print("=" * 62)
print("2. AgentRearrange 串行接力：分析师 → 批判者 → 规划者")
print("=" * 62)
flow = AgentRearrange(
    agents=[analyst, critic, planner],
    flow="Analyst -> Critic -> Planner",
    max_loops=1,
)
out = flow.run(f"主题：{TOPIC}")
print(str(out)[-500:])
