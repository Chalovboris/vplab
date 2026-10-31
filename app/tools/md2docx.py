# -*- coding: utf-8 -*-
"""Markdown → DOCX (python-docx). Поддержка заголовков, списков, таблиц, кода."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor


def add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    width = max(len(r) for r in rows)
    table = doc.add_table(rows=0, cols=width)
    table.style = "Light Grid Accent 1"
    for index, row in enumerate(rows):
        cells = table.add_row().cells
        for i in range(width):
            text = row[i] if i < len(row) else ""
            cells[i].text = re.sub(r"[*`]", "", text).strip()
            if index == 0:
                for run in cells[i].paragraphs[0].runs:
                    run.bold = True


def convert(md_path: Path, docx_path: Path, title: str) -> None:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Segoe UI"
    style.font.size = Pt(10.5)

    head = doc.add_heading(title, level=0)
    head.alignment = WD_ALIGN_PARAGRAPH.LEFT

    table_buf: list[list[str]] = []
    code_buf: list[str] = []
    in_code = False

    def flush_table() -> None:
        nonlocal table_buf
        if table_buf:
            add_table(doc, table_buf)
            doc.add_paragraph()
            table_buf = []

    def flush_code() -> None:
        nonlocal code_buf
        if code_buf:
            p = doc.add_paragraph()
            run = p.add_run("\n".join(code_buf))
            run.font.name = "Consolas"
            run.font.size = Pt(8.5)
            run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            code_buf = []

    for raw in lines:
        line = raw.rstrip()
        if line.startswith("```"):
            if in_code:
                flush_code()
                in_code = False
            else:
                flush_table()
                in_code = True
            continue
        if in_code:
            code_buf.append(line)
            continue
        if line.startswith("|") and line.count("|") >= 2:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            table_buf.append(cells)
            continue
        flush_table()
        if not line.strip():
            continue
        if line.startswith("#"):
            level = min(4, len(line) - len(line.lstrip("#")))
            doc.add_heading(line[level:].strip(), level=level)
        elif re.match(r"^\s*[-*]\s+", line):
            doc.add_paragraph(re.sub(r"[*`]", "", re.sub(r"^\s*[-*]\s+", "", line)), style="List Bullet")
        elif re.match(r"^\s*\d+\.\s+", line):
            doc.add_paragraph(re.sub(r"[*`]", "", re.sub(r"^\s*\d+\.\s+", "", line)), style="List Number")
        else:
            doc.add_paragraph(re.sub(r"[*`]", "", line))
    flush_table()
    flush_code()
    doc.save(str(docx_path))


def main() -> int:
    pairs = []
    for arg in sys.argv[1:]:
        src = Path(arg)
        if src.suffix.lower() != ".md":
            continue
        pairs.append((src, src.with_suffix(".docx"), src.stem))
    for src, dst, title in pairs:
        convert(src, dst, title)
        print(f"docx: {dst.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
