"""按已确认大纲分段生成文稿、幻灯片和练习，再合并。"""

from __future__ import annotations

from pathlib import Path

from app.courses import read_json, write_json
from app.i18n import reply_line
from app.llm.jsoncall import complete_json
from app.util import fmt_time


def _window_text(segments: list[dict], start: float, end: float) -> str:
    lines = [seg["text"] for seg in segments if seg["end"] > start and seg["start"] < end]
    return " ".join(lines)[:6000]


def _frame_text(frames: list[dict], start: float, end: float) -> str:
    lines = [
        f"[{int(frame['t'])}s] {frame.get('description') or ''}"
        for frame in frames
        if start <= frame["t"] < end and frame.get("description")
    ]
    return "\n".join(lines)[:3000]


def _ranges(outline: dict, duration: float) -> list[tuple[float, float]]:
    marks = sorted({float(ch.get("t") or 0) for ch in outline.get("chapters") or []})
    if not marks:
        marks = [0.0]
    if marks[0] > 0:
        marks.insert(0, 0.0)
    end_time = float(duration or 0) or (marks[-1] + 600)
    ranges = []
    for index, start in enumerate(marks):
        stop = marks[index + 1] if index + 1 < len(marks) else end_time
        if stop <= start:
            stop = start + 600
        if stop - start > 12 * 60:
            cursor = start
            while cursor < stop:
                ranges.append((cursor, min(cursor + 10 * 60, stop)))
                cursor += 10 * 60
        else:
            ranges.append((start, stop))
    return ranges or [(0.0, end_time or 600)]


def _points_in(outline: dict, start: float, end: float) -> list[dict]:
    points = outline.get("knowledge_points") or []
    chosen = [point for point in points if start <= float(point.get("t") or 0) < end]
    return chosen or points[:3]


def _generate_span(llm, meta, outline, transcript, frames, start, end) -> dict:
    points = _points_in(outline, start, end)
    slides = [
        slide
        for slide in outline.get("slides") or []
        if start <= float(slide.get("t") or 0) < end
    ]
    data = complete_json(
        llm,
        [
            {
                "role": "system",
                "content": "你在写课程学习材料。只依据材料输出 JSON。不要编造老师没讲过的内容。" + reply_line(),
            },
            {
                "role": "user",
                "content": (
                    "输出 JSON：{manuscript:[{t,heading,text,point_id}],"
                    "slides:[{t,title,bullets,notes,point_id}],"
                    "quizzes:[{t,type,question,options,answer,explain,point_id}]}。\n"
                    "type 只能是 single 或 short。single 要有 4 个 options。\n"
                    "幻灯片按知识点分页。这一段出 1 到 3 道题。point_id 必须来自给定知识点。\n"
                    f"时间范围：{int(start)} 到 {int(end)} 秒。\n"
                    f"知识点：{points}\n提纲幻灯片：{slides}\n"
                    f"转写：\n{_window_text(transcript, start, end)}\n"
                    f"画面：\n{_frame_text(frames, start, end)}"
                ),
            },
        ],
    )
    if not isinstance(data, dict):
        return {"manuscript": [], "slides": [], "quizzes": []}
    return data


def _fallback_span(transcript, outline, start, end) -> dict:
    points = _points_in(outline, start, end)
    point = points[0]
    text = _window_text(transcript, start, end)[:800] or point.get("summary") or point["title"]
    return {
        "manuscript": [{"t": start, "heading": point["title"], "text": text, "point_id": point["id"]}],
        "slides": [
            {
                "t": start,
                "title": point["title"],
                "bullets": [point.get("summary") or point["title"]],
                "notes": text[:300],
                "point_id": point["id"],
            }
        ],
        "quizzes": [],
    }


def _clean_items(items: list, kind: str) -> list[dict]:
    cleaned = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        row = {
            "t": float(item.get("t") or 0),
            "point_id": item.get("point_id") or "",
        }
        if kind == "manuscript":
            row["heading"] = item.get("heading") or ""
            row["text"] = item.get("text") or ""
            if not row["text"]:
                continue
        elif kind == "slides":
            row["title"] = item.get("title") or "未命名"
            bullets = item.get("bullets") or []
            row["bullets"] = [str(b) for b in bullets][:6]
            row["notes"] = item.get("notes") or ""
        else:
            qtype = item.get("type") if item.get("type") in {"single", "short"} else "short"
            row["type"] = qtype
            row["question"] = item.get("question") or ""
            row["options"] = [str(o) for o in (item.get("options") or [])]
            row["answer"] = str(item.get("answer") or "")
            row["explain"] = item.get("explain") or ""
            if not row["question"] or not row["answer"]:
                continue
        cleaned.append(row)
    return cleaned


