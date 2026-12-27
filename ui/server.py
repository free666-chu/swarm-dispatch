# -*- coding: utf-8 -*-
"""蜂群控制台后端：Python 标准库实现，不依赖 Flask/FastAPI。

只用 127.0.0.1，不对外暴露。
接口：
    GET  /                控制台页面
    GET  /api/status      运行状态
    GET  /api/state       任务池状态 + 统计
    GET  /api/events      事件流（增量）
    GET  /api/log         子进程控制台输出（增量）
    GET  /api/files       产出文件清单
    GET  /api/file        单个产出文件内容
    GET  /api/models      该 key 下全部可用模型
    POST /api/run         开始运行 {"goal": "...", "concurrency": 3, "vote_rounds": 3}
    POST /api/resume      断点续跑
    POST /api/stop        中断
    POST /api/open        在资源管理器里打开产出目录
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # 程序根目录
UI_DIR = Path(__file__).resolve().parent              # 程序根目录\ui
ENTRY = ROOT / "run_swarm.py"
PY = ROOT / "swarms" / ".venv" / "Scripts" / "python.exe"


def _env_files() -> list:
    """配置/密钥文件候选，顺序与 swarm/config.py 保持一致：
    SWARM_ENV_FILE > 程序目录同级的 swarm_data 下的 .env > swarms/.env > 根 .env。
    默认装机时密钥在程序目录之外，上传 GitHub 不会带走。"""
    out = []
    custom = os.getenv("SWARM_ENV_FILE")
    if custom:
        out.append(Path(custom).expanduser())
    out.append(ROOT.parent / "swarm_data" / ".env")
    out.append(ROOT / "swarms" / ".env")
    out.append(ROOT / ".env")
    return out


def _env_get(name: str) -> str:
    """按候选顺序读一个变量（不依赖 python-dotenv）。"""
    for p in _env_files():
        try:
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                if s.startswith(name) and s[len(name):].lstrip().startswith("="):
                    return s.split("=", 1)[1].split("#")[0].strip().strip('"').strip("'")
        except Exception:
            continue
    return ""


def _data_root() -> Path:
    """会话数据根：SWARM_DATA_DIR > .env 的 WORKSPACE_DIR > 旧默认值。

    优先级刻意保证「数据不在程序目录里」——除非用户显式指回来。
    """
    raw = os.getenv("SWARM_DATA_DIR") or _env_get("WORKSPACE_DIR") or ""
    if raw:
        try:
            return Path(raw).expanduser().resolve()
        except Exception:
            pass
    return ROOT / "agent_workspace"


WORKSPACE_DIR = _data_root()
SESSIONS_ROOT = WORKSPACE_DIR / "sessions"
LEGACY_RUN_DIR = WORKSPACE_DIR / "swarm_run"

PORT = int(os.getenv("SWARM_UI_PORT", "8848"))

_lock = threading.Lock()
_procs: dict = {}          # sid -> Popen（由控制台启动的）
_log_handles: dict = {}    # sid -> 日志文件句柄
_metas: dict = {}          # sid -> {goal, resume, started_at, exit_code, ended_at}
_view_sid = None           # 当前查看的会话 id
_VIEW_FILE = WORKSPACE_DIR / ".ui_view"


# ---------------- 会话目录 ----------------
def _valid_sid(sid) -> bool:
    return bool(sid) and isinstance(sid, str) and all(c.isalnum() or c in "-_" for c in sid)


def _sdir(sid: str) -> Path:
    """会话数据目录。'current' 指历史遗留的 swarm_run 目录。"""
    if sid == "current":
        return LEGACY_RUN_DIR
    return SESSIONS_ROOT / sid


def _new_sid() -> str:
    return time.strftime("s%Y%m%d-%H%M%S") + "-" + os.urandom(2).hex()


def _has_content(d: Path) -> bool:
    if not d.exists():
        return False
    if (d / "state.json").exists() or (d / "events.jsonl").exists():
        return True
    for sub in ("published", "sandbox"):
        p = d / sub
        try:
            if p.exists() and any(p.iterdir()):
                return True
        except OSError:
            pass
    return False


def _goal_of_dir(d: Path):
    try:
        p = d / "last_goal.txt"
        if p.exists():
            t = p.read_text(encoding="utf-8", errors="replace").strip()
            if t:
                return t
    except Exception:
        pass
    try:
        data = json.loads((d / "state.json").read_text(encoding="utf-8"))
        return data.get("goal") or None
    except Exception:
        return None


def _stats_of_state(sf: Path) -> dict:
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        tasks = data.get("tasks") or []
        return {"tasks": len(tasks),
                "done": sum(1 for t in tasks if t.get("status") == "done"),
                "failed": sum(1 for t in tasks if t.get("status") == "failed")}
    except Exception:
        return {"tasks": 0, "done": 0, "failed": 0}


def _all_sids() -> list:
    out = []
    if _has_content(LEGACY_RUN_DIR) or (LEGACY_RUN_DIR / "run.pid").exists():
        out.append("current")
    if SESSIONS_ROOT.exists():
        for d in sorted(SESSIONS_ROOT.iterdir()):
            if d.is_dir() and _valid_sid(d.name) and _has_content(d):
                out.append(d.name)
    return out


def _sess_mtime(d: Path) -> float:
    m = 0.0
    for f in (d / "state.json", d / "events.jsonl", d / "last_goal.txt"):
        try:
            if f.exists():
                m = max(m, f.stat().st_mtime)
        except OSError:
            pass
    return m or (d.stat().st_mtime if d.exists() else 0.0)


def _load_view() -> None:
    global _view_sid
    try:
        t = _VIEW_FILE.read_text(encoding="utf-8").strip()
        if t and _sdir(t).is_dir():
            _view_sid = t
    except Exception:
        pass
    if _view_sid is None or not _sdir(_view_sid).is_dir():
        sids = _all_sids()
        _view_sid = max(sids, key=lambda s: _sess_mtime(_sdir(s))) if sids else None


def _set_view(sid: str) -> None:
    global _view_sid
    _view_sid = sid
    try:
        WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
        _VIEW_FILE.write_text(sid, encoding="utf-8")
    except Exception:
        pass


def _view_dir() -> Path:
    if _view_sid:
        return _sdir(_view_sid)
    return LEGACY_RUN_DIR


# ---------------- 进程管理 ----------------
def _pid_alive(pid) -> bool:
    """判断进程是否活着。Windows 上不能用 os.kill(pid,0)（会真去终止进程）。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        code = wintypes.DWORD()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_lock(sid: str):
    """读该会话的 run.pid 锁；进程已死就顺手清掉。"""
    lp = _sdir(sid) / "run.pid"
    if not lp.exists():
        return None
    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
    except Exception:
        try:
            lp.unlink()
        except Exception:
            pass
        return None
    if not _pid_alive(data.get("pid")):
        try:
            lp.unlink()
        except Exception:
            pass
        return None
    return data


