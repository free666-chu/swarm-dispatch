"""蜂群工具层：让 Worker 真正联网、执行代码、开浏览器、产出 Office 文件。

模型输出一行 ``[[TOOL]] {"name":"...","arguments":{...}}`` 就触发一次真实工具执行，
workers.run_task 会把结果回填给模型，直到模型给出最终答案。
"""
from __future__ import annotations

import ast
import html
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import requests

from . import config

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

TOOLBOX = config.RUN_DIR / "toolbox"
TOOLBOX.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- 基础工具
def _clean_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def web_search(query: str, max_results: int = 5) -> str:
    """必应搜索，返回 标题 / URL / 摘要。"""
    q = (query or "").strip()
    if len(q) < 4:
        return (f"（已拦下）查询词「{q}」太短，搜出来只会是词典释义。"
                "请用具体关键词，例如：python 爬虫 打包 apk、requests 登录 教务系统。")
    r = requests.get(
        "https://www.bing.com/search",
        params={"q": q},
        timeout=20,
        headers={"User-Agent": _UA},
    )
    r.raise_for_status()
    blocks = re.findall(r'<li class="b_algo".*?</li>', r.text, re.S)
    out = []
    for i, b in enumerate(blocks[: max(1, int(max_results))], 1):
        m = re.search(r'<h2[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        title = _clean_html(m.group(2)) if m else ""
        url = m.group(1) if m else ""
        p = re.search(r"<p[^>]*>(.*?)</p>", b, re.S)
        snip = _clean_html(p.group(1)) if p else ""
        out.append(f"[{i}] {title}\n{url}\n{snip}")
    return "\n\n".join(out) if out else "（没有搜索结果）"


def web_fetch(url: str, max_chars: int = 6000) -> str:
    """抓取网页正文（HTML 会去标签）。"""
    if not url.lower().startswith(("http://", "https://")):
        return "web_fetch 只支持 http(s) URL"
    r = requests.get(url, timeout=20, headers={"User-Agent": _UA})
    ct = (r.headers.get("content-type") or "").lower()
    body = r.text
    if "html" in ct or "<html" in body[:800].lower():
        text = _clean_html(body)
    else:
        text = body
    cut = int(max_chars or 6000)
    truncated = "…（已截断）" if len(text) > cut else ""
    return f"HTTP {r.status_code} | {url}\n\n{text[:cut]}{truncated}"


def _workdir() -> Path:
    d = config.RUN_DIR / "workspace"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _subprocess_env() -> dict:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def run_python(code: str, timeout: int = 60) -> str:
    """用本机 Python 运行一段代码，返回 stdout/stderr。"""
    workdir = _workdir()
    script = TOOLBOX / f"run_{int(time.time() * 1000)}.py"
    script.write_text(str(code), encoding="utf-8")
    try:
        p = subprocess.run(
            [config.TOOL_PYTHON, str(script)],
            capture_output=True, text=True, timeout=max(5, min(int(timeout), 300)),
            cwd=str(workdir), env=_subprocess_env(), encoding="utf-8", errors="replace",
        )
        out = (p.stdout or "") + (("\n[stderr]\n" + p.stderr) if p.stderr else "")
        return f"exit={p.returncode}\n{out[:8000]}"
    except subprocess.TimeoutExpired:
        return f"超时（>{timeout}s）"


def run_shell(command: str, timeout: int = 60) -> str:
    """执行 PowerShell 命令，返回输出。"""
    workdir = _workdir()
    sh = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$OutputEncoding = [System.Text.Encoding]::UTF8; " + str(command)
    )
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", sh],
            capture_output=True, text=True, timeout=max(5, min(int(timeout), 300)),
            cwd=str(workdir), env=_subprocess_env(), encoding="utf-8", errors="replace",
        )
        out = (p.stdout or "") + (("\n[stderr]\n" + p.stderr) if p.stderr else "")
        return f"exit={p.returncode}\n{out[:8000]}"
    except subprocess.TimeoutExpired:
        return f"超时（>{timeout}s）"


def _resolve_tool_path(path: str) -> Path:
    """相对路径 → 工作目录 (swarm_run/workspace)；绝对路径原样使用。"""
    p = Path(str(path)).expanduser()
    if not p.is_absolute():
        p = _workdir() / p
    return p.resolve()


def list_dir(path: str = ".") -> str:
    """列出工作目录（或指定路径）的内容。"""
    p = _resolve_tool_path(path)
    if not p.exists():
        return f"路径不存在: {p}"
    if p.is_file():
        return f"{p}  ({p.stat().st_size} B)"
    out = []
    try:
        for e in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name))[:200]:
            try:
                out.append((e.name + "/") if e.is_dir() else f"{e.name}  {e.stat().st_size} B")
            except OSError:
                pass
    except OSError as e:
        return f"读取目录失败: {e}"
    return "\n".join(out) or "(空目录)"


