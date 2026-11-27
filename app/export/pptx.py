"""导出带时间码的 16:9 PPTX，备注里的链接回到学习页。"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt

from app.util import fmt_time


def build_pptx(study: dict, bv: str, public_base: str, dest: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    title = study.get("title") or bv
    _title_slide(prs, blank, title, study.get("summary") or "")
    for slide in study.get("slides") or []:
        _content_slide(prs, blank, slide, bv, public_base)
    if len(prs.slides) == 1:
        _content_slide(
            prs,
            blank,
            {"title": title, "bullets": ["这一集还没有生成幻灯片正文"], "notes": "", "t": 0},
            bv,
            public_base,
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    prs.save(dest)
    return dest


def _title_slide(prs, layout, title: str, summary: str) -> None:
    slide = prs.slides.add_slide(layout)
    box = slide.shapes.add_textbox(Inches(0.8), Inches(2.4), Inches(11.5), Inches(1.4))
    run = box.text_frame.paragraphs[0].add_run()
    run.text = title
    run.font.size = Pt(36)
    run.font.name = "PingFang SC"
    if summary:
        sub = slide.shapes.add_textbox(Inches(0.8), Inches(4.1), Inches(11.5), Inches(1.5))
        sub_run = sub.text_frame.paragraphs[0].add_run()
        sub_run.text = summary
        sub_run.font.size = Pt(18)
        sub_run.font.name = "PingFang SC"


def _content_slide(prs, layout, item: dict, bv: str, public_base: str) -> None:
    slide = prs.slides.add_slide(layout)
    t = float(item.get("t") or 0)
    stamp = fmt_time(t)
    link = f"{public_base.rstrip('/')}/study/{bv}?t={int(t)}"
    title_box = slide.shapes.add_textbox(Inches(0.7), Inches(0.4), Inches(10.5), Inches(0.9))
    title_run = title_box.text_frame.paragraphs[0].add_run()
    title_run.text = item.get("title") or "未命名"
    title_run.font.size = Pt(28)
    title_run.font.name = "PingFang SC"
    time_box = slide.shapes.add_textbox(Inches(11.2), Inches(0.45), Inches(1.6), Inches(0.5))
    time_run = time_box.text_frame.paragraphs[0].add_run()
    time_run.text = stamp
    time_run.font.size = Pt(16)
    time_run.hyperlink.address = link
    body = slide.shapes.add_textbox(Inches(0.8), Inches(1.6), Inches(11.6), Inches(5))
    frame = body.text_frame
    frame.word_wrap = True
    bullets = item.get("bullets") or ["（这一页没有要点）"]
    for index, bullet in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = bullet
        run.font.size = Pt(20)
        run.font.name = "PingFang SC"
    notes = slide.notes_slide.notes_text_frame
    notes.text = f"{item.get('notes') or ''}\n定位 {stamp}\n{link}"
