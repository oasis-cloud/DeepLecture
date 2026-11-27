"""场景切变抽帧，再用感知哈希去掉近重复。"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path

from app.courses import read_json, write_json
from app.util import even_sample, fmt_time

_PTS = re.compile(r"pts_time:([0-9.]+)")
_SCORE = re.compile(r"scene_score=([0-9.]+)")


def _duration(video: Path, meta: dict) -> float:
    if meta.get("duration"):
        return float(meta["duration"])
    if not shutil.which("ffprobe"):
        return 0
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return 0


def parse_scan_line(line: str) -> tuple[float | None, float | None]:
    pts = _PTS.search(line or "")
    score = _SCORE.search(line or "")
    return (
        float(pts.group(1)) if pts else None,
        float(score.group(1)) if score else None,
    )


def _scene_times(video: Path, duration: float, on_status=None) -> list[float]:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("error.need_ffmpeg")
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(video),
            "-vf",
            "fps=1,select='gte(scene,0)',metadata=print",
            "-an",
            "-f",
            "null",
            "/dev/null",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    times: list[float] = []
    pending: float | None = None
    last_emit = 0.0
    assert proc.stderr is not None
    for raw in proc.stderr:
        pts, score = parse_scan_line(raw)
        if pts is not None:
            pending = pts
            now = time.monotonic()
            if on_status and now - last_emit >= 0.8:
                last_emit = now
                if duration:
                    percent = min(80.0, 80.0 * pts / duration)
                    on_status("status.scan_at", {"at": fmt_time(pts), "total": fmt_time(duration)}, percent)
                else:
                    on_status("status.scan_reached", {"at": fmt_time(pts)}, None)
            continue
        if score is not None and pending is not None and score >= 0.30:
            times.append(round(pending, 2))
        if score is not None:
            pending = None
    code = proc.wait(timeout=30)
    if code not in {0, None} and proc.returncode not in {0, None}:
        raise RuntimeError("error.scan_failed")
    return sorted(set(times))


def dhash(path: Path) -> int:
    from PIL import Image

    image = Image.open(path).convert("L").resize((9, 8))
    pixels = list(image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            left = pixels[row * 9 + col]
            right = pixels[row * 9 + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def hamming(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def _grab(video: Path, t: float, dest: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(dest)],
        check=True,
        capture_output=True,
        timeout=40,
    )


def select_timestamps(scene: list[float], duration: float, limit: int = 80) -> list[tuple[float, str]]:
    scene = even_sample(scene, 60)
    interval = []
    cursor = 0.0
    span = duration or (scene[-1] if scene else 0)
    while cursor <= span:
        interval.append(round(cursor, 2))
        cursor += 20
    chosen: list[tuple[float, str]] = []

    def near(t: float) -> bool:
        return any(abs(t - existing) < 2 for existing, _kind in chosen)

    for t in scene:
        if not near(t):
            chosen.append((t, "scene"))
    for t in interval:
        if len(chosen) >= limit:
            break
        if not near(t):
            chosen.append((t, "interval"))
    chosen.sort(key=lambda item: item[0])
    if len(chosen) > limit:
        kept = even_sample(chosen, limit)
        return kept
    return chosen


def run_frames(folder: Path, on_status=None) -> list[dict]:
    index_path = folder / "frames" / "index.json"
    existing = read_json(index_path)
    if existing:
        return existing.get("frames") or []
    video = folder / "video.mp4"
    meta = read_json(folder / "meta.json", {})
    frames_dir = folder / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    stamps_path = frames_dir / "stamps.json"
    partial_path = frames_dir / "partial.json"
    saved_stamps = read_json(stamps_path)
    if saved_stamps:
        stamps = [(float(item["t"]), item.get("kind") or "interval") for item in saved_stamps]
    else:
        duration = _duration(video, meta)
        if on_status:
            on_status("status.scanning", {}, 0 if duration else None)
        stamps = select_timestamps(_scene_times(video, duration, on_status), duration)
        write_json(stamps_path, [{"t": t, "kind": kind} for t, kind in stamps])
    frames = read_json(partial_path, []) or []
    done = {round(float(item["t"]), 2) for item in frames}
    pending = [(t, kind) for t, kind in stamps if round(t, 2) not in done]
    total = len(stamps) or 1
    for offset, (t, kind) in enumerate(pending, start=1):
        if on_status:
            index = len(frames) + 1
            percent = 80 + 20 * (len(stamps) - len(pending) + offset) / total
            on_status("status.grab", {"index": index, "total": len(stamps), "time": fmt_time(t)}, percent)
        dest = frames_dir / f"f_{len(frames)+1:04d}.jpg"
        try:
            _grab(video, t, dest)
        except subprocess.SubprocessError:
            continue
        if not dest.exists() or dest.stat().st_size == 0:
            dest.unlink(missing_ok=True)
            continue
        digest = dhash(dest)
        kept_hashes = []
        for item in frames:
            previous = frames_dir / item["file"]
            if previous.exists():
                try:
                    kept_hashes.append(dhash(previous))
                except OSError:
                    continue
        if any(hamming(digest, prev) <= 6 for prev in kept_hashes):
            dest.unlink(missing_ok=True)
            continue
        frames.append({"t": t, "file": dest.name, "kind": kind, "description": ""})
        write_json(partial_path, frames)
        if len(frames) >= 80:
            break
    write_json(index_path, {"frames": frames})
    return frames