def read_file(path: str, max_chars: int = 8000, offset: int = 0) -> str:
    p = _resolve_tool_path(path)
    if not p.exists() or not p.is_file():
        return f"文件不存在: {p}"
    try:
        t = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:  # noqa: BLE001
        return f"读取失败: {e}"
    cut = int(max_chars or 8000)
    start = max(0, int(offset or 0))
    body = t[start:start + cut]
    head = f"[{p.name} 共 {len(t)} 字符，本段 {start}~{start + len(body)}]\n" if len(t) > cut else ""
    tail = ""
    rest = len(t) - start - len(body)
    if rest > 0:
        tail = (f"\n…（后面还有 {rest} 字符；继续读用 offset={start + len(body)}，"
                "只想看函数/类签名用 list_defs）")
    return head + body + tail


def list_defs(path: str) -> str:
    """只提取函数/类签名，用于集成时快速摸接口，不读正文。"""
    p = _resolve_tool_path(path)
    if not p.exists() or not p.is_file():
        return f"文件不存在: {p}"
    try:
        src = p.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src)
    except Exception as e:  # noqa: BLE001
        return f"无法解析（{type(e).__name__}: {e}），改用 read_file 看前 50 行"

    def sigof(n) -> str:
        try:
            a = ast.unparse(n.args)
        except Exception:  # noqa: BLE001
            a = "..."
        ret = ""
        if getattr(n, "returns", None) is not None:
            try:
                ret = " -> " + ast.unparse(n.returns)
            except Exception:  # noqa: BLE001
                ret = ""
        return f"({a}){ret}"

    out = [f"[{p.name}] {len(src)} 字符，对外接口："]
    exported = set()
    for n in tree.body:
        if isinstance(n, ast.Assign):
            for tgt in n.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                    try:
                        exported = {e.value for e in n.value.elts
                                    if isinstance(e, ast.Constant) and isinstance(e.value, str)}
                        out.append("__all__ = " + ast.unparse(n.value))
                    except Exception:  # noqa: BLE001
                        pass
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            if n.name.startswith("_") and n.name not in exported:
                continue
            bases = ""
            try:
                if n.bases:
                    bases = "(" + ", ".join(ast.unparse(b) for b in n.bases) + ")"
            except Exception:  # noqa: BLE001
                bases = ""
            out.append(f"class {n.name}{bases}")
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("_"):
                    out.append(f"    def {m.name}{sigof(m)}")
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if n.name.startswith("_") and n.name not in exported:
                continue
            out.append(f"def {n.name}{sigof(n)}")
        elif isinstance(n, ast.Assign):
            for tgt in n.targets:
                if isinstance(tgt, ast.Name) and tgt.id not in ("__all__",) and not tgt.id.startswith("_"):
                    out.append(f"{tgt.id} = …")
                    break
    if len(out) == 1:
        out.append("（没有函数或类，可能只是配置/数据文件）")
    return "\n".join(out[:80])


def write_file(path: str, content: str) -> str:
    p = _resolve_tool_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(content), encoding="utf-8")
    return f"已写入 {p}（{len(str(content))} 字符）"


def edit_file(path: str, old: str, new: str) -> str:
    p = _resolve_tool_path(path)
    if not p.exists():
        return f"文件不存在: {p}"
    t = p.read_text(encoding="utf-8", errors="replace")
    if old not in t:
        return f"没找到要替换的文本（old 未出现）：{old[:60]!r}"
    p.write_text(t.replace(old, new, 1), encoding="utf-8")
    return f"已修改 {p}"


def run_python_file(path: str, args: str = "", timeout: int = 60) -> str:
    """运行工作目录下的 .py 文件（用带 Office 依赖的本机 Python）。"""
    p = _resolve_tool_path(path)
    if not p.exists():
        return f"文件不存在: {p}"
    import shlex
    argv = [config.TOOL_PYTHON, str(p)] + (shlex.split(args) if args else [])
    try:
        r = subprocess.run(
            argv, capture_output=True, text=True, timeout=max(5, min(int(timeout), 300)),
            cwd=str(_workdir()), env=_subprocess_env(), encoding="utf-8", errors="replace",
        )
        out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
        return f"exit={r.returncode}\n{out[:8000]}"
    except subprocess.TimeoutExpired:
        return f"超时（>{timeout}s）"


def _edge() -> Optional[str]:
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.exists(p):
            return p
    return None


