"""用 yt-dlp 下载视频，并尽量带上字幕。"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from app.courses import write_json
from app.util import extract_bv, safe_id


def _require(cmd: str) -> str:
    path = shutil.which(cmd)
    if not path:
        raise RuntimeError(f"error.need_tool\n{cmd}")
    return path


def _yt_dlp_prefix() -> list[str]:
    path = shutil.which("yt-dlp")
    if path:
        return [path]
    return [sys.executable, "-m", "yt_dlp"]


_PERCENT = re.compile(
    r"\[download\]\s+([\d.]+)%"
    r"(?:\s+of\s+(~?\s*[\d.]+\s*[A-Za-z]+))?"
    r"(?:\s+at\s+(\S+))?"
    r"(?:\s+ETA\s+(\S+))?"
)


def describe_progress(line: str) -> tuple[str, dict, float | None] | None:
    text = (line or "").strip()
    if not text:
        return None
    match = _PERCENT.search(text)
    if match:
        percent = float(match.group(1))
        size = (match.group(2) or "").replace(" ", "")
        speed = match.group(3) or ""
        eta = match.group(4) or ""
        extra = {"percent": f"{percent:.1f}", "size": size, "speed": "", "eta": ""}
        if speed and speed.lower() not in {"unknown", "na", "n/a"}:
            extra["speed"] = speed
        if eta and eta.lower() not in {"unknown", "na", "n/a"}:
            extra["eta"] = eta
        return "status.downloading", extra, percent
    lowered = text.lower()
    if "extracting url" in lowered or "downloading webpage" in lowered or "[bilibili]" in lowered:
        return "status.connecting", {}, None
    if "destination:" in lowered:
        return "status.saving", {}, None
    if "merging" in lowered or "[merger]" in lowered:
        return "status.merging", {}, None
    if "subtitle" in lowered:
        return "status.subs", {}, None
    return None


def _stream(command: list[str], on_status, timeout: int = 3600) -> str:
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    kept: list[str] = []
    started = time.monotonic()
    last_emit = 0.0
    assert proc.stdout is not None
    for raw in proc.stdout:
        if time.monotonic() - started > timeout:
            proc.kill()
            raise RuntimeError("error.download_timeout")
        line = raw.strip()
        if not line:
            continue
        kept.append(line)
        if len(kept) > 50:
            del kept[:-50]
        described = describe_progress(line)
        if described is None or on_status is None:
            continue
        key, args, percent = described
        now = time.monotonic()
        if last_emit and now - last_emit < 0.8:
            continue
        last_emit = now
        on_status(key, args, percent)
    code = proc.wait()
    tail = "\n".join(kept)[-800:]
    if code != 0:
        lowered = tail.lower()
        if "login" in lowered or "cookie" in lowered or "403" in tail:
            raise RuntimeError("error.download_login\n" + tail)
        raise RuntimeError("error.download_failed\n" + tail)
    return tail


def run_download(staging: Path, url: str, cookies_browser: str, on_status=None) -> dict:
    prefix = _yt_dlp_prefix()
    staging.mkdir(parents=True, exist_ok=True)
    command = [
        *prefix,
        "--newline",
        "--progress",
        "--continue",
        "--no-overwrites",
        "--no-playlist",
        "--retries",
        "3",
        "-f",
        "bv*+ba/b",
        "--merge-output-format",
        "mp4",
        "--write-info-json",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs",
        "zh-Hans,zh-CN,zh,ai-zh",
        "--convert-subs",
        "vtt",
        "-o",
        str(staging / "video.%(ext)s"),
        url,
    ]
    if cookies_browser:
        command[len(prefix) : len(prefix)] = ["--cookies-from-browser", cookies_browser]
    finished = staging / "video.mp4"
    if finished.exists() and finished.stat().st_size > 1024 and list(staging.glob("*.info.json")):
        if on_status:
            on_status("status.reuse_partial", {}, 100)
    else:
        _stream(command, on_status)

    info_files = list(staging.glob("*.info.json"))
    info = json.loads(info_files[0].read_text(encoding="utf-8")) if info_files else {}
    video = _find_video(staging)
    target = staging / "video.mp4"
    if video != target:
        if video.suffix.lower() != ".mp4":
            _require("ffmpeg")
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(video), "-c", "copy", str(target)],
                check=True,
                capture_output=True,
                timeout=600,
            )
            video.unlink(missing_ok=True)
        else:
            video.rename(target)
    bv = _normalize_bv(str(info.get("id") or ""), url, staging.name)
    chapters = [
        {"t": float(chapter.get("start_time") or 0), "title": chapter.get("title") or "章节"}
        for chapter in info.get("chapters") or []
    ]
    meta = {
        "bv": bv,
        "title": info.get("title") or bv,
        "duration": float(info.get("duration") or 0),
        "url": info.get("webpage_url") or url,
        "chapters": chapters,
    }
    root = staging.parent.parent if staging.parent.name == "staging" else staging.parent
    final_dir = root / bv
    if final_dir.resolve() != staging.resolve():
        final_dir.mkdir(parents=True, exist_ok=True)
        for item in list(staging.iterdir()):
            dest = final_dir / item.name
            if dest.exists():
                continue
            item.rename(dest)
        shutil.rmtree(staging, ignore_errors=True)
    write_json(final_dir / "meta.json", meta)
    return meta


def _normalize_bv(info_id: str, url: str, fallback: str) -> str:
    for candidate in (info_id, extract_bv(url) or "", extract_bv(info_id) or "", fallback):
        try:
            return safe_id(candidate)
        except ValueError:
            continue
    return "course"


def _find_video(folder: Path) -> Path:
    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in {".mp4", ".mkv", ".webm"}:
            return path
    raise RuntimeError("error.no_video_file")
