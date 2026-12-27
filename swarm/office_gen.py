# -*- coding: utf-8 -*-
"""Office / 图片产出生成器：由 tools.py 用本机 Python 调用。

用法: python office_gen.py <pptx|xlsx|image> <spec.json> <out>
依赖 python-pptx / openpyxl / Pillow（本机 DSH 运行时自带）。
"""
from __future__ import annotations

import json
import os
import sys


def cmd_pptx(spec: dict, out: str) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    title = str(spec.get("title") or "演示文稿")
    subtitle = str(spec.get("subtitle") or "")
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = title
    try:
        s.placeholders[1].text = subtitle
    except Exception:
        pass
    for sec in spec.get("slides") or []:
        if not isinstance(sec, dict):
            continue
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = str(sec.get("title") or "")
        body = s.placeholders[1].text_frame
        bullets = sec.get("bullets")
        if bullets is None:
            bullets = [sec.get("content")] if sec.get("content") else []
        if isinstance(bullets, str):
            bullets = [bullets]
        bullets = [str(b) for b in bullets]
        if bullets:
            body.text = bullets[0]
            for b in bullets[1:]:
                p = body.add_paragraph()
                p.text = b
        else:
            body.text = ""
        try:
            body.paragraphs[0].font.size = Pt(16)
        except Exception:
            pass
    prs.save(out)


def cmd_xlsx(spec: dict, out: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    sheets = spec.get("sheets") or [{"name": "Sheet1", "rows": []}]
    first = True
    for sh in sheets:
        if not isinstance(sh, dict):
            continue
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = str(sh.get("name") or "Sheet")[:31]
        rows = sh.get("rows") or []
        for r in rows:
            if isinstance(r, (list, tuple)):
                ws.append([str(x) if x is not None else "" for x in r])
            else:
                ws.append([str(r)])
        if rows:
            for cell in ws[1]:
                cell.font = Font(bold=True)
    wb.save(out)


def _font(size: int):
    from PIL import ImageFont

    for fp in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def cmd_image(spec: dict, out: str) -> None:
    from PIL import Image, ImageDraw

    W, H = 1280, 760
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)
    title = str(spec.get("title") or "")
    draw.text((48, 30), title, fill=(25, 30, 40), font=_font(40))
    bars = [b for b in (spec.get("bars") or []) if isinstance(b, dict)]
    if bars:
        left, right, top, bottom = 90, W - 60, 140, H - 110
        try:
            maxv = max(float(b.get("value", 0) or 0) for b in bars) or 1.0
        except Exception:
            maxv = 1.0
        n = len(bars)
        bw = int((right - left) / max(n, 1) * 0.6)
        gap = int((right - left) / max(n, 1))
        for i, b in enumerate(bars):
            try:
                v = float(b.get("value", 0) or 0)
            except Exception:
                v = 0.0
            h = int((bottom - top) * v / maxv)
            x = left + i * gap + (gap - bw) // 2
            y = bottom - h
            draw.rectangle([x, y, x + bw, bottom], fill=(74, 108, 247))
            label = str(b.get("label", ""))
            draw.text((x, bottom + 12), label, fill=(60, 60, 60), font=_font(22))
            draw.text((x, y - 30), str(b.get("value", "")), fill=(60, 60, 60), font=_font(22))
        draw.line([(left - 10, bottom), (right + 10, bottom)], fill=(120, 120, 120), width=2)
    else:
        y = 130
        for line in (spec.get("lines") or []):
            draw.text((60, y), str(line), fill=(50, 55, 65), font=_font(26))
            y += 46
            if y > H - 40:
                break
    img.save(out)


def main() -> None:
    kind, spec_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
    spec = json.loads(open(spec_path, "r", encoding="utf-8").read())
    if kind == "pptx":
        cmd_pptx(spec, out)
    elif kind == "xlsx":
        cmd_xlsx(spec, out)
    elif kind == "image":
        cmd_image(spec, out)
    else:
        raise SystemExit(f"unknown kind {kind}")


if __name__ == "__main__":
    main()