def _running_info(sid: str):
    if not sid:
        return None
    proc = _procs.get(sid)
    meta = _metas.get(sid) or {}
    if proc is not None:
        rc = proc.poll()
        if rc is None:
            return {"pid": proc.pid, "goal": meta.get("goal"),
                    "started_at": meta.get("started_at"), "source": "console"}
        if meta.get("exit_code") is None:
            meta["exit_code"] = rc
            meta["ended_at"] = time.time()
            _metas[sid] = meta
    lock = _read_lock(sid)
    if lock:
        return {"pid": lock.get("pid"), "goal": lock.get("goal"),
                "started_at": lock.get("started_at"), "source": "external"}
    return None


def running_sids() -> list:
    sids = set(_all_sids()) | set(_procs.keys())
    return [s for s in sids if _running_info(s)]


def start_run(goal: str | None = None, resume: bool = False,
              concurrency: int | None = None, vote_rounds: int | None = None,
              model: str | None = None, plugins: list | None = None,
              skills: list | None = None, allow_all: bool | None = None,
              mode: str | None = None, model_map: dict | None = None,
              model_fallback: list | None = None,
              continue_session: bool | None = None) -> dict:
    with _lock:
        if not PY.exists():
            return {"ok": False, "error": f"找不到解释器 {PY}"}
        if not ENTRY.exists():
            return {"ok": False, "error": f"找不到入口 {ENTRY}"}
        append = False
        if resume:
            sid = _view_sid
            if not sid:
                return {"ok": False, "error": "没有可续跑的会话"}
            d = _sdir(sid)
            if not (d / "state.json").exists():
                return {"ok": False, "error": "当前会话没有可续跑的进度"}
            if _running_info(sid):
                return {"ok": False, "error": "该会话正在运行，先中断再续跑"}
        else:
            sid = None
            append = False
            # 接着当前会话继续（长期任务）：不新建会话，在原任务图上追加新需求
            if continue_session and _view_sid:
                vd = _sdir(_view_sid)
                if (vd.is_dir() and (vd / "state.json").exists()
                        and not _running_info(_view_sid)):
                    sid = _view_sid
                    append = True
            if _view_sid:
                vd = _sdir(_view_sid)
                if vd.is_dir() and not _has_content(vd) and not _running_info(_view_sid):
                    sid = _view_sid  # 当前是空会话，直接用
            if not sid:
                sid = _new_sid()
            d = _sdir(sid)
            d.mkdir(parents=True, exist_ok=True)

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["SWARM_RUN_DIR"] = str(d)
        if concurrency:
            try:
                concurrency = max(1, min(int(concurrency), 64))
            except (TypeError, ValueError):
                concurrency = None
            if concurrency:
                env["SWARM_CONCURRENCY"] = str(concurrency)
        if vote_rounds:
            env["SWARM_VOTE_ROUNDS"] = str(vote_rounds)
        if model:
            env["SWARM_MODEL"] = model
        # 多模型混用：{"planner": "...", "builder": "..."} 或 {"Queen": "..."}
        if model_map is not None:
            clean_map = {str(k): str(v) for k, v in (model_map or {}).items()
                         if isinstance(k, str) and isinstance(v, str) and v.strip()}
            env["SWARM_MODEL_MAP"] = json.dumps(clean_map, ensure_ascii=False)
        if model_fallback is not None:
            fb = [m for m in (model_fallback or []) if isinstance(m, str) and m.strip()]
            env["SWARM_MODEL_FALLBACK"] = ",".join(fb)
        if plugins is not None:
            env["SWARM_PLUGINS"] = json.dumps([p for p in plugins if isinstance(p, str)], ensure_ascii=False)
        if skills is not None:
            env["SWARM_SKILLS"] = json.dumps([s for s in skills if isinstance(s, str)], ensure_ascii=False)
        if allow_all is not None:
            env["SWARM_ALLOW_ALL"] = "1" if allow_all else "0"
        if mode:
            env["SWARM_MODE"] = str(mode)

        args = [str(PY), str(ENTRY)]
        if resume:
            args.append("--resume")
        if append:
            args.append("--append")
        if goal and goal.strip():
            args += ["--goal", goal.strip()]

        effective_goal = goal.strip() if goal and goal.strip() else None
        if resume and not effective_goal:
            effective_goal = _goal_of_dir(d)

        fh = open(d / "ui_last_run.log", "w", encoding="utf-8", errors="replace")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            args, cwd=str(ROOT), env=env,
            stdout=fh, stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        _log_handles[sid] = fh
        _procs[sid] = proc
        _metas[sid] = {"goal": effective_goal, "resume": resume,
                       "started_at": time.time(), "exit_code": None}
        _set_view(sid)
        return {"ok": True, "pid": proc.pid, "sid": sid}


