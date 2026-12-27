"""文件系统小工具：清理目录时容忍「文件被其他程序占用」(WinError 32)。"""
from __future__ import annotations

from pathlib import Path


def safe_rmtree(path) -> tuple[bool, str]:
    """尽力删除目录树。

    返回 (是否删干净, 说明)。当文件被其他程序占用（如 PyCharm 打开了其中的文件）
    时不抛异常，返回 False，调用方跳过清理继续即可。
    """
    p = Path(path)
    if not p.exists():
        return True, ""
    problems = []
    try:
        entries = sorted(p.rglob("*"), key=lambda x: len(x.parts), reverse=True)
    except OSError as e:
        entries = []
        problems.append(f"{p}: {e}")
    for child in entries:
        try:
            if child.is_dir():
                child.rmdir()
            else:
                child.unlink(missing_ok=True)
        except OSError as e:
            problems.append(f"{child}: {e}")
    try:
        p.rmdir()
    except OSError as e:
        problems.append(f"{p}: {e}")
    if p.exists():
        return False, (problems[0] if problems else "目录仍存在")[:240]
    return True, ""