def run_synthesize(folder: Path, llm, on_call=None, on_status=None) -> dict:
    existing = read_json(folder / "study.json")
    if existing:
        return existing
    meta = read_json(folder / "meta.json", {})
    outline = read_json(folder / "outline.json", {})
    transcript = read_json(folder / "transcript.json", [])
    frames = (read_json(folder / "frames" / "index.json", {}) or {}).get("frames") or []
    manuscript, slides, quizzes = [], [], []
    ranges = _ranges(outline, float(meta.get("duration") or 0))
    total = len(ranges) or 1
    model_parts = 0
    for index, (start, end) in enumerate(ranges, start=1):
        part_path = folder / "study_parts" / f"{index:03d}.json"
        saved = read_json(part_path)
        if saved:
            piece = saved
            model_parts += 1
            if on_status:
                on_status("status.reuse_part", {"index": index, "total": len(ranges)}, 100 * index / total)
        else:
            if on_status:
                on_status(
                    "status.write_part",
                    {"start": fmt_time(start), "end": fmt_time(end), "index": index, "total": len(ranges)},
                    100 * (index - 1) / total,
                )
            try:
                raw = _generate_span(llm, meta, outline, transcript, frames, start, end)
                piece = {
                    "manuscript": _clean_items(raw.get("manuscript"), "manuscript"),
                    "slides": _clean_items(raw.get("slides"), "slides"),
                    "quizzes": _clean_items(raw.get("quizzes"), "quizzes"),
                }
                write_json(part_path, piece)
                model_parts += 1
                if on_call:
                    on_call(1)
            except Exception:
                raw = _fallback_span(transcript, outline, start, end)
                piece = {
                    "manuscript": _clean_items(raw.get("manuscript"), "manuscript"),
                    "slides": _clean_items(raw.get("slides"), "slides"),
                    "quizzes": _clean_items(raw.get("quizzes"), "quizzes"),
                }
        manuscript.extend(piece.get("manuscript") or [])
        slides.extend(piece.get("slides") or [])
        quizzes.extend(piece.get("quizzes") or [])
    if not manuscript:
        manuscript = _fallback_span(transcript, outline, 0, float(meta.get("duration") or 600))["manuscript"]
    study = {
        "title": meta.get("title") or folder.name,
        "summary": "",
        "knowledge_points": outline.get("knowledge_points") or [],
        "manuscript": manuscript,
        "slides": slides,
        "quizzes": quizzes,
    }
    merge_path = folder / "study_parts" / "merge.json"
    if model_parts > 1:
        merged = read_json(merge_path)
        if not isinstance(merged, dict):
            if on_status:
                on_status("status.merge", {}, 95)
            try:
                merged = complete_json(
                    llm,
                    [
                        {
                            "role": "user",
                            "content": (
                                "下面是分段学习材料。请去重并写一段 summary，保留原有 t 和 point_id。"
                                "输出完整 JSON，键为 summary、manuscript、slides、quizzes、knowledge_points。\n"
                                + str(study)[:12000]
                            ),
                        }
                    ],
                )
                if isinstance(merged, dict):
                    write_json(merge_path, merged)
                    if on_call:
                        on_call(1)
            except Exception:
                merged = None
        if isinstance(merged, dict):
            study["summary"] = merged.get("summary") or ""
            if merged.get("manuscript"):
                study["manuscript"] = _clean_items(merged["manuscript"], "manuscript")
            if merged.get("slides"):
                study["slides"] = _clean_items(merged["slides"], "slides")
            if merged.get("quizzes"):
                study["quizzes"] = _clean_items(merged["quizzes"], "quizzes")
    if not study["summary"]:
        headings = [item.get("heading") or item.get("text", "")[:20] for item in study["manuscript"][:4]]
        study["summary"] = "、".join(h for h in headings if h)
    write_json(folder / "study.json", study)
    return study
