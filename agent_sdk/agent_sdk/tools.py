"""内置工具：Read / Write / Edit / Bash / Glob / Grep / WebFetch / WebSearch / TodoWrite / Task。

命名、参数与 Claude Agent SDK（Claude Code）尽量一致：
    Read(file_path, offset=1, limit=2000)     返回带行号的文本
    Write(file_path, content)
    Edit(file_path, old_string, new_string, replace_all=False)
    Bash(command, timeout=120)                Windows 走 PowerShell，其它走 bash
    Glob(pattern, path=None)
    Grep(pattern, path=None, glob=None, output_mode="files_with_matches", -i=False, head_limit=200)
    WebFetch(url, max_chars=8000)
    WebSearch(query, max_results=5)
    TodoWrite(todos=[{content, status, activeForm}])
    Task(description, prompt, subagent_type)  由引擎接管，派给 options.agents 里的子智能体
"""
from __future__ import annotations

import fnmatch
import glob as _glob
import html
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

_SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv",
              ".idea", ".vscode", "dist", "build", ".tox", ".mypy_cache", ".pytest_cache"}


class ToolError(Exception):
    """工具执行中可预期的错误：作为 is_error=True 的结果回传给模型。"""


@dataclass
class ToolContext:
    cwd: Path
    session_id: str = ""
    state: dict = field(default_factory=dict)
    options: Any = None


@dataclass
class ToolDef:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict, ToolContext], Any]
    read_only: bool = True


# ---------------------------------------------------------------- 工具函数
def _resolve(cwd: Path, raw: Any, ctx: ToolContext | None = None) -> Path:
    if not raw or not isinstance(raw, str):
        raise ToolError("缺少路径参数")
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = cwd / p
    p = p.resolve()
    if ctx is not None and getattr(ctx.options, "restrict_to_cwd", False):
        try:
            p.relative_to(Path(cwd).resolve())
        except ValueError:
            raise ToolError(
                f"路径超出工作目录，不能访问 {raw}。请改用相对路径（相对 {cwd}），例如：{Path(raw).name}"
            )
    return p


def _truncate(text: str, limit: int = 20000) -> str:
    if len(text) <= limit:
        return text
    head = text[: int(limit * 0.6)]
    tail = text[-int(limit * 0.35):]
    return head + f"\n…（中间省略 {len(text) - len(head) - len(tail)} 字符）…\n" + tail


def _clean_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- Read
def _read(inp: dict, ctx: ToolContext) -> str:
    path = _resolve(ctx.cwd, inp.get("file_path"), ctx)
    if not path.exists():
        raise ToolError(f"File does not exist: {path}")
    if path.is_dir():
        raise ToolError(f"{path} 是目录，不是文件")
    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        raise ToolError(f"{path} 是二进制文件（{len(data)} 字节），Read 只读文本")
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if not lines:
        return "(空文件)"
    offset = max(1, int(inp.get("offset") or 1))
    limit = max(1, int(inp.get("limit") or 2000))
    sel = lines[offset - 1: offset - 1 + limit]
    out = []
    for i, line in enumerate(sel, start=offset):
        if len(line) > 2000:
            line = line[:2000] + " …[行过长已截断]"
        out.append(f"{i:6d}\t{line}")
    body = "\n".join(out)
    remaining = len(lines) - (offset - 1 + len(sel))
    if remaining > 0:
        body += f"\n…（还有 {remaining} 行，用 offset={offset + limit} 继续读）"
    return body


# ---------------------------------------------------------------- Write
def _write(inp: dict, ctx: ToolContext) -> str:
    path = _resolve(ctx.cwd, inp.get("file_path"), ctx)
    content = inp.get("content")
    if content is None:
        raise ToolError("缺少 content 参数")
    existed = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(content), encoding="utf-8")
    verb = "updated" if existed else "created"
    return f"File {verb} successfully at: {path}（{len(str(content))} 字符）"


