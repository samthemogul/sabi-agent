"""Turn agent-written content into files Google Drive converts to native Docs / Sheets / Slides.

The agent writes the content (Markdown, table rows, slide outline); these builders only format.
"""

from __future__ import annotations

import csv
import html
import io
from typing import Any

import markdown as md
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

BRAND = RGBColor(0x0F, 0x7A, 0x4A)


def doc_html(title: str, content_markdown: str) -> bytes:
    """Markdown → HTML. Drive's HTML import keeps headings, lists, bold/italic, links and tables."""
    body = md.markdown(content_markdown, extensions=["tables", "sane_lists", "nl2br"], output_format="html")
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
 body {{ font-family: Arial, sans-serif; font-size: 11pt; line-height: 1.4; }}
 h1 {{ color: #0f7a4a; font-size: 20pt; }} h2 {{ color: #0f7a4a; font-size: 15pt; }} h3 {{ font-size: 12.5pt; }}
 table {{ border-collapse: collapse; }} th, td {{ border: 1px solid #c8c8c8; padding: 4pt 8pt; }}
 th {{ background: #e8f5ee; }}
</style></head><body>{'' if content_markdown.lstrip().startswith('# ') else f'<h1>{html.escape(title)}</h1>'}{body}</body></html>"""
    return page.encode("utf-8")


def sheet_csv(columns: list[str], rows: list[list[Any]]) -> bytes:
    """Rows are padded/truncated to the header width. Formula-like cells are neutralised (CSV injection)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([_safe_cell(c) for c in columns])
    n = len(columns)
    for row in rows:
        cells = list(row)[:n] + [""] * max(0, n - len(row))
        w.writerow([_safe_cell(c) for c in cells])
    return buf.getvalue().encode("utf-8")


def _safe_cell(v: Any) -> Any:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    s = "" if v is None else str(v)
    # The agent writes these cells from conversation text; never let text become a live formula.
    if s[:1] in ("=", "+", "@") or (s[:1] == "-" and not _is_number(s)):
        return "'" + s
    return s


def _is_number(s: str) -> bool:
    try:
        float(s.replace(",", ""))
        return True
    except ValueError:
        return False


def slides_pptx(title: str, slides: list[dict[str, Any]], subtitle: str | None = None) -> bytes:
    """Title slide + one 'Title and Content' slide per entry; speaker notes if given."""
    prs = Presentation()
    first = prs.slides.add_slide(prs.slide_layouts[0])
    first.shapes.title.text = title
    _colour_title(first)
    if subtitle and len(first.placeholders) > 1:
        first.placeholders[1].text = subtitle

    for s in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = str(s.get("title", ""))[:200]
        _colour_title(slide)
        body = slide.placeholders[1].text_frame
        bullets = [str(b) for b in (s.get("bullets") or [])][:10]
        body.text = bullets[0] if bullets else ""
        for b in bullets[1:]:
            p = body.add_paragraph()
            p.text = b
        for p in body.paragraphs:
            for r in p.runs:
                r.font.size = Pt(20 if len(bullets) <= 5 else 16)
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(s["notes"])[:3000]

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _colour_title(slide) -> None:
    for p in slide.shapes.title.text_frame.paragraphs:
        for r in p.runs:
            r.font.color.rgb = BRAND
            r.font.bold = True
