"""Harness 执行模式：基于 agent_sdk（仿 Claude Agent SDK）的原生 Agent 循环 + 任务拆分 + 并行。

每个任务 = 一个独立 Harness（独立 AgentEngine：自己的循环、工具、会话记录、系统提示词），
模型通过原生工具调用（Read / Write / Edit / Bash / Glob / Grep / WebSearch / WebFetch）把活干完，
产出是工作区里真实存在的文件与可验证的运行结果，最终回答只是简洁汇报。

流程：架构师拆任务 → 每个任务派一个独立 Harness 并行跑 → 集成任务把模块拼起来。
"""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Dict, List, Tuple

from . import config, planner, tools
from .models import AgentSpec, Task

MAX_REPEAT_BLOCK = 3     # 同一工具、同一参数调用到第 3 次就直接拦下，提示换做法

# 系统提示词：agent_sdk 的 AgentEngine 用原生工具调用（Read/Write/Edit/Bash/Glob/Grep/WebSearch/WebFetch/TodoWrite）
HARNESS_SYSTEM = """你是运行在用户电脑上的 Harness 编码智能体（Harness Agent）。你的任务是把活真正干完：
产物是磁盘上的文件，最终回答只是一句简短汇报，不是一篇方案文档。

工作目录：{workdir}
（工具就在这个目录里执行；一律使用相对路径（如 main.py），不要写绝对路径；产出文件必须写在这里。）

做事原则：
1. 先看现状：用 Glob / Read 看工作目录里已有什么；改文件前先读它。同一个文件不要反复整篇读。
2. 写代码就真的写：用 Write 写入文件 → 用 Bash 跑（例如 python xxx.py）→ 看报错 → 用 Edit 改 → 再跑，直到通过。
3. 需要外部资料才上网：WebSearch / WebFetch。同一个查询不要搜第二次，结果不会变；查不到就按自己的知识直接写。
4. 成果必须写进工作目录的文件里，不能只放在回答里。
5. 做完后用一句简短中文汇报：写了哪些文件、跑了什么命令、结果如何。不要长篇大论。

环境注意：
- Bash 工具在 Windows 上执行的是 PowerShell 命令：多条命令用 ; 分隔，不要写 bash 的 &&、$() 之类语法。
- 写文件内容一律用 Write 工具，不要用 PowerShell 的 echo / here-string 拼中文内容（容易乱码和转义出错）。
{integrate_block}"""

INTEGRATE_BLOCK = """
集成任务说明（你负责把别人写的模块拼起来）：
- 先用 Glob 看上游有哪些文件，再用 Read 看每个模块导出的函数/类签名（不要通读整份源码）；
- 按接口直接写出你自己的入口文件和冒烟测试，用 Bash 跑通即可。
"""


def _workdir_str() -> str:
    return str((config.RUN_DIR / "workspace").resolve())


