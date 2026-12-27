"""蜂群系统骨架（swarms 之上的调度层）。

模块地图
- config     : 所有可调参数
- models     : Task / AgentSpec / 权限点 / 状态机
- pool       : 任务池（依赖 DAG、原子领取、超时回队、断点续跑）
- guard      : 权限隔离闸门 + 反偷懒检测
- workers    : Worker 执行层（真实模型调用）
- queen      : 需求 → 任务 DAG
- judge      : 多答案投票表决
- orchestrator: 调度器主循环
- telemetry  : 事件流与统计
"""
from . import config  # noqa: F401

__all__ = ["config"]