# ---------------------------------------------------------------- Edit
def _edit(inp: dict, ctx: ToolContext) -> str:
    path = _resolve(ctx.cwd, inp.get("file_path"), ctx)
    old = inp.get("old_string")
    new = inp.get("new_string")
    if old is None or new is None:
        raise ToolError("Edit 需要 old_string 和 new_string")
    old = str(old)
    new = str(new)
    if old == new:
        raise ToolError("old_string 与 new_string 相同，没有改动")
    if not path.exists():
        raise ToolError(f"File does not exist: {path}")
    src = path.read_text(encoding="utf-8", errors="replace")
    count = src.count(old)
    if count == 0:
        raise ToolError("old_string 在文件中找不到。请先 Read 文件确认原文（注意空格、缩进、换行）")
    replace_all = bool(inp.get("replace_all"))
    if count > 1 and not replace_all:
        raise ToolError(f"old_string 出现了 {count} 次，不唯一。扩大上下文使其唯一，或传 replace_all=true")
    if replace_all:
        out = src.replace(old, new)
    else:
        out = src.replace(old, new, 1)
    path.write_text(out, encoding="utf-8")
    first = old.splitlines()[0][:60] if old.splitlines() else ""
    return f"Edited {path}: 替换 {count if replace_all else 1} 处（{first!r} → {len(out)} 字符）"


