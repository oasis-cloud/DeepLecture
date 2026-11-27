"""JSON 抽取、时间码和检索融合。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

_BV = re.compile(r"BV[0-9A-Za-z]+")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fmt_time(seconds: float | int | None) -> str:
    total = max(0, int(seconds or 0))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_time_param(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def extract_bv(url: str) -> str | None:
    match = _BV.search(url or "")
    return match.group(0) if match else None


def safe_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", value or ""):
        raise ValueError("无效的课程编号")
    return value


def is_bilibili_url(url: str) -> bool:
    host = (url or "").lower()
    return "bilibili.com" in host or "b23.tv" in host


def is_http_url(url: str) -> bool:
    text = (url or "").strip().lower()
    return text.startswith("http://") or text.startswith("https://")


def extract_json(text: str):
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    obj_start, obj_end = raw.find("{"), raw.rfind("}")
    arr_start, arr_end = raw.find("["), raw.rfind("]")
    if obj_start >= 0 and obj_end > obj_start and (arr_start < 0 or obj_start < arr_start):
        return json.loads(raw[obj_start : obj_end + 1])
    if arr_start >= 0 and arr_end > arr_start:
        return json.loads(raw[arr_start : arr_end + 1])
    raise ValueError("模型没有返回可解析的 JSON")


def rrf(rank_lists: list[list[int]], k: int = 60) -> list[int]:
    scores: dict[int, float] = {}
    for listing in rank_lists:
        for rank, item_id in enumerate(listing, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda item: scores[item], reverse=True)


def even_sample(items: list, count: int) -> list:
    if count <= 0 or not items:
        return []
    if len(items) <= count:
        return list(items)
    if count == 1:
        return [items[0]]
    step = (len(items) - 1) / (count - 1)
    return [items[round(i * step)] for i in range(count)]


def add_days(days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def norm_text(value: str) -> str:
    return re.sub(r"\s+", "", (value or "")).strip().lower()
