"""HTTP 接口。"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from app.config import load_settings, public_settings, save_settings
from app.courses import course_dir, list_courses, read_json
from app.export.pptx import build_pptx
from app.jobs import create_job, get_job, latest_job_for, list_jobs, set_progress, update_job
from app.kb import store, tutor
from app.learn.state import add_note, delete_note, due_reviews, grade_question, list_mastery, list_notes, list_questions
from app.llm.factory import get_llm
from app.pipeline.orchestrator import start_job
from app.pipeline.outline import normalize_outline
from app.util import is_http_url, safe_id

router = APIRouter()
if getattr(sys, "frozen", False):
    STATIC = Path(getattr(sys, "_MEIPASS")) / "app" / "web" / "static"
else:
    STATIC = Path(__file__).resolve().parent / "web" / "static"


class SettingsIn(BaseModel):
    provider: str | None = None
    cursor_api_key: str | None = None
    cursor_model: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_vision_model: str | None = None
    embedding_model: str | None = None
    asr_mode: str | None = None
    asr_model: str | None = None
    whisper_model: str | None = None
    cookies_browser: str | None = None
    public_base: str | None = None
    ui_language: str | None = None
    response_language: str | None = None


class JobIn(BaseModel):
    url: str
    cookies_browser: str | None = None


class ConfirmIn(BaseModel):
    outline: dict


class NoteIn(BaseModel):
    t: float = 0
    text: str
    quote: str = ""


class AnswerIn(BaseModel):
    answer: str


class SearchIn(BaseModel):
    query: str
    bv: str = ""


class SessionIn(BaseModel):
    scope: str = "course"
    bv: str = ""


class MessageIn(BaseModel):
    content: str = ""
    mode: str = "chat"
    t: float | None = None
    quote: dict | None = None


def _job_view(job_id: str) -> dict:
    job = get_job(job_id)
    if job.get("stage") == "awaiting_outline" and job.get("bv"):
        job["outline"] = read_json(course_dir(job["bv"]) / "outline.json", {})
    return job


def _public_study(study: dict) -> dict:
    data = json.loads(json.dumps(study))
    for quiz in data.get("quizzes") or []:
        quiz.pop("answer", None)
        quiz.pop("explain", None)
    return data


def _public_job(job: dict | None) -> dict | None:
    if not job:
        return None
    return {
        "id": job.get("id"),
        "stage": job.get("stage"),
        "message_key": job.get("message_key") or "",
        "message_args": job.get("message_args") or {},
        "message": job.get("message") or "",
        "progress": job.get("progress"),
        "error": job.get("error") or "",
        "calls_used": job.get("calls_used") or 0,
        "calls_remaining": job.get("calls_remaining") or 0,
    }


@router.get("/api/settings")
def read_settings():
    return public_settings()


@router.post("/api/settings")
def write_settings(body: SettingsIn):
    save_settings(body.model_dump())
    return public_settings()


@router.get("/api/courses")
def courses():
    return list_courses()


@router.get("/api/courses/{bv}")
def course_detail(bv: str):
    bv = safe_id(bv)
    folder = course_dir(bv)
    meta = read_json(folder / "meta.json") or {}
    study = read_json(folder / "study.json")
    if not meta and not study:
        raise HTTPException(404, "error.not_ready")
    video = folder / "video.mp4"
    ready = bool(study)
    return {
        "bv": meta.get("bv") or bv,
        "title": (study or {}).get("title") or meta.get("title") or bv,
        "duration": meta.get("duration") or 0,
        "summary": (study or {}).get("summary") or "",
        "ready": ready,
        "video_url": f"/media/{bv}/video" if video.is_file() else "",
        "study": _public_study(study) if study else None,
        "mastery": list_mastery(bv) if ready else [],
        "job": None if ready else _public_job(latest_job_for(bv)),
    }


@router.get("/api/courses/{bv}/transcript")
def transcript(bv: str):
    data = read_json(course_dir(safe_id(bv)) / "transcript.json", [])
    return data or []


@router.get("/api/courses/{bv}/notes")
def notes(bv: str):
    return list_notes(safe_id(bv))


@router.post("/api/courses/{bv}/notes")
def create_note(bv: str, body: NoteIn):
    if not body.text.strip():
        raise HTTPException(400, "笔记不能是空的")
    return add_note(safe_id(bv), body.t, body.text.strip(), body.quote.strip())


@router.delete("/api/notes/{note_id}")
def remove_note(note_id: int):
    delete_note(note_id)
    return {"ok": True}


@router.get("/api/courses/{bv}/questions")
def questions(bv: str):
    return list_questions(safe_id(bv))


@router.get("/api/courses/{bv}/mastery")
def mastery(bv: str):
    return list_mastery(safe_id(bv))


@router.post("/api/questions/{question_id}/answer")
def answer_question(question_id: int, body: AnswerIn):
    try:
        llm = get_llm("text")
    except Exception:
        llm = None
    try:
        return grade_question(question_id, body.answer, llm)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/api/review/due")
def review_due():
    return due_reviews()


@router.get("/api/courses/{bv}/export.pptx")
def export_pptx(bv: str):
    bv = safe_id(bv)
    folder = course_dir(bv)
    study = read_json(folder / "study.json")
    if not study:
        raise HTTPException(404, "还没有可以导出的幻灯片")
    dest = folder / "export.pptx"
    base = load_settings()["public_base"]
    build_pptx(study, bv, base, dest)
    filename = f"{study.get('title') or bv}.pptx"
    return FileResponse(
        dest,
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )


@router.get("/media/{bv}/video")
def video(bv: str):
    path = course_dir(safe_id(bv)) / "video.mp4"
    if not path.exists():
        raise HTTPException(404, "error.not_found_video")
    return FileResponse(path, media_type="video/mp4")


@router.get("/api/jobs")
def jobs():
    return list_jobs()


@router.post("/api/jobs")
def new_job(body: JobIn):
    if not is_http_url(body.url):
        raise HTTPException(400, "error.need_url")
    cookies = body.cookies_browser
    if cookies is None:
        cookies = load_settings()["cookies_browser"]
    job = create_job(body.url.strip(), cookies or "")
    start_job(job["id"])
    return job


@router.post("/api/uploads")
async def upload_video(file: UploadFile = File(...), cookies_browser: str = Form("")):
    name = Path(file.filename or "video.mp4").name
    ext = Path(name).suffix.lower()
    if ext not in {".mp4", ".mkv", ".webm", ".mov"}:
        raise HTTPException(400, "error.bad_file")
    course_id = "up_" + uuid.uuid4().hex[:10]
    folder = course_dir(course_id)
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / f"source{ext}"
    with raw.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            out.write(chunk)
    if raw.stat().st_size < 1024:
        raw.unlink(missing_ok=True)
        raise HTTPException(400, "error.bad_file")
    target = folder / "video.mp4"
    if ext == ".mp4":
        raw.replace(target)
    else:
        if not shutil.which("ffmpeg"):
            raise HTTPException(400, "error.need_ffmpeg")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw), "-c", "copy", str(target)],
            check=True,
            capture_output=True,
            timeout=600,
        )
        raw.unlink(missing_ok=True)
    from app.pipeline.frames import _duration

    duration = _duration(target, {})
    from app.courses import write_json

    write_json(
        folder / "meta.json",
        {"bv": course_id, "title": Path(name).stem or course_id, "duration": duration, "url": f"upload://{name}", "chapters": []},
    )
    cookies = cookies_browser or load_settings()["cookies_browser"]
    job = create_job(f"upload://{name}", cookies or "")
    update_job(job["id"], bv=course_id)
    start_job(job["id"])
    return get_job(job["id"])


@router.get("/api/health")
def health():
    return {"name": "DeepLecture", "ffmpeg": bool(shutil.which("ffmpeg"))}


@router.get("/api/jobs/{job_id}")
def job_detail(job_id: str):
    try:
        return _job_view(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, "任务不存在") from exc


@router.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str):
    async def stream():
        last = ""
        while True:
            try:
                payload = json.dumps(_job_view(job_id), ensure_ascii=False)
            except FileNotFoundError:
                yield "data: {\"error\":\"任务不存在\"}\n\n"
                return
            if payload != last:
                yield f"data: {payload}\n\n"
                last = payload
            stage = json.loads(payload).get("stage")
            if stage in {"done", "error", "awaiting_outline"}:
                return
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/api/jobs/{job_id}/confirm")
def confirm_outline(job_id: str, body: ConfirmIn):
    try:
        job = get_job(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, "任务不存在") from exc
    if job.get("stage") != "awaiting_outline":
        raise HTTPException(400, "这个任务现在不用确认大纲")
    outline = normalize_outline(body.outline)
    write_path = course_dir(job["bv"]) / "outline.json"
    write_path.write_text(json.dumps(outline, ensure_ascii=False, indent=2), encoding="utf-8")
    set_progress(job_id, "status.confirm_continue", confirmed=True, stage="synthesize")
    start_job(job_id)
    return _job_view(job_id)


@router.post("/api/kb/search")
def kb_search(body: SearchIn):
    vector = None
    from app.llm.factory import embedding_model, get_openai_client

    model = embedding_model()
    client = get_openai_client()
    if model and client is not None and body.query.strip():
        try:
            vector = client.embed([body.query.strip()], model)[0]
        except Exception:
            vector = None
    hits = store.search(body.query, bv=body.bv or None, limit=8, query_vector=vector)
    return [
        {"bv": hit["bv"], "t": hit["t"], "kind": hit["kind"], "title": hit["title"], "text": hit["text"][:240]}
        for hit in hits
    ]


@router.post("/api/tutor/sessions")
def open_session(body: SessionIn):
    scope = "all" if body.scope == "all" else "course"
    bv = safe_id(body.bv) if scope == "course" and body.bv else ""
    if scope == "course" and not bv:
        raise HTTPException(400, "请选择一门课")
    return tutor.create_session(scope, bv)


@router.get("/api/tutor/sessions/{session_id}")
def read_session(session_id: str):
    try:
        return tutor.get_session(session_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, "对话不存在") from exc


@router.post("/api/tutor/sessions/{session_id}/messages")
def post_message(session_id: str, body: MessageIn):
    if body.mode not in {"chat", "explain", "quiz"}:
        raise HTTPException(400, "不认识的对话方式")
    try:
        llm = get_llm("text")
        return tutor.send_message(session_id, body.content, llm, body.mode, body.t, body.quote)
    except FileNotFoundError as exc:
        raise HTTPException(404, "对话不存在") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/")
def home_page():
    return FileResponse(STATIC / "index.html", headers=_NO_STORE)


@router.get("/study/{bv}")
def study_page(bv: str):
    safe_id(bv)
    return FileResponse(STATIC / "study.html", headers=_NO_STORE)


@router.get("/kb")
def kb_page():
    return FileResponse(STATIC / "kb.html", headers=_NO_STORE)