def stop_run(sid: str | None = None) -> dict:
    """中断当前查看的会话（或指定 sid）的运行。"""
    with _lock:
        sid = sid or _view_sid
        if not sid:
            return {"ok": False, "error": "当前没有在运行的任务"}
        cur = _running_info(sid)
        if not cur:
            return {"ok": False, "error": "当前没有在运行的任务"}
        pid = cur.get("pid")
        proc = _procs.get(sid)
        try:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                for _ in range(30):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.2)
                else:
                    proc.kill()
            elif os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"],
                               capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.kill(int(pid), 15)
            for _ in range(20):
                if not _pid_alive(pid):
                    break
                time.sleep(0.2)
            try:
                (_sdir(sid) / "run.pid").unlink(missing_ok=True)
            except Exception:
                pass
            m = _metas.setdefault(sid, {})
            m["exit_code"] = None
            m["ended_at"] = time.time()
            return {"ok": True, "killed_pid": pid, "source": cur.get("source"), "sid": sid}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ---------------- 数据读取 ----------------
def _remember_goal(goal: str | None) -> str | None:
    """把该会话最近需求记到磁盘，页面刷新后仍能显示在气泡里。"""
    try:
        d = _view_dir()
        lf = d / "last_goal.txt"
        if goal and goal.strip():
            txt = goal.strip()
            if not lf.exists() or lf.read_text(encoding="utf-8", errors="replace") != txt:
                lf.parent.mkdir(parents=True, exist_ok=True)
                lf.write_text(txt, encoding="utf-8")
            return txt
        if lf.exists():
            old = lf.read_text(encoding="utf-8", errors="replace").strip()
            return old or None
    except Exception:
        return goal
    return None


def read_status() -> dict:
    sid = _view_sid
    cur = _running_info(sid) if sid else None
    running = cur is not None
    meta = _metas.get(sid) or {}
    elapsed = None
    if running and cur.get("started_at"):
        elapsed = round(time.time() - float(cur["started_at"]), 1)
    elif meta.get("started_at") and meta.get("ended_at"):
        elapsed = round(meta["ended_at"] - meta["started_at"], 1)
    goal = (cur.get("goal") if cur else None) or meta.get("goal") or _goal_of_dir(_view_dir())
    return {
        "running": running,
        "pid": cur.get("pid") if cur else None,
        "goal": _remember_goal(goal),
        "source": cur.get("source") if cur else None,
        "resume": meta.get("resume"),
        "elapsed": elapsed,
        "exit_code": meta.get("exit_code"),
        "port": PORT,
        "sid": sid,
        "running_sids": running_sids(),
    }


def read_state() -> dict:
    sf = _view_dir() / "state.json"
    if not sf.exists():
        return {"tasks": [], "stats": {}, "updated_at": None}
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
    except Exception:
        time.sleep(0.1)
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
        except Exception:
            return {"tasks": [], "stats": {}, "updated_at": None}

    tasks = data.get("tasks", [])
    done = [t for t in tasks if t.get("status") == "done"]
    durs = [t["finished_at"] - t["started_at"] for t in done
            if t.get("started_at") and t.get("finished_at")]
    stats = {
        "total": len(tasks),
        "done": len(done),
        "failed": len([t for t in tasks if t.get("status") == "failed"]),
        "blocked": len([t for t in tasks if t.get("status") == "blocked"]),
        "running": len([t for t in tasks if t.get("status") == "running"]),
        "attempts": sum(t.get("attempts", 0) for t in tasks),
        "lazy": sum(t.get("lazy_hits", 0) for t in tasks),
        "avg_sec": round(sum(durs) / len(durs), 1) if durs else 0,
    }
    return {"tasks": tasks, "stats": stats, "updated_at": data.get("saved_at")}


