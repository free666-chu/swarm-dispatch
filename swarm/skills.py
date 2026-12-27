"""本机 Skill 库：发现 DSH 已安装的 skill，并物化成 swarms 的 skills_dir。

swarms 框架自带 skills_dir 机制：Agent(skills_dir=...) 会在每次 run 前把
SKILL.md 的内容拼进 prompt。这里负责把界面上勾选的 skill 写成那个目录结构。
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional


def dsh_home() -> Path:
    return Path(os.getenv("DSH_HOME") or (Path.home() / ".dsh"))


def _parse_frontmatter(text: str):
    """解析 `---` 包裹的 YAML frontmatter，返回 (dict, body)。"""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    fm_text, body = parts[1], parts[2]
    data: Dict[str, object] = {}
    for line in fm_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if val.startswith("[") and val.endswith("]"):
            items = [x.strip().strip('"').strip("'") for x in val[1:-1].split(",")]
            data[key] = [x for x in items if x]
        elif val.lower() in ("true", "false"):
            data[key] = val.lower() == "true"
        else:
            data[key] = val.strip('"').strip("'")
    return data, body


def _skill_roots():
    home = dsh_home()
    return [
        ("redteam", home / "plugins" / "dsh-redteam-mode" / "skills"),
        ("pentester", home / "dsh-pentester" / "skills"),
        ("pentester", home / "profiles" / "desktop" / "node_modules" / "dsh-pentester" / "skills"),
    ]


def discover_skills() -> List[Dict[str, object]]:
    """扫描本机已安装的 skill，返回元数据列表（按名字去重）。"""
    seen = set()
    out: List[Dict[str, object]] = []
    for source, root in _skill_roots():
        if not root.exists():
            continue
        candidates: List[Path] = []
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name)
        except Exception:
            continue
        for entry in entries:
            if entry.is_dir():
                f = entry / "SKILL.md"
                if f.exists():
                    candidates.append(f)
            elif entry.is_file() and entry.suffix.lower() == ".md":
                candidates.append(entry)
        for path in candidates:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            fm, _body = _parse_frontmatter(text)
            name = str(fm.get("name") or (path.parent.name if path.name == "SKILL.md" else path.stem))
            if not name or name in seen:
                continue
            seen.add(name)
            tags = fm.get("tags")
            out.append({
                "name": name,
                "description": str(fm.get("description") or ""),
                "whenToUse": str(fm.get("whenToUse") or ""),
                "category": str(fm.get("category") or ""),
                "role": str(fm.get("role") or ""),
                "tags": tags if isinstance(tags, list) else [],
                "source": source,
                "path": str(path),
            })
    return out


def read_skill(name: str) -> Optional[str]:
    for s in discover_skills():
        if s["name"] == name:
            try:
                return Path(str(s["path"])).read_text(encoding="utf-8", errors="replace")
            except Exception:
                return None
    return None


def _slug(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name).strip("_") or "skill"


def materialize(selected: List[str], dest: Path) -> List[str]:
    """把勾选的 skill 写成 <dest>/<slug>/SKILL.md（swarms skills_dir 结构）。"""
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    catalog = {str(s["name"]): s for s in discover_skills()}
    made: List[str] = []
    for name in selected:
        info = catalog.get(name)
        if not info:
            continue
        try:
            text = Path(str(info["path"])).read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if not text.startswith("---"):
            fm = f"---\nname: {name}\ndescription: {str(info.get('description') or '')}\n---\n\n"
            text = fm + text
        d = dest / _slug(name)
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(text, encoding="utf-8")
        made.append(name)
    return made
