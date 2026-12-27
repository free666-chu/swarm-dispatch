"""会话存档：把 swarm_run 内容归档到 sessions/<id>/，供历史会话查看 / 续跑 / 删除。"""
from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from . import config

SESSIONS_DIR = config.WORKSPACE / "sessions"

# 归档/恢复时搬运的条目（toolbox/skills 是临时产物，不搬）
_MOVE_NAMES = ("state.json", "events.jsonl", "sandbox", "published",
               "last_goal.txt", "ui_last_run.log", "workspace")


def _has_content(run_dir: Path) -> bool:
    if (run_dir / "state.json").exists() or (run_dir / "events.jsonl").exists():
        return True
    for sub in ("published", "sandbox"):
        p = run_dir / sub
        try:
            if p.exists() and any(p.iterdir()):
                return True
        except OSError:
            pass
    return False


def _stats_from_state(state_file: Path) -> Dict[str, object]:
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        tasks = data.get("tasks") or []
        return {"tasks": len(tasks),
                "done": sum(1 for t in tasks if t.get("status") == "done"),
                "failed": sum(1 for t in tasks if t.get("status") == "failed"),
                "goal": data.get("goal") or ""}
    except Exception:
        return {"tasks": 0, "done": 0, "failed": 0, "goal": ""}


def _goal_of(run_dir: Path) -> str:
    try:
        t = (run_dir / "last_goal.txt").read_text(encoding="utf-8").strip()
        if t:
            return t
    except Exception:
        pass
    return str(_stats_from_state(run_dir / "state.json").get("goal") or "")


def current_meta() -> Optional[Dict[str, object]]:
    """当前 swarm_run 的会话信息；没有内容返回 None。"""
    run_dir = config.RUN_DIR
    if not _has_content(run_dir):
        return None
    st = _stats_from_state(run_dir / "state.json")
    try:
        mtime = max(
            (run_dir / "state.json").stat().st_mtime if (run_dir / "state.json").exists() else 0,
            (run_dir / "events.jsonl").stat().st_mtime if (run_dir / "events.jsonl").exists() else 0,
        )
    except Exception:
        mtime = 0
    return {"id": "current", "current": True, "goal": _goal_of(run_dir),
            "tasks": st["tasks"], "done": st["done"], "failed": st["failed"],
            "created_at": mtime or time.time(), "mtime": mtime}


def list_sessions() -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    try:
        cur = current_meta()
        if cur:
            out.append(cur)
    except Exception:
        pass
    if SESSIONS_DIR.exists():
        for d in sorted(SESSIONS_DIR.iterdir(), reverse=True):
            mf = d / "meta.json"
            if not d.is_dir() or not mf.exists():
                continue
            try:
                m = json.loads(mf.read_text(encoding="utf-8"))
                m["id"] = d.name
                m["current"] = False
                out.append(m)
            except Exception:
                continue
    out.sort(key=lambda x: x.get("mtime") or x.get("created_at") or 0, reverse=True)
    return out


def archive_current() -> Optional[str]:
    """把当前 swarm_run 里有意义的内容存成一个历史会话，返回新会话 id。"""
    run_dir = config.RUN_DIR
    if not _has_content(run_dir):
        return None
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    sid = time.strftime("sess-%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    dest = SESSIONS_DIR / sid
    dest.mkdir(parents=True, exist_ok=False)
    st = _stats_from_state(run_dir / "state.json")
    for name in _MOVE_NAMES:
        src = run_dir / name
        if not src.exists():
            continue
        try:
            shutil.move(str(src), str(dest / name))
        except Exception:
            pass
    meta = {"id": sid, "goal": _goal_of(dest) or str(st.get("goal") or ""),
            "tasks": st.get("tasks", 0), "done": st.get("done", 0), "failed": st.get("failed", 0),
            "created_at": time.time(), "mtime": time.time()}
    try:
        (dest / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return sid


def switch_session(sid: str) -> Dict[str, object]:
    """切换到某个历史会话：先归档当前会话，再把该会话内容搬回 swarm_run。"""
    if not sid or sid == "current":
        return {"ok": True, "id": "current"}
    target = SESSIONS_DIR / sid
    if not target.is_dir():
        return {"ok": False, "error": "会话不存在"}
    archived = archive_current()
    try:
        for item in list(target.iterdir()):
            if item.name == "meta.json":
                continue
            shutil.move(str(item), str(config.RUN_DIR / item.name))
        shutil.rmtree(target, ignore_errors=True)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "id": "current", "archived": archived}


def delete_session(sid: str) -> Dict[str, object]:
    """删除一个会话；id='current' 表示清空当前会话。"""
    if sid == "current":
        try:
            for p in (config.RUN_DIR / "state.json", config.RUN_DIR / "events.jsonl",
                      config.RUN_DIR / "last_goal.txt", config.RUN_DIR / "ui_last_run.log"):
                p.unlink(missing_ok=True)
            for sub in ("sandbox", "published", "workspace"):
                d = config.RUN_DIR / sub
                if d.exists():
                    shutil.rmtree(d, ignore_errors=True)
            return {"ok": True}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    target = SESSIONS_DIR / sid
    try:
        target_res = target.resolve()
        if SESSIONS_DIR.resolve() not in target_res.parents or not target.exists():
            return {"ok": False, "error": "会话不存在"}
        shutil.rmtree(target, ignore_errors=True)
        return {"ok": True}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