# ---------------------------------------------------------------- Bash
def _bash(inp: dict, ctx: ToolContext) -> str:
    command = str(inp.get("command") or "").strip()
    if not command:
        raise ToolError("command 不能为空")
    timeout = int(inp.get("timeout") or 120)
    timeout = max(1, min(timeout, 600))
    env = os.environ.copy()
    extra = getattr(ctx.options, "env", None) if ctx.options is not None else None
    if isinstance(extra, dict):
        for k, v in extra.items():
            if isinstance(k, str) and isinstance(v, str):
                env[k] = v
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    custom = getattr(ctx.options, "shell", None) if ctx.options is not None else None
    if custom:
        args = list(custom) + [command]
        shell_name = "custom"
    elif os.name == "nt":
        exe = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
        prelude = ("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
                   "$OutputEncoding=[System.Text.Encoding]::UTF8; ")
        args = [exe, "-NoProfile", "-NonInteractive", "-Command", prelude + command]
        shell_name = "powershell"
    else:
        args = ["/bin/bash", "-lc", command]
        shell_name = "bash"
    try:
        p = subprocess.run(args, cwd=str(ctx.cwd), env=env, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"命令超时（>{timeout}s）: {command[:160]}"
    except OSError as e:
        raise ToolError(f"无法启动 {shell_name}: {e}")
    out = p.stdout.decode("utf-8", errors="replace").strip()
    err = p.stderr.decode("utf-8", errors="replace").strip()
    parts = [f"exit_code={p.returncode}"]
    if out:
        parts.append(out)
    if err:
        parts.append("[stderr]\n" + err)
    if not out and not err:
        parts.append("(无输出)")
    return _truncate("\n".join(parts))


# ---------------------------------------------------------------- Glob
def _glob_files(inp: dict, ctx: ToolContext) -> str:
    pattern = str(inp.get("pattern") or "").strip()
    if not pattern:
        raise ToolError("缺少 pattern")
    base = _resolve(ctx.cwd, inp.get("path"), ctx) if inp.get("path") else ctx.cwd
    if not base.is_dir():
        raise ToolError(f"目录不存在: {base}")
    hits = _glob.glob(pattern, root_dir=str(base), recursive=True)
    files = []
    for h in hits:
        p = base / h
        try:
            if p.is_file():
                files.append((p.stat().st_mtime, Path(h).as_posix()))
        except OSError:
            pass
    if not files:
        return "No files found"
    files.sort(reverse=True)
    lines = [f for _, f in files[:200]]
    if len(files) > 200:
        lines.append(f"…（共 {len(files)} 个，只列出前 200 个）")
    return "\n".join(lines)


# ---------------------------------------------------------------- Grep
def _walk_files(base: Path, glob_pat: Optional[str]) -> List[Path]:
    out: List[Path] = []
    if base.is_file():
        return [base]
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            p = Path(root) / name
            rel = p.relative_to(base).as_posix()
            if glob_pat and not (fnmatch.fnmatch(name, glob_pat) or fnmatch.fnmatch(rel, glob_pat)):
                continue
            out.append(p)
            if len(out) >= 5000:
                return out
    return out


def _grep(inp: dict, ctx: ToolContext) -> str:
    pattern = str(inp.get("pattern") or "")
    if not pattern:
        raise ToolError("缺少 pattern")
    flags = re.IGNORECASE if inp.get("-i") else 0
    try:
        rx = re.compile(pattern, flags)
    except re.error as e:
        raise ToolError(f"Invalid regex: {e}")
    base = _resolve(ctx.cwd, inp.get("path"), ctx) if inp.get("path") else ctx.cwd
    if not base.exists():
        raise ToolError(f"路径不存在: {base}")
    mode = str(inp.get("output_mode") or "files_with_matches")
    limit = max(1, int(inp.get("head_limit") or 200))
    show_lineno = inp.get("-n", True)
    files = _walk_files(base, inp.get("glob"))
    results: List[str] = []
    matched_files = 0
    for f in files:
        try:
            if f.stat().st_size > 2 * 1024 * 1024:
                continue
            data = f.read_bytes()
            if b"\x00" in data[:2048]:
                continue
            text = data.decode("utf-8", errors="replace")
        except OSError:
            continue
        rel = f.relative_to(base).as_posix() if base.is_dir() else f.name
        n = 0
        lines_hit: List[str] = []
        for i, line in enumerate(text.splitlines(), 1):
            if rx.search(line):
                n += 1
                if mode == "content":
                    prefix = f"{rel}:{i}:" if show_lineno else f"{rel}:"
                    lines_hit.append(prefix + line[:500])
                elif mode == "count":
                    break
        if n:
            matched_files += 1
            if mode == "files_with_matches":
                results.append(rel)
            elif mode == "count":
                results.append(f"{rel}:{n}")
            else:
                results.extend(lines_hit)
            if len(results) >= limit:
                break
    if not results:
        return "No matches found"
    if len(results) > limit:
        results = results[:limit] + [f"…（已截断，仅显示前 {limit} 条）"]
    return f"共匹配 {matched_files} 个文件\n" + "\n".join(results)


# ---------------------------------------------------------------- Web
def _web_fetch(inp: dict, ctx: ToolContext) -> str:
    url = str(inp.get("url") or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        raise ToolError("WebFetch 只支持 http(s) URL")
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": _UA})
    except requests.RequestException as e:
        raise ToolError(f"抓取失败: {type(e).__name__}: {e}")
    ct = (r.headers.get("content-type") or "").lower()
    body = r.text
    text = _clean_html(body) if ("html" in ct or "<html" in body[:800].lower()) else body
    cut = max(1000, min(int(inp.get("max_chars") or 8000), 50000))
    tail = "…（已截断）" if len(text) > cut else ""
    return f"HTTP {r.status_code} | {url}\n\n{text[:cut]}{tail}"


def _web_search(inp: dict, ctx: ToolContext) -> str:
    q = str(inp.get("query") or "").strip()
    if len(q) < 2:
        raise ToolError("query 不能为空")
    max_results = max(1, min(int(inp.get("max_results") or 5), 10))
    try:
        r = requests.get("https://www.bing.com/search", params={"q": q},
                         timeout=25, headers={"User-Agent": _UA})
        r.raise_for_status()
    except requests.RequestException as e:
        raise ToolError(f"搜索失败: {type(e).__name__}: {e}")
    blocks = re.findall(r'<li class="b_algo".*?</li>', r.text, re.S)
    out = []
    for i, b in enumerate(blocks[:max_results], 1):
        m = re.search(r'<h2[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        title = _clean_html(m.group(2)) if m else ""
        url = m.group(1) if m else ""
        p = re.search(r"<p[^>]*>(.*?)</p>", b, re.S)
        snip = _clean_html(p.group(1)) if p else ""
        out.append(f"[{i}] {title}\n{url}\n{snip}")
    return "\n\n".join(out) if out else "（没有搜索结果）"


# ---------------------------------------------------------------- TodoWrite
def _todo_write(inp: dict, ctx: ToolContext) -> str:
    todos = inp.get("todos")
    if not isinstance(todos, list):
        raise ToolError("todos 必须是数组")
    cleaned = []
    for t in todos:
        if not isinstance(t, dict):
            raise ToolError("每个 todo 必须是对象：{content, status, activeForm}")
        cleaned.append({
            "content": str(t.get("content") or ""),
            "status": str(t.get("status") or "pending"),
            "activeForm": str(t.get("activeForm") or ""),
        })
    ctx.state["todos"] = cleaned
    lines = [f"{i}. [{t['status']}] {t['content']}" for i, t in enumerate(cleaned, 1)]
    return f"已更新待办（{len(cleaned)} 项）：\n" + "\n".join(lines)


# ---------------------------------------------------------------- Task（占位）
def _task_placeholder(inp: dict, ctx: ToolContext) -> str:
    raise ToolError("Task 工具只能由引擎调度（未配置 options.agents）")


# ---------------------------------------------------------------- 注册表
TOOLS = {
    "Read": ToolDef(
        "Read",
        "读取文本文件，返回带行号的内容。改文件前先用它确认原文。可用 offset(起始行，从1开始) 与 limit 分页。",
        {"type": "object", "properties": {
            "file_path": {"type": "string", "description": "绝对路径或相对工作目录的路径"},
            "offset": {"type": "integer", "description": "起始行号，默认 1"},
            "limit": {"type": "integer", "description": "最多读多少行，默认 2000"},
        }, "required": ["file_path"]},
        _read, read_only=True),
    "Write": ToolDef(
        "Write",
        "把内容写到文件（覆盖已有文件，自动创建父目录）。需要改已有文件时优先用 Edit。",
        {"type": "object", "properties": {
            "file_path": {"type": "string"},
            "content": {"type": "string", "description": "完整文件内容"},
        }, "required": ["file_path", "content"]},
        _write, read_only=False),
    "Edit": ToolDef(
        "Edit",
        "精确替换：old_string 必须在文件中唯一出现（或传 replace_all=true）。先 Read 再 Edit。",
        {"type": "object", "properties": {
            "file_path": {"type": "string"},
            "old_string": {"type": "string"},
            "new_string": {"type": "string"},
            "replace_all": {"type": "boolean"},
        }, "required": ["file_path", "old_string", "new_string"]},
        _edit, read_only=False),
    "Bash": ToolDef(
        "Bash",
        "执行一条 shell 命令（Windows 用 PowerShell，其它系统用 bash），返回退出码与输出。用于跑测试、装依赖、看目录。",
        {"type": "object", "properties": {
            "command": {"type": "string"},
            "timeout": {"type": "integer", "description": "超时秒数，默认 120，最大 600"},
        }, "required": ["command"]},
        _bash, read_only=False),
    "Glob": ToolDef(
        "Glob",
        "按文件名通配符找文件，例如 \"**/*.py\"，结果按修改时间倒序。",
        {"type": "object", "properties": {
            "pattern": {"type": "string"},
            "path": {"type": "string", "description": "搜索根目录，默认当前工作目录"},
        }, "required": ["pattern"]},
        _glob_files, read_only=True),
    "Grep": ToolDef(
        "Grep",
        "用正则表达式搜文件内容。output_mode: files_with_matches(默认) | content | count。",
        {"type": "object", "properties": {
            "pattern": {"type": "string"},
            "path": {"type": "string"},
            "glob": {"type": "string", "description": "只搜匹配的文件名，例如 \"*.py\""},
            "output_mode": {"type": "string", "enum": ["files_with_matches", "content", "count"]},
            "-i": {"type": "boolean"},
            "-n": {"type": "boolean"},
            "head_limit": {"type": "integer"},
        }, "required": ["pattern"]},
        _grep, read_only=True),
    "WebFetch": ToolDef(
        "WebFetch",
        "抓取一个 http(s) 网页并返回去掉标签后的正文（最多约 8000 字符）。",
        {"type": "object", "properties": {
            "url": {"type": "string"},
            "max_chars": {"type": "integer"},
        }, "required": ["url"]},
        _web_fetch, read_only=True),
    "WebSearch": ToolDef(
        "WebSearch",
        "用必应搜索网页，返回标题/链接/摘要。查询词要具体。",
        {"type": "object", "properties": {
            "query": {"type": "string"},
            "max_results": {"type": "integer"},
        }, "required": ["query"]},
        _web_search, read_only=True),
    "TodoWrite": ToolDef(
        "TodoWrite",
        "维护当前任务的待办清单（覆盖式）。status 取 pending / in_progress / completed。",
        {"type": "object", "properties": {
            "todos": {"type": "array", "items": {"type": "object", "properties": {
                "content": {"type": "string"},
                "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                "activeForm": {"type": "string"},
            }, "required": ["content", "status"]}},
        }, "required": ["todos"]},
        _todo_write, read_only=True),
    "Task": ToolDef(
        "Task",
        "派一个子智能体去完成独立子任务，返回它的最终结论。subagent_type 取自 options.agents 里定义的名字。",
        {"type": "object", "properties": {
            "description": {"type": "string", "description": "简短描述（3-6 个词）"},
            "prompt": {"type": "string", "description": "交给子智能体的完整任务说明"},
            "subagent_type": {"type": "string", "description": "子智能体类型"},
        }, "required": ["description", "prompt"]},
        _task_placeholder, read_only=True),
}
BUILTIN_NAMES: List[str] = list(TOOLS.keys())


def _mcp_result_text(res: Any) -> str:
    if res is None:
        return "(无返回)"
    if isinstance(res, str):
        return res
    if isinstance(res, dict):
        content = res.get("content")
        if isinstance(content, list):
            parts = []
            for c in content:
                if isinstance(c, dict) and c.get("type") == "text":
                    parts.append(str(c.get("text", "")))
                elif isinstance(c, dict):
                    parts.append(json.dumps(c, ensure_ascii=False)[:500])
                else:
                    parts.append(str(c))
            return "\n".join(parts)
        if "error" in res and not content:
            raise ToolError(str(res["error"]))
        if "text" in res:
            return str(res["text"])
    try:
        return json.dumps(res, ensure_ascii=False)[:8000]
    except (TypeError, ValueError):
        return str(res)


def build_registry(options: Any) -> Dict[str, ToolDef]:
    """根据 options.tools / options.mcp_servers 组装本次可用的工具表。"""
    reg: Dict[str, ToolDef] = {}
    agents = getattr(options, "agents", None) or {}
    if options.tools is None:
        names = [n for n in BUILTIN_NAMES if n != "Task"]
        if agents:
            names.append("Task")
    else:
        names = [str(n) for n in options.tools]
    for n in names:
        if n in TOOLS:
            reg[n] = TOOLS[n]
    for server_key, server in (getattr(options, "mcp_servers", None) or {}).items():
        tools = getattr(server, "tools", None)
        if tools is None:
            continue
        for t in tools:
            full = f"mcp__{server_key}__{t.name}"
            fn = t.handler

            if _is_async(fn):
                async def handler(inp, ctx, _fn=fn):  # type: ignore[misc]
                    return _mcp_result_text(await _fn(inp))

                read_only = False
            else:
                def handler(inp, ctx, _fn=fn):  # type: ignore[misc]
                    return _mcp_result_text(_fn(inp))

                read_only = False
            reg[full] = ToolDef(full, t.description, t.input_schema, handler, read_only=read_only)
    return reg


def _is_async(fn) -> bool:
    import inspect
    return inspect.iscoroutinefunction(fn)