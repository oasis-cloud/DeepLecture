"""把关键帧和附近口播交给视觉模型。"""

from __future__ import annotations

from pathlib import Path

from app.courses import read_json, write_json
from app.i18n import reply_line
from app.llm.jsoncall import complete_json


def _nearby(segments: list[dict], t: float, window: float = 15) -> str:
    lines = []
    for seg in segments:
        if seg["start"] < t + window and seg["end"] > t - window:
            lines.append(seg["text"])
    return " ".join(lines)[:800]


def run_vision(folder: Path, llm, on_call=None, on_status=None) -> list[dict]:
    index_path = folder / "frames" / "index.json"
    payload = read_json(index_path, {"frames": []})
    frames = payload.get("frames") or []
    pending = [frame for frame in frames if not frame.get("description")]
    if not pending:
        return frames
    transcript = read_json(folder / "transcript.json", [])
    total = len(frames)
    already = total - len(pending)
    for start in range(0, len(pending), 5):
        batch = pending[start : start + 5]
        begin = already + start + 1
        end = already + start + len(batch)
        if on_status and total:
            on_status("status.vision_batch", {"begin": begin, "end": end, "total": total}, 100 * (begin - 1) / total)
        images = [folder / "frames" / frame["file"] for frame in batch]
        listing = "\n".join(
            f"{i+1}. 时间 {frame['t']} 秒。口播：{_nearby(transcript, frame['t']) or '（附近没有口播）'}"
            for i, frame in enumerate(batch)
        )
        data = complete_json(
            llm,
            [
                {
                    "role": "system",
                    "content": "你在看课程视频的画面。只根据图片和配上的口播，描述屏幕上的标题、要点、代码和图形。" + reply_line(),
                },
                {
                    "role": "user",
                    "content": (
                        "下面几张图按顺序对应说明。请输出 JSON："
                        '{"frames":[{"index":1,"description":"..."}]}。'
                        "不要编造屏幕上没有的文字。\n" + listing
                    ),
                },
            ],
            images,
        )
        described = {int(item.get("index") or 0): item.get("description") or "" for item in data.get("frames") or []}
        for i, frame in enumerate(batch, start=1):
            frame["description"] = described.get(i) or described.get(frame["t"]) or "画面没有识别出文字。"
        write_json(index_path, {"frames": frames})
        if on_call:
            on_call(1)
        if on_status and total:
            on_status("status.vision_done", {"end": end, "total": total}, 100 * end / total)
    return frames