def _existing_files(limit: int = 25) -> List[str]:
    ws = config.RUN_DIR / "workspace"
    if not ws.exists():
        return []
    files = sorted([p for p in ws.rglob("*") if p.is_file()],
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return [str(p.relative_to(ws)) for p in files[:limit]]


def _new_files_since(ws, t0: float) -> List[str]:
    """本次任务期间新建/改过的文件（判断“到底有没有产出”用）。"""
    out: List[str] = []
    if not ws.exists():
        return out
    for p in ws.rglob("*"):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        try:
            if p.stat().st_mtime >= t0 - 1.0:
                out.append(str(p.relative_to(ws)).replace("\\", "/"))
        except OSError:
            pass
    return out


def _build_agent_prompt(task: Task, outputs: List[str], notes: List[str]) -> str:
    parts = [f"【任务】{task.title}\n{task.instruction}"]
    if outputs:
        parts.append("【必须交出的文件】" + "、".join(outputs) +
                     "\n缺任何一个都算没做完；做完时这些文件必须真实存在于工作目录。")
    files = _existing_files()
    parts.append("【工作目录现有文件】" + ("、".join(files) if files else "（空）"))
    if notes:
        parts.append("【系统提醒】\n" + "\n".join(notes[-4:]))
    parts.append("现在开始：想清楚第一步就直接调用工具干活，不要只描述计划。")
    return "\n\n".join(parts)


def run_harness_task(task: Task, spec: AgentSpec, events=None,
                     max_steps: int | None = None,
                     outputs: List[str] | None = None,
                     integrate: bool = False) -> dict:
    """跑一个任务的 Harness 循环：agent_sdk 的 AgentEngine（原生工具调用 + 钩子 + 会话落盘）。
    返回 {'ok','final','steps','reason','note'}。
    """
    import asyncio
    from . import agent_sdk_bridge as bridge

    bridge.ensure_path()
    from agent_sdk import ClaudeAgentOptions, HookMatcher
    from agent_sdk.engine import AgentEngine
    from agent_sdk.types import AssistantMessage, ResultMessage, TextBlock

    if max_steps is None:
        max_steps = int(getattr(config, "HARNESS_MAX_STEPS", 30) or 30)
    if integrate:
        max_steps = max(max_steps, 36)
    outputs = outputs or []
    ws = config.RUN_DIR / "workspace"
    ws.mkdir(parents=True, exist_ok=True)

    notes: List[str] = []
    if getattr(task, "error", None):
        notes.append("上一轮失败原因：" + str(task.error)[:200] + "。这轮别再重复同样的问题。")

    model = config.model_for(spec)
    fallbacks = [m for m in getattr(config, "MODEL_FALLBACK", []) or [] if m]
    t0 = time.time()
    state = {"calls": 0, "hits": {}, "wrote": False}

    def _emit(kind: str, **kw) -> None:
        if events is None:
            return
        try:
            events.write(kind, task=task.task_id, owner=spec.name, **kw)
        except Exception:  # noqa: BLE001
            pass

    # ---- 钩子：重复调用拦截 / 工具事件 / 未产出不许收工 ----
    def _pre(data, tool_use_id=None, ctx=None):
        name = str(data.get("tool_name") or "")
        inp = data.get("tool_input") or {}
        try:
            sig = name + "|" + json.dumps(inp, sort_keys=True, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            sig = name
        n = state["hits"].get(sig, 0) + 1
        state["hits"][sig] = n
        if n >= MAX_REPEAT_BLOCK:
            return {"decision": "block",
                    "reason": (f"相同参数的 {name} 已经调用过 {n} 次，返回内容不会变。"
                               "不要再重复这一步：换参数、换工具，或者直接把结果写进文件。")}
        return {}

    def _post(data, tool_use_id=None, ctx=None):
        state["calls"] += 1
        name = str(data.get("tool_name") or "")
        inp = data.get("tool_input") or {}
        resp = str(data.get("tool_response") or "")
        if name in ("Write", "Edit") and not resp.startswith("Error") and "Permission denied" not in resp[:120]:
            state["wrote"] = True
        try:
            args_txt = json.dumps(inp, ensure_ascii=False)[:70]
        except Exception:  # noqa: BLE001
            args_txt = str(inp)[:70]
        _emit("tool_call", step=state["calls"], detail=f"{name}({args_txt}) → {resp[:80]}")
        return {}

    def _stop(data, tool_use_id=None, ctx=None):
        missing = [o for o in outputs if not (ws / o).exists()]
        if missing:
            return {"decision": "block",
                    "reason": "还缺这些文件没写出：" + "、".join(missing) +
                              "。请用 Write 写入（并跑通）之后再结束。"}
        if not outputs and not (state["wrote"] or _new_files_since(ws, t0)):
            return {"decision": "block",
                    "reason": "你还没有在工作目录里产出任何文件。请用 Write 把成果写进文件后再结束。"}
        return {}

    env = bridge.runtime_env(model)
    opts = ClaudeAgentOptions(
        model=bridge.sdk_model(model),
        fallback_model=bridge.sdk_model(fallbacks[0]) if fallbacks else None,
        cwd=str(ws),
        system_prompt=HARNESS_SYSTEM.format(workdir=_workdir_str(),
                                            integrate_block=INTEGRATE_BLOCK if integrate else ""),
        tools=["Read", "Write", "Edit", "Bash", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite"],
        allowed_tools=["Bash"],
        permission_mode="acceptEdits",
        max_turns=max_steps,
        temperature=float(getattr(spec, "temperature", 0.2) or 0.2),
        max_tokens=8192,
        session_dir=str(config.RUN_DIR / "agent_sessions" / task.task_id),
        env=env,
        restrict_to_cwd=True,
        hooks={
            "PreToolUse": [HookMatcher(hooks=[_pre])],
            "PostToolUse": [HookMatcher(hooks=[_post])],
            "Stop": [HookMatcher(hooks=[_stop])],
        },
    )

    prompt = _build_agent_prompt(task, outputs, notes)

    async def _run_engine():
        engine = AgentEngine(opts)
        result = None
        last_text = ""
        try:
            async for msg in engine.run_turn(prompt):
                if isinstance(msg, AssistantMessage):
                    texts = [b.text for b in msg.content
                             if isinstance(b, TextBlock) and b.text and b.text.strip()]
                    if texts:
                        last_text = "\n".join(texts)
                elif isinstance(msg, ResultMessage):
                    result = msg
        finally:
            try:
                await engine.end_session()
            except Exception:  # noqa: BLE001
                pass
        return result, last_text

    try:
        result, last_text = asyncio.run(_run_engine())
    except Exception as e:  # noqa: BLE001
        _emit("worker_error", detail=f"{type(e).__name__}: {e}"[:200])
        return {"ok": False, "final": "", "steps": state["calls"],
                "reason": f"Harness 执行异常: {type(e).__name__}: {e}"[:160], "note": ""}

    missing = [o for o in outputs if not (ws / o).exists()]
    created = _new_files_since(ws, t0)
    produced = (not missing) and (state["wrote"] or bool(created))
    subtype = str(getattr(result, "subtype", "") or "")
    is_error = True if result is None else bool(result.is_error)
    final = str((getattr(result, "result", None) or last_text or "")).strip()
    steps = state["calls"] or int(getattr(result, "num_turns", 0) or 0)

    if result is None:
        ok, reason = False, "Agent 没有返回结果"
    elif is_error and subtype != "error_max_turns":
        ok, reason = False, (final or subtype or "执行出错")[:200]
    elif not produced:
        ok = False
        reason = ("缺文件：" + "、".join(missing)) if missing else "一步文件都没写"
        if subtype == "error_max_turns":
            reason = f"步数用尽（达到 {max_steps} 轮）；" + reason
    else:
        ok, reason = True, ""
        if subtype == "error_max_turns":
            final = final or "达到步数上限，已产出文件"
    note = ("完成，产出 " + "、".join(outputs)) if ok and outputs else ("完成" if ok else (reason or "未完成"))
    return {"ok": ok, "final": final, "steps": steps,
            "reason": "" if ok else reason, "note": note}


def _run_one(pool, task: Task, events, outputs: List[str]) -> None:
    attempt = pool.claim(task.task_id, "Harness")
    if attempt is None:
        return
    events.write("dispatch", task=task.task_id, owner="Harness", attempt=attempt,
                 detail=f"{task.title} · 自主循环（工具调用 / 代码执行 / 文件读写）")
    spec = AgentSpec(
        name="Harness",
        roles=["builder"],
        perms=[],
        system_prompt="你是 Harness 编码智能体：用工具真正完成任务，产出是文件。",
        temperature=0.2,
    )
    try:
        res = run_harness_task(task, spec, events=events, outputs=outputs,
                               integrate=bool(task.deps))
    except Exception as e:  # noqa: BLE001
        events.write("worker_error", task=task.task_id, owner="Harness",
                     detail=f"{type(e).__name__}: {e}"[:200])
        pool.retry(task.task_id, attempt, f"{type(e).__name__}: {e}")
        return
    if res.get("ok"):
        pool.complete(task.task_id, attempt, res.get("final") or "")
        events.write("done", task=task.task_id, owner="Harness", attempt=attempt,
                     chars=len(res.get("final") or ""), detail=res.get("note", ""))
    else:
        events.write("task_fail", task=task.task_id, owner="Harness", attempt=attempt,
                     detail=res.get("reason") or "未完成")
        pool.retry(task.task_id, attempt, res.get("reason") or "未完成")


def _run_pool(pool, events, plan_map: Dict[str, List[str]]) -> None:
    workers = max(1, int(getattr(config, "MAX_CONCURRENCY", 3) or 3))
    inflight: Dict[str, object] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        while True:
            for t in pool.ready_tasks():
                if t.task_id in inflight:
                    continue
                inflight[t.task_id] = ex.submit(_run_one, pool, t, events,
                                                plan_map.get(t.task_id, []))
            for tid in pool.block_dependents():
                events.write("blocked", task=tid, detail="上游失败，连带阻塞")
            if not inflight:
                if pool.is_finished():
                    break
                pend = [t.task_id for t in pool.tasks.values() if t.status == "pending"]
                if pend:
                    events.write("stall", detail="这些任务等不到依赖：" + "、".join(pend))
                break
            done, _ = wait(list(inflight.values()), timeout=1, return_when=FIRST_COMPLETED)
            for f in done:
                tid = next((k for k, v in inflight.items() if v is f), None)
                if tid:
                    inflight.pop(tid, None)
                try:
                    f.result()
                except Exception as e:  # noqa: BLE001
                    events.write("worker_error", task=tid or "?", detail=str(e)[:200])
            if pool.is_finished() and not inflight:
                break


def _collect_deliver(events) -> List[str]:
    """把工作区里的成品复制到 deliver/，只留最终文件。"""
    ws = config.RUN_DIR / "workspace"
    out_dir = config.RUN_DIR / "deliver"
    copied: List[str] = []
    if not ws.exists():
        return copied
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in sorted(ws.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() in (".pyc", ".log", ".tmp") or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(ws)
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(p.read_bytes())
        copied.append(str(rel).replace("\\", "/"))
    if copied:
        events.write("deliver", detail="交付 %d 个文件：%s" % (len(copied), "、".join(copied)))
    return copied


def _write_doc(goal: str, deliver: List[str], events) -> str:
    """基于真实接口生成一份使用说明，接口名以代码为准，不靠模型记忆。"""
    from .workers import _run_once

    out_dir = config.RUN_DIR / "deliver"
    sig_parts = []
    for name in deliver:
        if name.endswith(".py"):
            try:
                sig_parts.append(tools.list_defs(str(out_dir / name)))
            except Exception:  # noqa: BLE001
                pass
    sig = "\n".join(sig_parts)[:4500]
    head = ""
    for cand in ("main.py", "cli.py", "app.py"):
        p = out_dir / cand
        if p.exists():
            head = p.read_text(encoding="utf-8", errors="replace")[:1500]
            break
    prompt = (
        "给下面这套刚写完的程序写一份使用说明（Markdown，中文，400~700 字）。\n\n"
        f"需求：{goal}\n\n"
        f"成品文件：{'、'.join(deliver)}\n\n"
        f"真实接口（字段名、函数名必须与这里一致，不得改写）：\n{sig}\n\n"
        f"入口文件开头（命令行参数以它为准）：\n{head}\n\n"
        "只输出 Markdown 正文，四节：\n"
        "# 这是什么\n# 文件清单（每个文件一句话职责）\n"
        "# 怎么运行（Windows 下真实命令）\n# 需要手动做的事（账号、真机打包等；没有就写“无”）\n"
        "不要出现“AI”“模型”“智能体”这类字眼，不要编造不存在的参数。"
    )
    spec = AgentSpec(name="Doc", roles=["builder"], perms=[],
                     system_prompt="你是技术文档写手，只写准确、可照做的说明。",
                     temperature=0.2)
    try:
        text = (_run_once(spec, prompt) or "").strip()
    except Exception as e:  # noqa: BLE001
        events.write("doc_error", detail=f"{type(e).__name__}: {e}"[:160])
        text = ""
    if len(text) < 80:
        lines = [f"# {goal}", "", "## 文件清单", ""]
        for name in deliver:
            lines.append(f"- `{name}`")
        lines += ["", "## 怎么运行", "", "```", "python main.py --help", "```", ""]
        if sig:
            lines += ["## 接口", "", "```", sig[:2000], "```", ""]
        text = "\n".join(lines)
    try:
        (out_dir / "说明.md").write_text(text, encoding="utf-8")
        events.write("doc", chars=len(text))
    except OSError:
        pass
    return text


def run_harness_session(goal: str, events, resume: bool = False) -> dict:
    """拆分任务 → 并行跑 → 汇总。写入 state.json / events.jsonl。"""
    from .pool import TaskPool

    pool = TaskPool(config.STATE_FILE)
    plan_map: Dict[str, List[str]] = {}
    plan_file = config.RUN_DIR / "plan.json"

    usable = False
    if resume and pool.load() and pool.tasks:
        prev_goal = ""
        try:
            prev_goal = str(json.loads(plan_file.read_text(encoding="utf-8")).get("goal") or "")
        except Exception:  # noqa: BLE001
            prev_goal = ""
        new_goal = (goal or "").strip()
        if not plan_file.exists():
            events.write("plan_discard",
                         detail="旧会话没有模块划分，丢弃后重新拆分")
        elif new_goal and prev_goal.strip() and new_goal != prev_goal.strip():
            events.write("plan_new",
                         detail="需求已变更，按新需求重新拆分（旧计划作废）：" + new_goal[:80])
            old_ws = config.RUN_DIR / "workspace"
            if old_ws.exists():
                try:
                    old_ws.rename(config.RUN_DIR / ("workspace_old_" + time.strftime("%H%M%S")))
                except OSError:
                    pass
        else:
            usable = True

    if usable:
        goal = pool.goal or goal
        stale = [t for t in pool.tasks.values() if t.status in ("running", "failed")]
        for t in stale:
            t.status = "pending"
            t.owner = None
            t.started_at = None
            t.attempts = 0
        if stale:
            pool.save()
            events.write("recover", detail="%d 个中断/失败的任务重新入队" % len(stale))
        if pool.is_finished():
            done = [t for t in pool.tasks.values() if t.status == "done"]
            return {"ok": True, "final": done[0].answer if done else "", "resumed": True}
        for t in pool.tasks.values():
            m = re.search(r"只能写这些文件：(.+)", t.instruction or "")
            plan_map[t.task_id] = [x.strip() for x in m.group(1).split("、")] if m else []
    else:
        if pool.state_file.exists():
            try:
                pool.state_file.unlink()
            except OSError:
                pass
        pool = TaskPool(config.STATE_FILE)
        tasks_doc = planner.plan(goal, events=events)
        tasks: List[Task] = []
        for i, d in enumerate(tasks_doc, 1):
            tid = str(d.get("id") or f"t{i}")
            outs = [str(o) for o in (d.get("outputs") or [])]
            ins = str(d.get("instruction") or goal)
            if outs:
                ins += "\n\n只能写这些文件：" + "、".join(outs)
                plan_map[tid] = outs
            else:
                plan_map[tid] = []
            if d.get("deps"):
                ins += ("\n\n（你是集成任务，按这个顺序做，别绕路："
                        "① list_defs 逐个看上游模块的接口签名 → ② 直接 write_file 写出自己的文件 → "
                        "③ run_python_file 跑烟测 → ④ 报错就 edit_file 改再跑。"
                        "禁止通读上游源码，也禁止回读自己刚写的文件。）")
            tasks.append(Task(task_id=tid, title=str(d.get("title") or tid)[:40],
                              role="builder", instruction=ins,
                              deps=[str(x) for x in (d.get("deps") or [])]))
        pool.goal = goal
        pool.add(tasks)
        try:
            plan_file.write_text(json.dumps({"goal": goal, "plan": tasks_doc},
                                            ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        if len(tasks) > 1:
            events.write("plan", detail="拆成 %d 个模块任务：%s" % (
                len(tasks), " | ".join(t.title for t in tasks)))

    events.write("run_start", tasks=len(pool.tasks),
                 concurrency=min(int(getattr(config, "MAX_CONCURRENCY", 3) or 3), len(pool.tasks)))
    _run_pool(pool, events, plan_map)
    stats = pool.stats()
    events.write("run_end", **stats)

    done = [t for t in pool.tasks.values() if t.status == "done"]
    failed = [t for t in pool.tasks.values() if t.status != "done"]
    if done and not failed:
        deliver = _collect_deliver(events)
        if deliver:
            _write_doc(goal, deliver, events)
    ws = config.RUN_DIR / "workspace"
    try:
        files = sorted([p for p in ws.rglob("*") if p.is_file()],
                       key=lambda p: p.stat().st_mtime)[-40:]
        for f in files:
            events.write("artifact", task="all", path=str(f))
    except Exception:
        pass

    final = ""
    if done:
        parts = []
        for t in sorted(done, key=lambda x: x.created_at):
            ans = (t.answer or "").strip()
            if ans:
                parts.append(f"### {t.title}\n{ans}")
        final = "\n\n".join(parts)
    if failed:
        final += "\n\n未完成：" + "、".join(f"{t.title}({t.error or t.status})" for t in failed)
    return {"ok": not failed, "final": final, "steps": 0,
            "done": len(done), "failed": len(failed)}
