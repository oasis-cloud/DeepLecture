"""先出章节、幻灯片提纲和知识点。超过 15 分钟留给用户确认。"""

from __future__ import annotations

import math
from pathlib import Path

from app.courses import read_json, write_json
from app.i18n import reply_line
from app.llm.jsoncall import complete_json

CONFIRM_AFTER = 15 * 60


def needs_confirm(duration: float) -> bool:
    return float(duration or 0) > CONFIRM_AFTER or not duration


def estimate_remaining(outline: dict, duration: float) -> int:
    chapters = outline.get("chapters") or []
    count = max(len(chapters), math.ceil((duration or 600) / 600), 1)
    return count + (1 if count > 1 else 0)


def normalize_outline(data: dict) -> dict:
    chapters = []
    for i, chapter in enumerate(data.get("chapters") or [], start=1):
        chapters.append(
            {
                "t": float(chapter.get("t") or 0),
                "title": chapter.get("title") or f"章节{i}",
                "summary": chapter.get("summary") or "",
            }
        )
    points = []
    for i, point in enumerate(data.get("knowledge_points") or [], start=1):
        points.append(
            {
                "id": point.get("id") or f"kp-{i}",
                "title": point.get("title") or f"知识点{i}",
                "t": float(point.get("t") or 0),
                "summary": point.get("summary") or "",
            }
        )
    slides = []
    for i, slide in enumerate(data.get("slides") or [], start=1):
        slides.append(
            {
                "t": float(slide.get("t") or 0),
                "title": slide.get("title") or f"幻灯片{i}",
                "brief": slide.get("brief") or "",
            }
        )
    if not chapters:
        chapters = [{"t": 0, "title": "本课", "summary": ""}]
    if not points:
        points = [
            {"id": f"kp-{i}", "title": chapter["title"], "t": chapter["t"], "summary": chapter["summary"]}
            for i, chapter in enumerate(chapters, start=1)
        ]
    if not slides:
        slides = [{"t": point["t"], "title": point["title"], "brief": point["summary"]} for point in points]
    return {"chapters": chapters, "slides": slides, "knowledge_points": points}


def fallback_outline(meta: dict) -> dict:
    chapters = meta.get("chapters") or [{"t": 0, "title": meta.get("title") or "本课", "summary": ""}]
    return normalize_outline({"chapters": chapters, "slides": [], "knowledge_points": []})


def _condensed(segments: list[dict]) -> str:
    if not segments:
        return "（没有转写）"
    blocks = []
    start = segments[0]["start"]
    buf = []
    for seg in segments:
        if seg["start"] - start >= 120 and buf:
            blocks.append(f"[{int(start)}s] " + " ".join(buf)[:400])
            start = seg["start"]
            buf = [seg["text"]]
        else:
            buf.append(seg["text"])
    if buf:
        blocks.append(f"[{int(start)}s] " + " ".join(buf)[:400])
    return "\n".join(blocks[:40])


def run_outline(folder: Path, llm, on_call=None) -> dict:
    path = folder / "outline.json"
    existing = read_json(path)
    if existing:
        return existing
    meta = read_json(folder / "meta.json", {})
    transcript = read_json(folder / "transcript.json", [])
    frames = (read_json(folder / "frames" / "index.json", {}) or {}).get("frames") or []
    frame_text = "\n".join(
        f"[{int(frame['t'])}s] {frame.get('description') or ''}" for frame in frames if frame.get("description")
    )[:6000]
    try:
        data = complete_json(
            llm,
            [
                {
                    "role": "system",
                    "content": "你在整理一门课的大纲。只依据给定材料输出 JSON。" + reply_line(),
                },
                {
                    "role": "user",
                    "content": (
                        "请输出 JSON 对象，包含 chapters、slides、knowledge_points。\n"
                        "chapters: [{t, title, summary}]，t 是秒。\n"
                        "slides: [{t, title, brief}]，约每 2 到 4 分钟一页。\n"
                        "knowledge_points: [{id, title, t, summary}]，id 用 kp-1 这样的形式。\n"
                        f"标题：{meta.get('title')}\n时长秒：{meta.get('duration')}\n"
                        f"已有章节：{meta.get('chapters') or []}\n\n转写摘录：\n{_condensed(transcript)}\n\n画面：\n{frame_text}"
                    ),
                },
            ],
        )
        outline = normalize_outline(data if isinstance(data, dict) else {})
        if on_call:
            on_call(1)
    except Exception:
        outline = fallback_outline(meta)
    write_json(path, outline)
    return outline
