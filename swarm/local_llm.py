"""本机大模型运行时：内置 llama.cpp (llama-server) 直接加载 GGUF 权重。

不依赖 Ollama / LM Studio 等外部软件：只要 ``models`` 目录里有
``*.gguf`` 文件，就能在模型下拉里直接选到并运行（id 形如 ``local/<文件名去后缀>``）。

用法（run_swarm 内部自动调用）：启动 llama-server 监听 127.0.0.1:8089，
提供 OpenAI 兼容的 /v1 接口；Worker 侧把 MODEL 换成 ``openai/local`` 并设置
OPENAI_API_BASE 指向它。
"""
from __future__ import annotations

import os
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from . import config

LLAMA_DIR = config.HOME / "llama.cpp"
MODELS_DIR = Path(os.getenv("SWARM_MODEL_DIR", str(config.HOME / "models")))
SERVER_PORT = int(os.getenv("SWARM_LOCAL_PORT", "8089"))

_SERVER: Dict[str, object] = {"proc": None, "model": None}


def server_exe() -> Path:
    return Path(os.getenv("SWARM_LLAMA_SERVER", str(LLAMA_DIR / "llama-server.exe")))


def list_local_models() -> List[dict]:
    """扫描 models 目录里的 GGUF 模型。"""
    out: List[dict] = []
    if not MODELS_DIR.exists():
        return out
    for p in sorted(MODELS_DIR.glob("*.gguf")):
        try:
            out.append({"id": "local/" + p.stem, "name": p.name,
                        "path": str(p), "size": p.stat().st_size})
        except OSError:
            pass
    return out


def resolve(model_id: str) -> Optional[Path]:
    """把 local/xxx（或 xxx）解析成模型文件路径。"""
    name = model_id or ""
    if name.startswith("local/"):
        name = name[len("local/"):]
    if not name:
        return None
    direct = MODELS_DIR / name
    if direct.exists():
        return direct
    if not name.lower().endswith(".gguf"):
        with_ext = MODELS_DIR / (name + ".gguf")
        if with_ext.exists():
            return with_ext
    for m in list_local_models():
        if m["id"] == model_id or m["name"] == name or Path(m["name"]).stem == name:
            return Path(m["path"])
    return None


def _bypass_proxy_for_local() -> None:
    """让 httpx/openai SDK 访问本机 llama-server 时不走系统代理。

    Windows 上系统代理（如 Clash 127.0.0.1:7890）会被 httpx 经 getproxies() 读入，
    httpx 默认不豁免 localhost —— 请求被发到代理就得到 502（litellm.APIError）。
    加 NO_PROXY 后 httpx 会把这些地址设为直连。
    """
    cur = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    parts = [p.strip() for p in cur.split(",") if p.strip()]
    for h in ("127.0.0.1", "localhost", "::1"):
        if h not in parts:
            parts.append(h)
    val = ",".join(parts)
    os.environ["NO_PROXY"] = val
    os.environ["no_proxy"] = val


def _alive(port: Optional[int] = None) -> bool:
    port = port or SERVER_PORT
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _free_port() -> int:
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
    finally:
        s.close()


def start_server(model_id: str, port: Optional[int] = None) -> dict:
    """启动 llama-server 并等待就绪；返回 {'ok':True,'base_url':...} 或 {'ok':False,'error':...}。"""
    port = port or SERVER_PORT
    _bypass_proxy_for_local()  # 本机模型直连，不走系统代理
    exe = server_exe()
    if not exe.exists():
        return {"ok": False, "error": f"找不到 llama-server：{exe}"}
    path = resolve(model_id)
    if path is None:
        return {"ok": False, "error": f"找不到本地模型文件：{model_id}（应放在 {MODELS_DIR}）"}

    proc = _SERVER.get("proc")
    if proc is not None and getattr(proc, "poll", None) and proc.poll() is None and _alive(port):
        if _SERVER.get("model") == str(path):
            return {"ok": True, "base_url": f"http://127.0.0.1:{port}/v1"}
        stop_server()
    elif proc is None and _alive(port):
        # 默认端口已被另一个会话的 llama-server 占用 → 换一个空闲端口，支持多会话并发
        port = _free_port()

    ctx = os.getenv("SWARM_LOCAL_CTX", "8192")
    threads = os.getenv("SWARM_LOCAL_THREADS", str(max(4, (os.cpu_count() or 8) // 2)))
    ngl = os.getenv("SWARM_LOCAL_NGL", "0")
    args = [str(exe), "-m", str(path), "--host", "127.0.0.1", "--port", str(port),
            "-c", str(ctx), "-t", str(threads), "-ngl", str(ngl)]
    try:
        proc = subprocess.Popen(
            args, cwd=str(LLAMA_DIR),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"启动 llama-server 失败：{e}"}
    _SERVER["proc"] = proc
    _SERVER["model"] = str(path)

    deadline = time.time() + float(os.getenv("SWARM_LOCAL_START_TIMEOUT", "240"))
    while time.time() < deadline:
        if proc.poll() is not None:
            return {"ok": False, "error": f"llama-server 启动后退出（返回码 {proc.returncode}）"}
        if _alive(port):
            return {"ok": True, "base_url": f"http://127.0.0.1:{port}/v1"}
        time.sleep(1)
    return {"ok": False, "error": "等待 llama-server 就绪超时（模型可能太大 / 内存不足）"}


def stop_server() -> None:
    proc = _SERVER.get("proc")
    if proc is not None and getattr(proc, "poll", None) and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    _SERVER["proc"] = None
    _SERVER["model"] = None