def browser_dom(url: str, timeout: int = 45) -> str:
    """用 headless Edge 打开网页并返回 DOM 文本（JS 渲染后的页面）。"""
    if not url.lower().startswith(("http://", "https://")):
        return "browser_dom 只支持 http(s) URL"
    edge = _edge()
    if not edge:
        return "未找到 Microsoft Edge，无法用浏览器打开"
    try:
        p = subprocess.run(
            [edge, "--headless=new", "--disable-gpu", "--no-sandbox", "--dump-dom", url],
            capture_output=True, text=True, timeout=int(timeout),
            encoding="utf-8", errors="replace",
        )
        text = _clean_html(p.stdout or "")
        return text[:8000] or "（DOM 为空）"
    except subprocess.TimeoutExpired:
        return f"超时（>{timeout}s）"


def browser_screenshot(url: str, filename: str = "", timeout: int = 45) -> str:
    """用 headless Edge 截图并保存到 published/。"""
    if not url.lower().startswith(("http://", "https://")):
        return "browser_screenshot 只支持 http(s) URL"
    edge = _edge()
    if not edge:
        return "未找到 Microsoft Edge，无法截图"
    name = os.path.basename(filename or "") or f"screenshot_{int(time.time())}.png"
    if not name.lower().endswith(".png"):
        name += ".png"
    out = config.RUN_DIR / "published" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [edge, "--headless=new", "--disable-gpu", "--no-sandbox",
             "--window-size=1280,800", f"--screenshot={out}", url],
            capture_output=True, text=True, timeout=int(timeout),
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return f"超时（>{timeout}s）"
    if out.exists():
        return f"截图已保存：{out} ({out.stat().st_size} B)"
    return "截图失败（未生成文件）"