def read_events(since: int = 0) -> dict:
    ef = _view_dir() / "events.jsonl"
    if not ef.exists():
        return {"events": [], "total": 0}
    try:
        lines = ef.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return {"events": [], "total": 0}
    total = len(lines)
    out = []
    start = since if 0 <= since <= total else 0
    for line in lines[start:]:
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return {"events": out, "total": total}


def read_log(since: int = 0) -> dict:
    lf = _view_dir() / "ui_last_run.log"
    if not lf.exists():
        return {"lines": [], "total": 0}
    try:
        lines = lf.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return {"lines": [], "total": 0}
    total = len(lines)
    start = since if 0 <= since <= total else max(0, total - 200)
    return {"lines": lines[start:], "total": total}


_ARTIFACT_EXT = {
    ".md", ".pptx", ".ppt", ".xlsx", ".xls", ".csv", ".png", ".jpg", ".jpeg",
    ".docx", ".pdf", ".html", ".txt", ".json", ".py", ".svg",
}


def list_files() -> dict:
    items = []
    vd = _view_dir()
    if vd.exists():
        for p in sorted(vd.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in _ARTIFACT_EXT:
                continue
            rel = p.relative_to(vd).as_posix()
            if rel.startswith("toolbox/") or rel.startswith("skills/"):
                continue
            items.append({
                "rel": rel,
                "name": p.name,
                "group": rel.split("/")[0],
                "size": p.stat().st_size,
                "mtime": p.stat().st_mtime,
            })
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"files": items}


_TEXT_EXT = {".md", ".txt", ".json", ".csv", ".html", ".py", ".svg"}


def read_file(rel: str) -> dict:
    try:
        vd = _view_dir()
        p = (vd / rel).resolve()
        if vd.resolve() not in p.parents:
            return {"ok": False, "error": "路径越界，拒绝读取"}
        if not p.exists():
            return {"ok": False, "error": "文件不存在"}
        if p.suffix.lower() not in _TEXT_EXT:
            return {"ok": False, "error": "该文件为二进制产物（" + p.suffix + "），请点「打开所在文件夹」用系统程序查看"}
        return {"ok": True, "name": p.name, "content": p.read_text(encoding="utf-8", errors="replace")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}


# ---------------- 会话管理 ----------------
def new_session() -> dict:
    """新建一个空白会话并切过去。不删任何旧会话。"""
    with _lock:
        sid = _new_sid()
        d = _sdir(sid)
        d.mkdir(parents=True, exist_ok=True)
        _set_view(sid)
        return {"ok": True, "sid": sid, "warnings": []}


def list_sessions_api() -> dict:
    try:
        out = []
        for sid in _all_sids():
            d = _sdir(sid)
            st = _stats_of_state(d / "state.json")
            mt = _sess_mtime(d)
            out.append({
                "id": sid,
                "goal": _goal_of_dir(d) or "",
                "tasks": st["tasks"], "done": st["done"], "failed": st["failed"],
                "mtime": mt, "created_at": mt,
                "running": _running_info(sid) is not None,
                "current": sid == _view_sid,
            })
        out.sort(key=lambda x: x.get("mtime") or 0, reverse=True)
        return {"ok": True, "sessions": out, "view": _view_sid, "running": running_sids()}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "sessions": []}


def switch_session_api(sid: str) -> dict:
    """切换查看的会话（不搬文件，运行中的会话也能看别的）。"""
    try:
        if not _valid_sid(sid) or not _sdir(sid).is_dir():
            return {"ok": False, "error": "会话不存在"}
        _set_view(sid)
        return {"ok": True, "id": sid}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _tree_size(d: Path) -> tuple:
    """返回 (文件数, 字节数)，用于删前统计。"""
    n = 0
    total = 0
    try:
        for p in d.rglob("*"):
            if p.is_file():
                n += 1
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except Exception:
        pass
    return n, total


def delete_session_api(sid: str) -> dict:
    """删除会话 = 把这个会话产生的所有数据彻底删掉（不是只删历史记录）。"""
    try:
        if not _valid_sid(sid):
            return {"ok": False, "error": "会话 id 非法"}
        d = _sdir(sid)
        if not d.is_dir():
            return {"ok": False, "error": "会话不存在"}
        if _running_info(sid):
            return {"ok": False, "error": "该会话正在运行，先中断再删除"}

        # 删前统计，删后给用户一个明确交代
        files, size = _tree_size(d)

        # 关掉本进程持有的日志句柄，否则 Windows 下删不掉
        fh = _log_handles.pop(sid, None)
        if fh is not None:
            try:
                fh.close()
            except Exception:
                pass
        _procs.pop(sid, None)
        _metas.pop(sid, None)

        # 整个会话目录连根删除：state/events/sandbox/published/workspace/
        # skills/toolbox/日志/pid 全在里面，一次性清干净
        shutil.rmtree(d, ignore_errors=True)
        if d.exists():                      # 被占用时退一步逐项删
            for item in list(d.iterdir()):
                try:
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink(missing_ok=True)
                except OSError:
                    pass
        still = d.exists() and any(d.iterdir())

        if _view_sid == sid:
            rest = [s for s in _all_sids() if s != sid]
            if rest:
                _set_view(max(rest, key=lambda s: _sess_mtime(_sdir(s))))
            else:
                new_session()
        return {"ok": not still, "sid": sid, "deleted_files": files,
                "deleted_bytes": size,
                "error": "部分文件被占用，已尽量删除" if still else None}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def read_arch_doc() -> dict:
    """返回「蜂群系统说明」原文，供侧栏「swarms 骨架」查看。"""
    try:
        text = (ROOT / "蜂群系统说明.md").read_text(encoding="utf-8")
        return {"ok": True, "text": text}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}


