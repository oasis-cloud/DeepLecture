"""字幕优先；否则本地 faster-whisper 或兼容接口转写。"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from app.config import load_settings, resolved_asr_mode
from app.courses import read_json, write_json
from app.llm.factory import get_openai_client

_TIME = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})"
)
_TAG = re.compile(r"<[^>]+>")


def _seconds(hours, minutes, seconds, millis) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def parse_vtt(text: str) -> list[dict]:
    lines = text.splitlines()
    cues = []
    index = 0
    while index < len(lines):
        match = _TIME.search(lines[index])
        if not match:
            index += 1
            continue
        start = _seconds(*match.groups()[:4])
        end = _seconds(*match.groups()[4:])
        index += 1
        buf = []
        while index < len(lines) and lines[index].strip():
            buf.append(_TAG.sub("", lines[index]).strip())
            index += 1
        spoken = " ".join(part for part in buf if part)
        if spoken:
            cues.append({"start": start, "end": end, "text": spoken})
    return cues


def _subtitle_rank(path: Path) -> int:
    name = path.name.lower()
    score = 0
    if "zh-hans" in name or "zh-cn" in name:
        score += 50
    elif "zh" in name:
        score += 40
    if "auto" in name or "ai-zh" in name:
        score -= 10
    return score


def _pick_subtitle(folder: Path) -> Path | None:
    files = list(folder.glob("*.vtt"))
    if not files:
        return None
    return sorted(files, key=_subtitle_rank, reverse=True)[0]


def _extract_audio(video: Path, target: Path) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("error.need_ffmpeg")
    codec = "pcm_s16le" if target.suffix == ".wav" else "libmp3lame"
    extra = [] if target.suffix == ".wav" else ["-b:a", "64k"]
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", codec, *extra, str(target)],
        check=True,
        capture_output=True,
        timeout=600,
    )


def _split_audio(audio: Path, folder: Path, seconds: int = 600) -> list[Path]:
    pattern = folder / "audio_part_%03d.mp3"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(audio),
            "-f",
            "segment",
            "-segment_time",
            str(seconds),
            "-c",
            "copy",
            str(pattern),
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    return sorted(folder.glob("audio_part_*.mp3"))


def _from_api(video: Path, folder: Path) -> list[dict]:
    client = get_openai_client()
    settings = load_settings()
    if client is None:
        raise RuntimeError("error.asr_key")
    audio = folder / "audio.mp3"
    _extract_audio(video, audio)
    parts = [audio]
    if audio.stat().st_size > 24 * 1024 * 1024:
        parts = _split_audio(audio, folder)
    segments = []
    offset = 0.0
    cache_dir = folder / "asr_cache"
    for part in parts:
        cache = cache_dir / f"{part.stem}.json"
        payload = read_json(cache)
        if not payload:
            payload = client.transcribe(part, settings["asr_model"])
            write_json(cache, payload)
        for segment in payload.get("segments") or []:
            segments.append(
                {
                    "start": float(segment.get("start") or 0) + offset,
                    "end": float(segment.get("end") or 0) + offset,
                    "text": (segment.get("text") or "").strip(),
                }
            )
        if segments:
            offset = segments[-1]["end"]
    return [item for item in segments if item["text"]]


def _from_local(video: Path, folder: Path) -> list[dict]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("error.asr_whisper") from exc
    audio = folder / "audio.wav"
    _extract_audio(video, audio)
    settings = load_settings()
    model = WhisperModel(settings["whisper_model"], device="cpu", compute_type="int8")
    segments, _info = model.transcribe(str(audio), language="zh")
    return [
        {"start": float(seg.start), "end": float(seg.end), "text": seg.text.strip()}
        for seg in segments
        if seg.text.strip()
    ]


def run_asr(folder: Path) -> list[dict]:
    existing = read_json(folder / "transcript.json")
    if existing:
        return existing
    subtitle = _pick_subtitle(folder)
    if subtitle:
        segments = parse_vtt(subtitle.read_text(encoding="utf-8", errors="ignore"))
        if segments:
            write_json(folder / "transcript.json", segments)
            return segments
    video = folder / "video.mp4"
    if not video.exists():
        raise RuntimeError("error.no_video")
    mode = resolved_asr_mode()
    segments = _from_local(video, folder) if mode == "local" else _from_api(video, folder)
    if not segments:
        raise RuntimeError("error.no_transcript")
    write_json(folder / "transcript.json", segments)
    return segments