# ---------------------------------------------------------------- Office 产出
def _run_office(kind: str, filename: str, spec: dict) -> str:
    ext = {"pptx": ".pptx", "xlsx": ".xlsx", "image": ".png"}[kind]
    name = os.path.basename(filename or "") or f"{kind}_{int(time.time())}{ext}"
    if not name.lower().endswith(ext):
        name += ext
    out = config.RUN_DIR / "published" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    specfile = TOOLBOX / f"spec_{kind}_{int(time.time() * 1000)}.json"
    specfile.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    gen = Path(__file__).resolve().parent / "office_gen.py"
    try:
        p = subprocess.run(
            [config.TOOL_PYTHON, str(gen), kind, str(specfile), str(out)],
            capture_output=True, text=True, timeout=120,
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return "生成超时"
    if p.returncode != 0 or not out.exists():
        return f"生成失败：{(p.stderr or p.stdout or '')[-1500:]}"
    return f"已生成：{out} ({out.stat().st_size} B)"


def make_pptx(filename: str, title: str = "", slides: Any = None, subtitle: str = "") -> str:
    """生成 PPTX 到 published/。slides=[{"title":"","bullets":[""]}]"""
    if isinstance(slides, str):
        try:
            slides = json.loads(slides)
        except Exception:
            slides = [{"title": "", "bullets": [slides]}]
    return _run_office("pptx", filename, {"title": title or filename, "subtitle": subtitle, "slides": slides or []})


def make_xlsx(filename: str, sheets: Any = None, rows: Any = None) -> str:
    """生成 XLSX 到 published/。sheets=[{"name":"","rows":[["a","b"]]}]"""
    if isinstance(sheets, str):
        try:
            sheets = json.loads(sheets)
        except Exception:
            sheets = None
    if rows is not None and isinstance(rows, str):
        try:
            rows = json.loads(rows)
        except Exception:
            rows = None
    if rows is not None and not sheets:
        sheets = [{"name": "Sheet1", "rows": rows}]
    return _run_office("xlsx", filename, {"sheets": sheets or [{"name": "Sheet1", "rows": []}]})


def make_image(filename: str, title: str = "", bars: Any = None, lines: Any = None) -> str:
    """生成 PNG（柱状图或文字卡片）到 published/。bars=[{"label":"A","value":3}]"""
    if isinstance(bars, str):
        try:
            bars = json.loads(bars)
        except Exception:
            bars = None
    if isinstance(lines, str):
        lines = [lines]
    return _run_office("image", filename, {"title": title or filename, "bars": bars or [], "lines": lines or []})


# ---------------------------------------------------------------- 调度层
_REGISTRY: Dict[str, Callable[..., str]] = {
    "web_search": web_search,
    "web_fetch": web_fetch,
    "list_dir": list_dir,
    "read_file": read_file,
    "list_defs": list_defs,
    "write_file": write_file,
    "edit_file": edit_file,
    "run_python": run_python,
    "run_python_file": run_python_file,
    "run_shell": run_shell,
    "browser_dom": browser_dom,
    "browser_screenshot": browser_screenshot,
    "make_pptx": make_pptx,
    "make_xlsx": make_xlsx,
    "make_image": make_image,
}
_ALIASES = {
    "websearch": "web_search",
    "defs": "list_defs",
    "interfaces": "list_defs",
    "signatures": "list_defs",
    "search": "web_search",
    "fetch": "web_fetch",
    "browser_text": "browser_dom",
    "browser": "browser_dom",
    "screenshot": "browser_screenshot",
    "python": "run_python",
    "shell": "run_shell",
    "ls": "list_dir",
    "cat": "read_file",
    "read": "read_file",
    "write": "write_file",
    "edit": "edit_file",
    "pptx": "make_pptx",
    "xlsx": "make_xlsx",
    "excel": "make_xlsx",
    "image": "make_image",
    "png": "make_image",
}

TOOL_GUIDE = """
【真实工具】需要实时信息、运行代码或产出文件时，必须真的调用工具（不能只说"做不到"）。
要调用工具，请在回答中单独输出一行（只输出这一个 JSON，然后停下等待结果）：
[[TOOL]] {"name":"工具名","arguments":{...}}
系统会把执行结果发回给你，你再继续；最终回答里不要再出现 [[TOOL]]。
可用工具：
- web_search(query, max_results=5)：必应搜索实时资料，返回标题/URL/摘要
- web_fetch(url, max_chars=6000)：抓取网页正文
- list_dir(path=".")：列出工作目录里的文件
- read_file(path, max_chars=8000)：读取文件
- write_file(path, content)：写文件（相对路径 → 工作目录）
- edit_file(path, old, new)：把文件里第一处 old 替换为 new
- run_python(code, timeout=60)：运行 Python 代码（已装 pandas/numpy/python-pptx/openpyxl/Pillow/python-docx），工作目录 swarm_run/workspace
- run_python_file(path, args="", timeout=60)：运行工作目录下的 .py 文件
- run_shell(command, timeout=60)：执行 PowerShell 命令
- browser_dom(url)：headless Edge 打开网页，返回 JS 渲染后的 DOM 文本
- browser_screenshot(url, filename)：headless Edge 截图保存到 published/，返回路径
- make_pptx(filename, title, slides=[{"title":"页标题","bullets":["要点1","要点2"]}])：生成 PPTX 到 published/
- make_xlsx(filename, sheets=[{"name":"表名","rows":[["列1","列2"],["a","b"]]}])：生成 XLSX 到 published/
- make_image(filename, title, bars=[{"label":"A","value":3}], lines=["文字行"])：生成 PNG 图表/卡片到 published/
规则：
1) 涉及最新信息/事实核查 → web_search / web_fetch；涉及计算、代码、测试 → run_python 真跑；
2) 要求 PPT/Excel/图片 → 直接调 make_pptx / make_xlsx / make_image（会真的生成文件）；
3) 一次只调一个工具，等结果回来再决定下一步。
""".strip()


_TOOL_MARKER = re.compile(
    r"\[\[\s*TOOL\s*\]\]|\[\s*TOOL\s*\]|【\s*TOOL\s*】|<\s*TOOL\s*>|\[\[\s*工具\s*\]\]",
    re.I,
)


def parse_tool_call(text: str) -> Optional[Dict[str, Any]]:
    """从模型输出里找出工具调用 JSON（[[TOOL]] / [TOOL] / 【TOOL】 都认）；找不到返回 None。"""
    if not text:
        return None
    m = _TOOL_MARKER.search(text)
    if not m:
        return None
    rest = text[m.end():].lstrip()
    if rest.startswith("```"):
        nl = rest.find("\n")
        rest = rest[nl + 1:] if nl != -1 else rest
    # 容忍 JSON 后面还有 markdown 围栏
    try:
        obj, _end = json.JSONDecoder().raw_decode(rest)
    except Exception:
        m = re.search(r"\{.*\}", rest, re.S)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
        except Exception:
            return None
    if isinstance(obj, dict) and obj.get("name"):
        args = obj.get("arguments")
        if args is None:
            args = obj.get("args") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {}
        return {"name": str(obj["name"]).strip(), "arguments": args if isinstance(args, dict) else {}}
    return None


def execute(name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
    """执行一个工具调用，返回文本结果（任何异常都转成文本，不抛）。"""
    n = _ALIASES.get((name or "").strip().lower(), (name or "").strip())
    fn = _REGISTRY.get(n)
    if fn is None:
        return f"未知工具「{name}」；可用：" + ", ".join(_REGISTRY)
    args = dict(arguments or {})
    try:
        return str(fn(**args))
    except TypeError as e:
        return f"参数错误：{e}；可用参数见工具说明"
    except Exception as e:  # noqa: BLE001
        return f"工具执行失败：{type(e).__name__}: {e}"


def tool_names() -> list:
    return list(_REGISTRY)