def perm_check() -> dict:
    """就地跑一遍权限闸门自检（临时目录，不污染真实产出）。"""
    import tempfile
    sys.path.insert(0, str(ROOT))
    try:
        from swarm import config as swarm_config
        from swarm.guard import PermissionDenied, PermissionGuard
        from swarm.models import (PERM_READ, PERM_READ_ALL, PERM_WRITE,
                                  PERM_WRITE_FINAL, AgentSpec)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    critic = AgentSpec(name="Critic", roles=["critic"], system_prompt="",
                       perms=[PERM_READ, PERM_READ_ALL])
    builder = AgentSpec(name="Builder-A", roles=["builder"], system_prompt="",
                        perms=[PERM_READ, PERM_WRITE])
    recorder = AgentSpec(name="Recorder", roles=["recorder"], system_prompt="",
                         perms=[PERM_READ, PERM_READ_ALL, PERM_WRITE, PERM_WRITE_FINAL])
    out = []
    old_ws = getattr(swarm_config, "WORKSPACE", None)
    try:
        with tempfile.TemporaryDirectory() as td:
            swarm_config.WORKSPACE = Path(td)
            guard = PermissionGuard(Path(td) / "swarm_run" / "sandbox")
            cases = [
                ("Critic 想改写别人的产出",
                 lambda: guard.write_note(critic, "hack.md", "x")),
                ("Critic 想读 .env 里的密钥",
                 lambda: guard.read_note(critic, ENV_FILE)),
                ("Builder-A 想偷看 Critic 的产出（缺 read:all）",
                 lambda: guard.read_note(builder, guard.sandbox / "Critic" / "review.md")),
                ("Builder-A 想发布到正式交付目录（缺 write:final）",
                 lambda: guard.publish_note(builder, "fake.md", "假文档")),
            ]
            for label, fn in cases:
                try:
                    fn()
                    out.append({"label": label, "blocked": False,
                                "detail": "竟然成功了，隔离有漏洞！"})
                except PermissionDenied as e:
                    out.append({"label": label, "blocked": True, "detail": str(e)})
                except Exception as e:  # noqa: BLE001
                    out.append({"label": label, "blocked": True,
                                "detail": f"{type(e).__name__}: {e}"})
            try:
                guard.publish_note(recorder, "权限自检_放行样例.md",
                                   "# 放行样例\n\nRecorder 有 write:final，正常发布。")
                out.append({"label": "Recorder 发布正式文档", "blocked": False,
                            "detail": "正例放行"})
            except Exception as e:  # noqa: BLE001
                out.append({"label": "Recorder 发布正式文档", "blocked": True,
                            "detail": f"正例被误拦：{e}"})
    finally:
        if old_ws is not None:
            swarm_config.WORKSPACE = old_ws
    return {"ok": True, "cases": out}


def list_plugins() -> dict:
    """列出本机已安装的 DSH 插件（profile bundles / 本地插件 / node_modules 里的插件包）。"""
    dsh_home = Path(os.getenv("DSH_HOME") or (Path.home() / ".dsh"))
    items = []
    seen = set()

    def _read_pkg(base):
        pj = base / "package.json"
        if not pj.exists():
            return None
        try:
            return json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            return None

    def add(name, version="", desc="", source=""):
        if not name or name in seen:
            return
        seen.add(name)
        items.append({"name": name, "version": version or "",
                      "description": desc or "", "source": source})

    def add_from_dir(path, source):
        d = _read_pkg(path)
        if d:
            add(d.get("name") or path.name, d.get("version"), d.get("description"), source)

    profiles = dsh_home / "profiles"
    if profiles.exists():
        for prof in sorted(profiles.iterdir(), key=lambda p: p.name):
            pj = _read_pkg(prof)
            if not pj:
                continue
            bundles = (((pj.get("dsh") or {}).get("profile") or {}).get("bundles") or [])
            nm = prof / "node_modules"
            for b in bundles:
                if not isinstance(b, str):
                    continue
                add_from_dir(nm / b, f"bundle · {prof.name}")
                if b not in seen:
                    add(b, "", "", f"bundle · {prof.name}")
            if nm.exists():
                for ent in sorted(nm.iterdir(), key=lambda p: p.name):
                    if ent.is_dir() and ent.name.startswith("dsh-"):
                        add_from_dir(ent, f"node_modules · {prof.name}")
                for scope in ("@local", "@tencent-connect"):
                    sd = nm / scope
                    if sd.exists():
                        for ent in sorted(sd.iterdir(), key=lambda p: p.name):
                            if ent.is_dir():
                                add_from_dir(ent, f"node_modules · {prof.name}")

    local = dsh_home / "plugins"
    if local.exists():
        for ent in sorted(local.iterdir(), key=lambda p: p.name):
            if ent.is_dir():
                add_from_dir(ent, "本地插件 · .dsh/plugins")

    return {"ok": True, "plugins": items, "count": len(items)}


