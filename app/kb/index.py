"""把一集的模型产物切进知识库，并登记题目和知识点。"""

from __future__ import annotations

from pathlib import Path

from app.courses import read_json
from app.kb import store
from app.learn.state import sync_course_learning
from app.llm.factory import embedding_model, get_openai_client


def _windows(segments: list[dict], size: float = 45) -> list[dict]:
    if not segments:
        return []
    start = float(segments[0]["start"])
    buf: list[str] = []
    rows = []
    for seg in segments:
        if float(seg["start"]) - start >= size and buf:
            rows.append({"t": start, "text": " ".join(buf).strip()})
            start = float(seg["start"])
            buf = [seg["text"]]
        else:
            buf.append(seg["text"])
    if buf:
        rows.append({"t": start, "text": " ".join(buf).strip()})
    return [row for row in rows if row["text"]]


def index_course(folder: Path) -> None:
    meta = read_json(folder / "meta.json", {})
    study = read_json(folder / "study.json", {})
    transcript = read_json(folder / "transcript.json", [])
    frames = (read_json(folder / "frames" / "index.json", {}) or {}).get("frames") or []
    bv = meta.get("bv") or folder.name
    title = study.get("title") or meta.get("title") or bv
    rows = []
    for item in study.get("manuscript") or []:
        rows.append(
            {
                "kind": "manuscript",
                "t": item.get("t") or 0,
                "title": item.get("heading") or title,
                "text": item.get("text") or "",
            }
        )
    for item in study.get("slides") or []:
        text = "\n".join([item.get("title") or "", *(item.get("bullets") or []), item.get("notes") or ""])
        rows.append({"kind": "slide", "t": item.get("t") or 0, "title": item.get("title") or title, "text": text})
    for item in study.get("quizzes") or []:
        text = "\n".join(
            [
                item.get("question") or "",
                "答案：" + (item.get("answer") or ""),
                item.get("explain") or "",
            ]
        )
        rows.append({"kind": "quiz", "t": item.get("t") or 0, "title": title, "text": text})
    for frame in frames:
        if frame.get("description"):
            rows.append(
                {
                    "kind": "frame",
                    "t": frame.get("t") or 0,
                    "title": title,
                    "text": frame["description"],
                }
            )
    for window in _windows(transcript):
        rows.append({"kind": "transcript", "t": window["t"], "title": title, "text": window["text"]})
    rows = [row for row in rows if row["text"].strip()]
    store.replace_model_chunks(bv, rows)
    sync_course_learning(bv, study)
    _embed(bv)


def _embed(bv: str) -> None:
    model = embedding_model()
    client = get_openai_client()
    if not model or client is None:
        return
    pending = store.missing_embeddings(bv)
    try:
        for start in range(0, len(pending), 32):
            batch = pending[start : start + 32]
            vectors = client.embed([item["text"][:2000] for item in batch], model)
            store.store_embeddings(list(zip((item["id"] for item in batch), vectors)))
    except Exception:
        return
