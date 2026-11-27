"""按阶段跑完一集，长视频在大纲处停下。"""

from __future__ import annotations

import threading

from app.config import data_dir
from app.courses import course_dir, find_cached_course, read_json
from app.jobs import bump_calls, get_job, list_jobs, set_progress, update_job
from app.kb.index import index_course
from app.llm.factory import get_llm
from app.pipeline.asr import run_asr
from app.pipeline.download import run_download
from app.pipeline.frames import run_frames
from app.pipeline.outline import estimate_remaining, needs_confirm, run_outline
from app.pipeline.synthesize import run_synthesize
from app.pipeline.vision import run_vision
from app.util import extract_bv, safe_id

_running: set[str] = set()
_guard = threading.Lock()
_course_locks: dict[str, threading.Lock] = {}


def _course_lock(key: str) -> threading.Lock:
    with _guard:
        return _course_locks.setdefault(key, threading.Lock())


def resume_interrupted() -> None:
    for job in list_jobs(100):
        if job.get("stage") in {"done", "error", "awaiting_outline"}:
            continue
        start_job(job["id"])


def start_job(job_id: str) -> None:
    with _guard:
        if job_id in _running:
            return
        _running.add(job_id)

    def wrap():
        try:
            execute(job_id)
        finally:
            with _guard:
                _running.discard(job_id)

    threading.Thread(target=wrap, daemon=True).start()


def execute(job_id: str) -> None:
    try:
        job = get_job(job_id)
        key = extract_bv(job.get("url") or "") or job.get("bv") or job_id
        with _course_lock(key):
            _execute(job_id)
    except Exception as exc:
        text = str(exc)
        key = text.split("\n", 1)[0] if text.startswith("error.") else ""
        update_job(job_id, stage="error", error=text, error_key=key, message="status.failed", message_key="status.failed", message_args={})


def _execute(job_id: str) -> None:
    job = get_job(job_id)
    cached = find_cached_course(job.get("url") or "")
    if cached is not None:
        bv = safe_id(cached.name)
        set_progress(job_id, "status.cached_video", stage="download", bv=bv, progress=100)
        folder = cached
    elif job.get("bv") and (course_dir(job["bv"]) / "meta.json").exists():
        bv = safe_id(job["bv"])
        set_progress(job_id, "status.cached_video", bv=bv, progress=100)
        folder = course_dir(bv)
    else:
        staging_key = extract_bv(job.get("url") or "") or job_id
        staging = data_dir() / "staging" / safe_id(staging_key)
        set_progress(job_id, "status.connecting", stage="download", progress=None)

        def report(key: str, args: dict | None, percent: float | None) -> None:
            set_progress(job_id, key, args, progress=percent)

        meta = run_download(staging, job["url"], job.get("cookies_browser") or "", on_status=report)
        bv = safe_id(str(meta["bv"]))
        set_progress(job_id, "status.download_done", bv=bv, progress=100)
        folder = course_dir(bv)

    if not (folder / "transcript.json").exists():
        set_progress(job_id, "status.asr", stage="asr", progress=None)
        run_asr(folder)
    if not (folder / "frames" / "index.json").exists():
        set_progress(job_id, "status.scanning", stage="frames", progress=0)

        def report_frames(key: str, args: dict | None, percent: float | None) -> None:
            set_progress(job_id, key, args, progress=percent)

        run_frames(folder, on_status=report_frames)
    frames = read_json(folder / "frames" / "index.json", {}).get("frames") or []
    described = sum(1 for frame in frames if frame.get("description"))
    if described < len(frames):
        set_progress(
            job_id,
            "status.vision_resume",
            {"done": described, "total": len(frames)},
            stage="vision",
            progress=0,
        )

        def report_vision(key: str, args: dict | None, percent: float | None) -> None:
            set_progress(job_id, key, args, progress=percent)

        run_vision(
            folder,
            get_llm("vision"),
            on_call=lambda n: bump_calls(job_id, n),
            on_status=report_vision,
        )
    if not (folder / "outline.json").exists():
        set_progress(job_id, "status.outline", stage="outline", progress=None)
        run_outline(folder, get_llm("text"), on_call=lambda n: bump_calls(job_id, n))

    meta = read_json(folder / "meta.json", {})
    outline = read_json(folder / "outline.json", {})
    if needs_confirm(float(meta.get("duration") or 0)) and not get_job(job_id).get("confirmed"):
        update_job(
            job_id,
            stage="awaiting_outline",
            message="status.awaiting",
            message_key="status.awaiting",
            message_args={},
            calls_remaining=estimate_remaining(outline, float(meta.get("duration") or 0)),
            bv=bv,
        )
        return

    if not (folder / "study.json").exists():
        set_progress(job_id, "status.synthesize", stage="synthesize", progress=0)

        def report_write(key: str, args: dict | None, percent: float | None) -> None:
            set_progress(job_id, key, args, progress=percent)

        run_synthesize(
            folder,
            get_llm("text"),
            on_call=lambda n: bump_calls(job_id, n),
            on_status=report_write,
        )
    set_progress(job_id, "status.index", stage="index", bv=bv, progress=None)
    index_course(folder)
    set_progress(job_id, "status.done", stage="done", calls_remaining=0, bv=bv)
