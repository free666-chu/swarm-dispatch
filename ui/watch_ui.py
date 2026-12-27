# -*- coding: utf-8 -*-
"""控制台守护进程：server.py 挂了就自动拉起，并把输出写进 watch.log。

要点：
1. 单实例——同一时间只允许一个守护进程（watch.pid + 进程存活校验）。
2. 端口检查——8848 已在监听就只等待，不再起第二个 server。
启动方式：双击 ui\\start_ui.bat（内部用 PowerShell 隐藏启动本脚本）。
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

UI = Path(__file__).resolve().parent
ROOT = UI.parent
PY = ROOT / "swarms" / ".venv" / "Scripts" / "python.exe"
SRV = UI / "server.py"
LOG = UI / "watch.log"
PID_FILE = UI / "watch.pid"
PORT = int(os.getenv("SWARM_UI_PORT", "8848"))


def log(msg: str) -> None:
    line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = wintypes.DWORD()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def another_watchdog_running() -> bool:
    if not PID_FILE.exists():
        return False
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip() or 0)
    except Exception:
        return False
    if pid and pid != os.getpid() and _alive(pid):
        return True
    return False


def port_busy() -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", PORT))
        return False
    except OSError:
        return True
    finally:
        s.close()


def main() -> None:
    if another_watchdog_running():
        log("已有守护进程在跑，本次退出")
        return
    if not PY.exists():
        log(f"解释器不存在：{PY}")
        return

    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    log(f"守护启动（pid {os.getpid()}，端口 {PORT}）")
    fails = 0
    try:
        while True:
            if port_busy():
                time.sleep(3)          # 已经有 server 在服务，只看着
                fails = 0
                continue
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S] 启动 server.py\n"))
                f.flush()
                p = subprocess.Popen(
                    [str(PY), "-u", str(SRV)],
                    cwd=str(ROOT),
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                rc = p.wait()
            log(f"server.py 退出，返回码 {rc}")
            fails = fails + 1 if rc not in (0, None) else 0
            time.sleep(min(2 * max(fails, 1), 30))
    finally:
        try:
            if PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
