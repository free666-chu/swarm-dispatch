# -*- coding: utf-8 -*-
r"""
Swarms 安装自检脚本（离线可用）
用法：swarms\.venv\Scripts\python.exe test_swarm.py

A 段：把模型调用打桩，验证 Agent 构建 / 任务流转 / 工作流编排是否正常（不需要任何 Key）
B 段：.env 里填了 Key 时，用真实模型跑一次对话
"""
import os
from pathlib import Path

from dotenv import load_dotenv

_HOME = Path(__file__).resolve().parent
for _f in (_HOME.parent / "swarm_data" / ".env", _HOME / "swarms" / ".env", _HOME / ".env"):
    if _f.is_file():
        load_dotenv(_f, override=False)

# ---------------- A 段：离线打桩自检 ----------------
from litellm.types.utils import ModelResponse  # noqa: E402
import swarms.utils.litellm_wrapper as _wrap  # noqa: E402


def _mock_completion(**kwargs):
    model = kwargs.get("model") or kwargs.get("model_name") or "mock-model"
    return ModelResponse(
        id="mock-1",
        created=0,
        model=model,
        object="chat.completion",
        choices=[
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": f"[离线桩] 我是 {kwargs.get('agent_name', 'agent')}，任务已跑通。",
                },
                "finish_reason": "stop",
            }
        ],
        usage={"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
    )


_wrap.completion = _mock_completion
_wrap.acompletion = lambda **kw: _mock_completion(**kw)  # noqa: E731

from swarms import Agent, SequentialWorkflow  # noqa: E402

print("=" * 62)
print("A. 离线自检：SequentialWorkflow 两 Agent 顺序协作（模型已打桩）")
print("=" * 62)

researcher = Agent(
    agent_name="Researcher",
    system_prompt="你是调研员，负责给出结论",
    model_name="gpt-4o-mini",
    max_loops=1,
)
writer = Agent(
    agent_name="Writer",
    system_prompt="你是撰稿人，负责把结论写成一句话",
    model_name="gpt-4o-mini",
    max_loops=1,
)

out1 = researcher.run("调研多智能体框架的可用性")
print("[Researcher]", str(out1)[:120])

out2 = writer.run(f"润色：{out1}")
print("[Writer]    ", str(out2)[:120])

flow = SequentialWorkflow(agents=[researcher, writer], max_loops=1)
flow_out = flow.run("用一句话总结 swarms 的用途")
print("[Workflow]  ", str(flow_out)[:200])
print("\n✅ 离线自检通过：Agent、任务流转、SequentialWorkflow 全部正常\n")

# ---------------- B 段：真实模型 ----------------
key_map = [
    ("DEEPSEEK_API_KEY", os.getenv("SWARMS_TEST_MODEL", "deepseek/deepseek-flash")),
    ("OPENAI_API_KEY", "gpt-4o-mini"),
    ("MOONSHOT_API_KEY", "moonshot/moonshot-v1-8k"),
    ("ZHIPUAI_API_KEY", "zhipu/glm-4-flash"),
    ("DASHSCOPE_API_KEY", "dashscope/qwen-plus"),
]
real = next(
    ((os.getenv(k), m) for k, m in key_map if os.getenv(k)), None
)

if not real:
    print("B. 跳过真实模型联调：.env 里还没有填任何模型 Key。")
    print("   填好后重跑本脚本即可验证真实对话。")
else:
    import importlib
    importlib.reload(_wrap)  # 还原真实 completion
    from swarms import Agent as RealAgent
    print("=" * 62)
    print("B. 真实模型联调:", real[1])
    print("=" * 62)
    live = RealAgent(
        agent_name="LiveAgent",
        system_prompt="你是简洁的中文助手，回答不超过两句话",
        model_name=real[1],
        max_loops=1,
    )
    print("[Live]", str(live.run("用一句话说明什么是多智能体协作"))[:300])
