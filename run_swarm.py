# -*- coding: utf-8 -*-
r"""蜂群系统演示入口。

用法：
    python run_swarm.py                 # 全新一轮
    python run_swarm.py --resume        # 接着上次中断的进度跑
    python run_swarm.py --goal "自定义需求"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from swarm import config  # noqa: E402
from swarm.guard import PermissionDenied, PermissionGuard  # noqa: E402
from swarm.models import (PERM_NET, PERM_READ, PERM_READ_ALL, PERM_WRITE,  # noqa: E402
                          PERM_WRITE_FINAL, AgentSpec)
from swarm.orchestrator import Orchestrator  # noqa: E402
from swarm.pool import TaskPool  # noqa: E402
from swarm.queen import plan  # noqa: E402
from swarm.telemetry import EventLog  # noqa: E402

DEFAULT_GOAL = "给大学生做一套课程表自动化助手：自动抓取教务系统课表、检测时间冲突、课前提醒"

# 蜂群编制：注意每人手里的权限不一样，这就是隔离的基础
QUEEN = AgentSpec(
    name="Queen",
    roles=["planner"],
    perms=[PERM_READ],  # 只规划，不落盘
    system_prompt="你是蜂群总规划者，擅长把模糊需求拆成可并行的任务图。",
    temperature=0.2,
)
BUILDER_A = AgentSpec(
    name="Builder-A",
    roles=["builder"],
    perms=[PERM_READ, PERM_WRITE, PERM_NET],  # 能写自己的沙箱、能联网
    system_prompt="你是工程实现者，给方案要具体到接口、参数、异常处理。",
    temperature=0.4,
)
BUILDER_B = AgentSpec(
    name="Builder-B",
    roles=["builder"],
    perms=[PERM_READ, PERM_WRITE],  # 不能联网
    system_prompt="你是偏保守的工程实现者，优先考虑稳定性与可维护性。",
    temperature=0.5,
)
CRITIC = AgentSpec(
    name="Critic",
    roles=["critic"],
    perms=[PERM_READ, PERM_READ_ALL],  # 能看所有人的产出，但一个字都改不了
    system_prompt="你是严苛的评审者，专挑漏洞、伪需求和没算清的成本。",
    temperature=0.3,
)
RECORDER = AgentSpec(
    name="Recorder",
    roles=["recorder"],
    perms=[PERM_READ, PERM_READ_ALL, PERM_WRITE, PERM_WRITE_FINAL],
    system_prompt="你是文档整合者，把零散产出合成结构清晰、可执行的正式文档。",
    temperature=0.2,
)
JUDGE = AgentSpec(
    name="Judge",
    roles=["judge"],
    perms=[PERM_READ, PERM_READ_ALL],
    system_prompt="你是裁判，负责在多个候选答案中挑最可靠的一份。",
    temperature=0.0,
)

SPECS = [QUEEN, BUILDER_A, BUILDER_B, CRITIC, RECORDER]


def banner(title: str) -> None:
    print("\n" + "=" * 68)
    print(title)
    print("=" * 68)


def print_dag(pool: TaskPool) -> None:
    print(f"{'ID':<6}{'角色':<10}{'需要权限':<14}{'表决':<6}标题")
    print("-" * 68)
    for tid in pool.order:
        t = pool.get(tid)
        deps = f" ← {','.join(t.deps)}" if t.deps else ""
        print(f"{t.task_id:<6}{t.role:<10}{(t.required_perm or '-'):<14}"
              f"{'是' if t.needs_vote else '-':<6}{t.title}{deps}")


def security_demo(guard: PermissionGuard) -> None:
    banner("三、权限隔离实测（越权必须被拦下，正例必须放行）")
    cases = [
        ("Critic 想改写别人的产出",
         lambda: guard.write_note(CRITIC, "hack.md", "x")),
        ("Critic 想读 .env 里的密钥",
         lambda: guard.read_note(CRITIC, config.HOME / "swarms" / ".env")),
        ("Builder-A 想偷看 Critic 的产出（缺 read:all）",
         lambda: guard.read_note(BUILDER_A, config.SANDBOX / "Critic" / "review.md")),
        ("Builder-A 想发布到正式交付目录（缺 write:final）",
         lambda: guard.publish_note(BUILDER_A, "fake.md", "假文档")),
    ]
    for label, fn in cases:
        try:
            fn()
            print(f"  [FAIL] {label} —— 竟然成功了，隔离有漏洞！")
        except PermissionDenied as e:
            print(f"  [BLOCKED] {label}\n             └─ {e}")
        except Exception as e:
            print(f"  [BLOCKED] {label} —— {type(e).__name__}: {e}")

    # 正例：该放行的必须放行
    try:
        p = guard.publish_note(RECORDER, "权限自检_放行样例.md", "# 放行样例\n\nRecorder 有 write:final，正常发布。")
        print(f"  [ALLOW]   Recorder 发布正式文档 —— {p}")
    except Exception as e:
        print(f"  [FAIL]    正例被误拦：{e}")


def _lock_process(goal: str, resume: bool) -> None:
    """写进程锁，让控制台（或其他启动方式）知道谁在跑；退出时自动清掉。"""
    import atexit
    import json
    import os
    import time

    lock = config.RUN_DIR / "run.pid"
    try:
        lock.write_text(json.dumps({
            "pid": os.getpid(),
            "goal": goal,
            "resume": resume,
            "started_at": time.time(),
        }, ensure_ascii=False), encoding="utf-8")
        atexit.register(lambda: lock.unlink(missing_ok=True))
    except Exception:
        pass  # 锁文件只是辅助信息，写不了不影响主流程


def main() -> None:
    goal = DEFAULT_GOAL
    if "--goal" in sys.argv:
        goal = sys.argv[sys.argv.index("--goal") + 1]
    resume = "--resume" in sys.argv
    append = "--append" in sys.argv   # 接着当前会话的旧任务图，把新需求追加成新任务

    events = EventLog(config.EVENT_FILE)
    guard = PermissionGuard(config.SANDBOX, allow_all=config.ALLOW_ALL)
    pool = TaskPool(config.STATE_FILE)

    if config.SKILLS:
        from swarm import skills as skills_mod
        made = skills_mod.materialize(config.SKILLS, config.RUN_DIR / "skills")
        if made:
            config.SKILLS_DIR = str(config.RUN_DIR / "skills")
        print("本轮技能:", "、".join(made) if made else "（勾选的 skill 未找到）")

    loaded = (resume or append) and pool.load()
    if loaded and pool.goal and resume:
        goal = pool.goal  # 续跑时恢复上次目标，避免锁文件和事件记录成默认需求
    append_ok = bool(append and loaded and pool.tasks)   # 真的在已有任务图上追加

    _lock_process(goal, resume)

    # 本机大模型：直接拉起内置 llama.cpp（llama-server），不依赖 Ollama / LM Studio
    # 多模型混用时，只要本轮有任何 agent 指向 local/*，就起一次服务并统一改写成 openai/local
    _local_needed = [m for m in config.all_models() if str(m).startswith("local/")]
    if _local_needed:
        import atexit
        import os
        from swarm import local_llm
        st = local_llm.start_server(_local_needed[0])
        if not st.get("ok"):
            print("本地模型启动失败:", st.get("error"))
            return
        os.environ["OPENAI_API_BASE"] = st["base_url"]
        os.environ["OPENAI_BASE_URL"] = st["base_url"]
        os.environ["OPENAI_API_KEY"] = "sk-local"
        config.MODEL = "openai/local" if str(config.MODEL).startswith("local/") else config.MODEL
        for _k, _v in list(config.MODEL_MAP.items()):
            if isinstance(_v, str) and _v.startswith("local/"):
                config.MODEL_MAP[_k] = "openai/local"
        config.MODEL_FALLBACK = ["openai/local" if str(m).startswith("local/") else m
                                 for m in config.MODEL_FALLBACK]
        for _s in SPECS + [JUDGE]:
            if _s.model and str(_s.model).startswith("local/"):
                _s.model = "openai/local"
        atexit.register(local_llm.stop_server)
        print("本机大模型已就绪:", st["base_url"])

    # 把 SWARM_MODEL_MAP 里按角色/按名字的模型落到每个 AgentSpec 上
    for _s in SPECS + [JUDGE]:
        _m = config.MODEL_MAP.get(_s.name) or config.MODEL_MAP.get(_s.roles[0] if _s.roles else "")
        if _m and not _s.model:
            _s.model = _m

    print("蜂群系统骨架 | 模型:", config.MODEL)
    _mix = {s.name: config.model_for(s) for s in SPECS + [JUDGE]}
    if len(set(_mix.values())) > 1:
        print("混合模型:", " | ".join(f"{k}={v}" for k, v in _mix.items()))
    if config.MODEL_FALLBACK:
        print("备用模型:", "、".join(config.MODEL_FALLBACK))
    print("并发:", config.MAX_CONCURRENCY, "| 单任务超时:", config.TASK_TIMEOUT, "s",
          "| 最大重试:", config.MAX_RETRIES, "| 表决轮数:", config.VOTE_ROUNDS,
          "| 权限:", "全部放行" if config.ALLOW_ALL else "严格隔离")

    if config.ALLOW_ALL:
        _all_perms = [PERM_READ, PERM_READ_ALL, PERM_WRITE, PERM_WRITE_FINAL, PERM_NET]
        for _s in SPECS:
            _s.perms = list(dict.fromkeys(list(_s.perms) + _all_perms))

    try:
        from swarm import modes as _modes
        _mode = _modes.get(config.MODE)
        if _mode.get("vote_rounds"):
            config.VOTE_ROUNDS = int(_mode["vote_rounds"])
        print("模式:", _mode.get("label"), "-", _mode.get("desc"))
    except Exception:
        pass

    if str(getattr(config, "MODE", "")).lower() == "harness":
        # Harness 模式：架构师拆任务 → 每个任务一个独立 Harness 并行跑 → 集成任务拼成品
        from swarm.harness import run_harness_session
        run_harness_session(goal, events, resume=loaded)
        return

    if append_ok:
        # 长期任务：不清空任何旧东西，只在原任务图后面追加一轮新需求
        banner("一、接着做：在原任务图上追加新需求（长期任务）")
        print("新需求：", goal)
        print("已有任务：", len(pool.tasks), "个（已完成", sum(1 for t in pool.tasks.values() if t.status == "done"), "个）")
        events.write("plan_start", goal=goal, append=True, existing=len(pool.tasks))
        new_tasks = plan(goal, QUEEN)
        base = 0
        for tid in pool.tasks:
            if tid.startswith("t") and tid[1:].isdigit():
                base = max(base, int(tid[1:]))
        idmap = {t.task_id: f"t{base + i + 1}" for i, t in enumerate(new_tasks)}
        for t in new_tasks:
            t.task_id = idmap[t.task_id]
            t.deps = [idmap.get(d, d) for d in t.deps]
            t.deps = [d for d in t.deps if d in pool.tasks or d in idmap.values()]
        pool.add(new_tasks)
        events.write("plan_ready", tasks=len(pool.tasks), added=len(new_tasks),
                     roles=[t.role for t in new_tasks])
        print()
        print_dag(pool)
    elif loaded:
        banner("一、断点续跑：从上次进度接着来")
        events.write("resume", goal=goal, tasks=len(pool.tasks))
        print_dag(pool)
    else:
        for p in (config.STATE_FILE, config.EVENT_FILE):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        # 清理上一轮的沙箱与交付目录；被其他程序占用（WinError 32）时跳过，不中断本轮
        from swarm.fsutil import safe_rmtree
        for d in (config.SANDBOX, config.SANDBOX.parent / "published"):
            ok, why = safe_rmtree(d)
            if not ok:
                print(f"  [警告] 旧目录被其他程序占用，跳过清理：{d}（{why}）")
            d.mkdir(parents=True, exist_ok=True)
        events = EventLog(config.EVENT_FILE)
        banner("一、Queen 拆分任务图")
        print("目标：", goal)
        events.write("plan_start", goal=goal)
        tasks = plan(goal, QUEEN)
        pool.goal = goal
        pool.add(tasks)
        events.write("plan_ready", tasks=len(tasks),
                     roles=[t.role for t in tasks])
        print()
        print_dag(pool)

    banner("二、调度器开跑（并发 Worker + 投票 + 反偷懒 + 重试）")
    orch = Orchestrator(pool, SPECS, events, guard, judge_spec=JUDGE)
    orch.run()

    banner("运行统计")
    for k, v in pool.stats().items():
        print(f"  {k:<12}{v}")
    print("\n  事件分布：", events.summary())

    if config.ALLOW_ALL:
        banner("三、权限隔离实测：已开启「全部放行」，跳过越权拦截校验")
    else:
        security_demo(guard)

    banner("四、产出文件")
    sandbox_files = sorted(config.SANDBOX.rglob("*.md"))
    print("  各自沙箱：")
    for f in sandbox_files:
        print(f"    {f.relative_to(config.SANDBOX.parent)}  ({f.stat().st_size} B)")
    if not sandbox_files:
        print("    （没有产出，检查失败原因）")
    pub_dir = config.SANDBOX.parent / "published"
    pubs = sorted(pub_dir.glob("*.md")) if pub_dir.exists() else []
    print("  正式交付：")
    for f in pubs:
        print(f"    published\\{f.name}  ({f.stat().st_size} B)")
    if not pubs:
        print("    （无）")

    final = next(
        (t.answer for t in pool.tasks.values() if t.role == "recorder" and t.answer),
        None,
    )
    if final:
        banner("五、最终交付文档（节选）")
        print(final[:1200])

    print("\n状态文件：", config.STATE_FILE)
    print("事件日志：", config.EVENT_FILE)


if __name__ == "__main__":
    main()
