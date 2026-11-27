"""任务状态落在 data/jobs。"""

from __future__ import annotations

import json
import threading
import uuid

from app.config import data_dir
from app.util import now_iso

_lock = threading.Lock()


def jobs_dir():
    path = data_dir() / "jobs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path(job_id: str):
    return jobs_dir() / f"{job_id}.json"


def create_job(url: str, cookies_browser: str) -> dict:
    job = {
        "id": uuid.uuid4().hex[:12],
        "url": url,
        "bv": "",
        "stage": "queued",
        "message": "status.queued",
        "message_key": "status.queued",
        "message_args": {},
        "error": "",
        "error_key": "",
        "confirmed": False,
        "calls_used": 0,
        "calls_remaining": 0,
        "progress": None,
        "cookies_browser": cookies_browser,
        "updated_at": now_iso(),
    }
    _path(job["id"]).write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    return job


def get_job(job_id: str) -> dict:
    path = _path(job_id)
    if not path.exists():
        raise FileNotFoundError("任务不存在")
    return json.loads(path.read_text(encoding="utf-8"))


def set_progress(job_id: str, key: str, args: dict | None = None, **fields) -> dict:
    return update_job(
        job_id,
        message=key,
        message_key=key,
        message_args=args or {},
        **fields,
    )


def update_job(job_id: str, **fields) -> dict:
    with _lock:
        job = get_job(job_id)
        job.update(fields)
        job["updated_at"] = now_iso()
        _path(job_id).write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        return job


def bump_calls(job_id: str, count: int) -> None:
    if count <= 0:
        return
    with _lock:
        job = get_job(job_id)
        job["calls_used"] = int(job.get("calls_used") or 0) + count
        job["updated_at"] = now_iso()
        _path(job_id).write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")


def list_jobs(limit: int = 20) -> list[dict]:
    files = sorted(jobs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    jobs = []
    for path in files[:limit]:
        jobs.append(json.loads(path.read_text(encoding="utf-8")))
    return jobs


def latest_job_for(bv: str) -> dict | None:
    files = sorted(jobs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if job.get("bv") == bv:
            return job
    return None