def list_skills() -> dict:
    """列出本机已安装的 DSH skill（redteam / pentester 的 SKILL.md）。"""
    try:
        sys.path.insert(0, str(ROOT))
        from swarm.skills import discover_skills
        items = discover_skills()
        return {"ok": True, "skills": items, "count": len(items)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "skills": [], "count": 0}


def read_skill(name: str) -> dict:
    try:
        sys.path.insert(0, str(ROOT))
        from swarm.skills import read_skill as _read
        text = _read(name)
        if text is None:
            return {"ok": False, "error": "未找到 skill"}
        return {"ok": True, "content": text}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ---------------- 可用模型 ----------------
_MODELS_CACHE = {"at": 0.0, "models": []}


def _env_value(name: str) -> str | None:
    """从 .env 候选（swarm_data / swarms / 根目录）读配置值，再退回环境变量。"""
    for env_file in _env_files():
        if not env_file.exists():
            continue
        try:
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                name2, _, val = line.partition("=")
                if name2.strip() == name:
                    val = val.strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            pass
    return os.getenv(name)


def _deepseek_key() -> str | None:
    return _env_value("DEEPSEEK_API_KEY")


def _http_json(url: str, headers: dict | None = None, timeout: float = 8):
    import urllib.request
    req = urllib.request.Request(url, headers=headers or {"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def _probe_local_models() -> list:
    """本机模型：先扫内置 llama.cpp 的 GGUF 权重，再探测 Ollama / LM Studio。返回 [(model_id, label)]。"""
    out = []
    # 1) 内置 llama.cpp 直接加载的本地 GGUF（models/*.gguf）
    try:
        mdir = ROOT / "models"
        if mdir.exists():
            for p in sorted(mdir.glob("*.gguf")):
                try:
                    out.append(("local/" + p.stem, f"本地 · {p.stem}"))
                except OSError:
                    pass
    except Exception:
        pass
    # 2) Ollama
    try:
        data = _http_json("http://127.0.0.1:11434/api/tags", timeout=2)
        for m in data.get("models", []) or []:
            name = (m or {}).get("name") or (m or {}).get("model")
            if name:
                out.append(("ollama/" + str(name), "本地 · Ollama · " + str(name).split(":")[0]))
    except Exception:
        pass
    try:
        data = _http_json("http://127.0.0.1:1234/v1/models", timeout=2)
        for m in data.get("data", []) or []:
            mid = (m or {}).get("id")
            if mid:
                out.append(("lm_studio/" + str(mid), "本地 · LM Studio · " + str(mid)))
    except Exception:
        pass
    return out


def _fetch_provider_models(name: str, key: str) -> list:
    """拉某个云端 provider 的模型列表，返回 [(model_id, label)]。"""
    if name == "openai":
        data = _http_json("https://api.openai.com/v1/models",
                          {"Authorization": f"Bearer {key}", "Accept": "application/json"}, 10)
        return [("openai/" + str(m["id"]), "OpenAI · " + str(m["id"])) for m in (data.get("data") or []) if m.get("id")]
    if name == "anthropic":
        data = _http_json("https://api.anthropic.com/v1/models",
                          {"x-api-key": key, "anthropic-version": "2023-06-01", "Accept": "application/json"}, 10)
        return [("anthropic/" + str(m["id"]), "Anthropic · " + str(m["id"])) for m in (data.get("data") or []) if m.get("id")]
    if name == "gemini":
        data = _http_json(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}", timeout=10)
        out = []
        for m in data.get("models", []) or []:
            mid = str(m.get("name") or "").split("/")[-1]
            if mid:
                out.append(("gemini/" + mid, "Gemini · " + mid))
        return out
    if name == "groq":
        data = _http_json("https://api.groq.com/openai/v1/models",
                          {"Authorization": f"Bearer {key}", "Accept": "application/json"}, 10)
        return [("groq/" + str(m["id"]), "Groq · " + str(m["id"])) for m in (data.get("data") or []) if m.get("id")]
    if name == "moonshot":
        data = _http_json("https://api.moonshot.cn/v1/models",
                          {"Authorization": f"Bearer {key}", "Accept": "application/json"}, 10)
        return [("moonshot/" + str(m["id"]), "Moonshot · " + str(m["id"])) for m in (data.get("data") or []) if m.get("id")]
    if name == "dashscope":
        data = _http_json("https://dashscope.aliyuncs.com/compatible-mode/v1/models",
                          {"Authorization": f"Bearer {key}", "Accept": "application/json"}, 10)
        return [("dashscope/" + str(m["id"]), "DashScope · " + str(m["id"])) for m in (data.get("data") or []) if m.get("id")]
    if name == "zhipu":
        data = _http_json("https://open.bigmodel.cn/api/paas/v4/models",
                          {"Authorization": f"Bearer {key}", "Accept": "application/json"}, 10)
        return [("zhipu/" + str(m["id"]), "Zhipu · " + str(m["id"])) for m in (data.get("data") or []) if m.get("id")]
    return []


_PROVIDER_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "moonshot": "MOONSHOT_API_KEY",
    "dashscope": "DASHSCOPE_API_KEY",
    "zhipu": "ZHIPUAI_API_KEY",
}


def list_models(force: bool = False) -> dict:
    """列出所有可用模型：本机 AI 排最前，其次 DeepSeek 与其他已配置 key 的 provider。"""
    now = time.time()
    if not force and _MODELS_CACHE["models"] and now - _MODELS_CACHE["at"] < 600:
        return {"ok": True, "models": _MODELS_CACHE["models"],
                "labels": _MODELS_CACHE.get("labels", {}),
                "local": _MODELS_CACHE.get("local", []), "cached": True}
    models: list = []
    labels: dict = {}
    errors: list = []
    local_ids: list = []

    def add(mid: str, label: str) -> None:
        if mid and mid not in labels:
            models.append(mid)
            labels[mid] = label

    for mid, label in _probe_local_models():
        local_ids.append(mid)
        add(mid, label)

    key = _deepseek_key()
    if key:
        try:
            data = _http_json("https://api.deepseek.com/v1/models",
                              {"Authorization": f"Bearer {key}", "Accept": "application/json"}, 8)
            for m in data.get("data", []) or []:
                mid = (m or {}).get("id")
                if mid:
                    add(mid if "/" in mid else f"deepseek/{mid}", "DeepSeek · " + mid)
        except Exception as e:  # noqa: BLE001
            errors.append("deepseek: " + str(e)[:120])
    for mid in ("deepseek/deepseek-flash", "deepseek/deepseek-v4-pro"):
        add(mid, "DeepSeek · " + mid.split("/")[-1])

    for name, envname in _PROVIDER_KEYS.items():
        k = _env_value(envname)
        if not k:
            continue
        try:
            for mid, label in _fetch_provider_models(name, k):
                add(mid, label)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {str(e)[:120]}")

    _MODELS_CACHE.update({"at": now, "models": models, "labels": labels, "local": local_ids})
    return {"ok": True, "models": models, "labels": labels, "local": local_ids, "errors": errors}


# ---------------- API Key 读写 ----------------
def _env_write_file() -> Path:
    """写回位置：优先「程序目录之外」的 swarm_data\\.env，其次已存在的候选，最后老位置。"""
    cands = _env_files()
    for p in cands:
        try:
            if p.is_file():
                return p
        except Exception:
            continue
    return cands[0]


ENV_FILE = _env_write_file()


def real_paths() -> dict:
    """程序与数据各自的真实位置，给前端「使用说明 / 复制路径」用。"""
    run = _data_root() / "swarm_run"
    return {
        "program_root": str(ROOT),
        "data_root": str(_data_root()),
        "run_dir": str(run),
        "published": str(run / "published"),
        "sandbox": str(run / "sandbox"),
        "events": str(run / "events.jsonl"),
        "state": str(run / "state.json"),
        "log": str(UI_DIR / "watch.log"),
        "env_file": str(ENV_FILE),
    }


def key_status() -> dict:
    key = _deepseek_key() or ""
    if not key:
        return {"configured": False, "masked": "", "env_file": str(ENV_FILE)}
    masked = (key[:6] + "…" + key[-4:]) if len(key) > 14 else (key[:3] + "…")
    return {"configured": True, "masked": masked, "length": len(key), "env_file": str(ENV_FILE)}


def save_key(new_key: str) -> dict:
    """只改 swarms\\.env 里 DEEPSEEK_API_KEY 这一行，别的配置原样保留。"""
    new_key = (new_key or "").strip().strip('"').strip("'")
    if not new_key.startswith("sk-") or len(new_key) < 20:
        return {"ok": False, "error": "Key 格式不对：应以 sk- 开头，长度不少于 20 位"}
    try:
        lines = []
        if ENV_FILE.exists():
            lines = ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        out, found = [], False
        for line in lines:
            if line.strip().startswith("DEEPSEEK_API_KEY"):
                out.append(f'DEEPSEEK_API_KEY="{new_key}"')
                found = True
            else:
                out.append(line)
        if not found:
            out.append(f'DEEPSEEK_API_KEY="{new_key}"')
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        ENV_FILE.write_text("\n".join(out).rstrip("\n") + "\n", encoding="utf-8")
        _MODELS_CACHE.update({"at": 0.0, "models": []})   # 换 Key 后模型列表重拉
        os.environ["DEEPSEEK_API_KEY"] = new_key
        return {"ok": True, **key_status()}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}


