"""课程目录。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.config import data_dir
from app.util import extract_bv, safe_id

_PAGE = re.compile(r"[?&]p=(\d+)")


def course_dir(bv: str) -> Path:
    return data_dir() / safe_id(bv)


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_media_url(url: str) -> str:
    parts = urlsplit((url or "").strip())
    if parts.scheme not in {"http", "https"}:
        return ""
    drop = {"spm_id_from", "vd_source", "spm_id"}
    query = [(key, value) for key, value in parse_qsl(parts.query) if key not in drop]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), ""))


def find_cached_course(url: str) -> Path | None:
    """同一链接已经下过视频时，直接用本地目录，不再重新下载。"""
    root = data_dir()
    target = normalize_media_url(url)
    if target and root.exists():
        for path in root.iterdir():
            video = path / "video.mp4"
            if (
                not path.is_dir()
                or path.name in {"jobs", "staging"}
                or not video.is_file()
                or video.stat().st_size < 1024
                or not (path / "meta.json").exists()
            ):
                continue
            stored = normalize_media_url(str(read_json(path / "meta.json", {}).get("url") or ""))
            if stored and stored == target:
                return path
    bv = extract_bv(url)
    if not bv:
        return None
    page_match = _PAGE.search(url or "")
    page = page_match.group(1) if page_match else ""
    root = data_dir()
    if not root.exists():
        return None
    found: list[Path] = []
    for path in root.iterdir():
        if not path.is_dir() or path.name in {"jobs", "staging"}:
            continue
        video = path / "video.mp4"
        if not video.is_file() or video.stat().st_size < 1024 or not (path / "meta.json").exists():
            continue
        if path.name != bv and not path.name.startswith(bv + "_"):
            continue
        found.append(path)
    if not found:
        return None
    if page:
        for path in found:
            if path.name.endswith(f"_p{page}") or (page == "1" and path.name == bv):
                return path
    if len(found) == 1:
        return found[0]
    for path in found:
        if path.name.endswith("_p1") or path.name == bv:
            return path
    return sorted(found, key=lambda item: item.name)[0]


def list_courses() -> list[dict]:
    rows = []
    for path in sorted(data_dir().iterdir(), key=lambda item: item.stat().st_mtime, reverse=True):
        meta_path = path / "meta.json"
        if not path.is_dir() or not meta_path.exists():
            continue
        meta = read_json(meta_path, {})
        rows.append(
            {
                "bv": meta.get("bv") or path.name,
                "title": meta.get("title") or path.name,
                "duration": meta.get("duration") or 0,
                "ready": (path / "study.json").exists(),
            }
        )
    return rows