# ---------------- 打开文件夹并置顶 ----------------
def _focus_explorer(path) -> bool:
    """把已打开的、且标题里含目标文件夹名的资源管理器窗口切到前台。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u32 = ctypes.windll.user32
        key = Path(path).name or Path(path).drive
        hit = {"hwnd": 0}

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _):
            if hit["hwnd"] or not u32.IsWindowVisible(hwnd):
                return True
            cls = ctypes.create_unicode_buffer(128)
            u32.GetClassNameW(hwnd, cls, 128)
            if cls.value != "CabinetWClass":
                return True
            n = u32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            if key and key.lower() in buf.value.lower():
                hit["hwnd"] = hwnd
                return False
            return True

        u32.EnumWindows(WNDENUMPROC(_cb), 0)
        hwnd = hit["hwnd"]
        if not hwnd:
            return False
        # 浏览器在前台时，Windows 会拦住普通进程抢焦点，先点一下 Alt 解除限制
        VK_MENU, KEYEVENTF_KEYUP = 0x12, 0x0002
        u32.keybd_event(VK_MENU, 0, 0, 0)
        u32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        u32.ShowWindow(hwnd, 9)              # SW_RESTORE
        u32.SwitchToThisWindow(hwnd, True)   # 绕过前台锁定
        u32.BringWindowToTop(hwnd)
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.2)                      # 等窗口真的到前台再判断
        return u32.GetForegroundWindow() == hwnd
    except Exception:
        return False


# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = "SwarmUI/1.0"

    def log_message(self, fmt, *args):  # 静音访问日志
        return

    def _send(self, code: int, body: bytes, ctype: str):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # 浏览器中途断开（WinError 10053/10054）属正常，静默即可

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            return {}

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        q = urllib.parse.parse_qs(parsed.query)

        def num(key, default=0):
            try:
                return int(q.get(key, [default])[0])
            except Exception:
                return default

        if path in ("/", "/index.html"):
            f = UI_DIR / "index.html"
            if not f.exists():
                self._send(500, b"index.html missing", "text/plain; charset=utf-8")
                return
            self._send(200, f.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/status":
            self._json(read_status())
        elif path == "/api/state":
            self._json(read_state())
        elif path == "/api/events":
            self._json(read_events(num("since")))
        elif path == "/api/log":
            self._json(read_log(num("since")))
        elif path == "/api/files":
            self._json(list_files())
        elif path == "/api/models":
            self._json(list_models(force=(q.get("force", ["0"])[0] == "1")))
        elif path == "/api/key":
            self._json(key_status())
        elif path == "/api/paths":
            self._json(real_paths())
        elif path == "/api/file":
            self._json(read_file(q.get("rel", [""])[0]))
        elif path == "/api/doc":
            self._json(read_arch_doc())
        elif path == "/api/perm_check":
            self._json(perm_check())
        elif path == "/api/plugins":
            self._json(list_plugins())
        elif path == "/api/sessions":
            self._json(list_sessions_api())
        elif path == "/api/skills":
            self._json(list_skills())
        elif path == "/api/modes":
            try:
                sys.path.insert(0, str(ROOT))
                from swarm import modes as _modes
                self._json({"ok": True, "modes": _modes.labels()})
            except Exception as e:  # noqa: BLE001
                self._json({"ok": False, "error": str(e), "modes": []})
        elif path == "/api/skill":
            self._json(read_skill(q.get("name", [""])[0]))
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        if path == "/api/run":
            self._json(start_run(
                goal=body.get("goal"),
                resume=False,
                concurrency=body.get("concurrency"),
                vote_rounds=body.get("vote_rounds"),
                model=body.get("model"),
                model_map=body.get("model_map"),
                model_fallback=body.get("model_fallback"),
                plugins=body.get("plugins"),
                skills=body.get("skills"),
                allow_all=body.get("allow_all"),
                mode=body.get("mode"),
                continue_session=body.get("continue_session"),
            ))
        elif path == "/api/resume":
            self._json(start_run(resume=True, concurrency=body.get("concurrency"),
                                 vote_rounds=body.get("vote_rounds"),
                                 model=body.get("model"),
                                 model_map=body.get("model_map"),
                                 model_fallback=body.get("model_fallback"),
                                 plugins=body.get("plugins"),
                                 skills=body.get("skills"), allow_all=body.get("allow_all"),
                                 mode=body.get("mode")))
        elif path == "/api/stop":
            self._json(stop_run())
        elif path == "/api/key":
            self._json(save_key(body.get("key", "")))
        elif path == "/api/open":
            rel = body.get("rel") or "published"
            base = _view_dir()
            try:
                target = (base / rel).resolve()
            except Exception:
                target = base
            if target != base.resolve() and base.resolve() not in target.parents:
                target = base  # 越界，退回运行目录
            if not target.exists():
                target = base
            try:
                os.startfile(str(target))          # 打开资源管理器
                shown = _focus_explorer(target)    # 顶到最前面，免得被浏览器挡住
                self._json({"ok": True, "path": str(target), "focused": bool(shown)})
            except Exception as e:  # noqa: BLE001
                self._json({"ok": False, "error": str(e), "path": str(target)})
        elif path == "/api/new_session":
            self._json(new_session())
        elif path == "/api/session_switch":
            self._json(switch_session_api(str(body.get("id") or "")))
        elif path == "/api/session_delete":
            self._json(delete_session_api(str(body.get("id") or "")))
        else:
            self._json({"ok": False, "error": "not found"}, 404)


def main() -> None:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
    LEGACY_RUN_DIR.mkdir(parents=True, exist_ok=True)
    _load_view()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"蜂群控制台已启动: http://127.0.0.1:{PORT}")
    print("关闭这个窗口即停止服务。")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        for _sid, _p in list(_procs.items()):
            try:
                if _p.poll() is None:
                    _p.terminate()
            except Exception:
                pass
        srv.server_close()


if __name__ == "__main__":
    main()
