"""本机配置。环境变量可覆盖 data/settings.json，密钥不进仓库。"""

from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    path = Path(os.environ.get("BILI_STUDY_DATA", ROOT / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _defaults() -> dict:
    return {
        "provider": os.environ.get("LLM_PROVIDER", "cursor"),
        "cursor_api_key": os.environ.get("CURSOR_API_KEY", ""),
        "cursor_model": os.environ.get("CURSOR_MODEL", "composer-2.5"),
        "llm_base_url": os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
        "llm_api_key": os.environ.get("LLM_API_KEY", ""),
        "llm_model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
        "llm_vision_model": os.environ.get("LLM_VISION_MODEL", "gpt-4o-mini"),
        "embedding_model": os.environ.get("EMBEDDING_MODEL", ""),
        "asr_mode": os.environ.get("ASR_MODE", "auto"),
        "asr_model": os.environ.get("ASR_MODEL", "whisper-1"),
        "whisper_model": os.environ.get("WHISPER_MODEL", "small"),
        "cookies_browser": os.environ.get("COOKIES_BROWSER", ""),
        "public_base": os.environ.get("PUBLIC_BASE", "http://127.0.0.1:8765"),
        "ui_language": os.environ.get("UI_LANGUAGE", "zh"),
        "response_language": os.environ.get("RESPONSE_LANGUAGE", "zh"),
    }


def load_settings() -> dict:
    settings = _defaults()
    path = data_dir() / "settings.json"
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(stored, dict):
            settings.update({k: v for k, v in stored.items() if k in settings})
    for key, env in (
        ("provider", "LLM_PROVIDER"),
        ("cursor_api_key", "CURSOR_API_KEY"),
        ("cursor_model", "CURSOR_MODEL"),
        ("llm_base_url", "LLM_BASE_URL"),
        ("llm_api_key", "LLM_API_KEY"),
        ("llm_model", "LLM_MODEL"),
        ("llm_vision_model", "LLM_VISION_MODEL"),
        ("embedding_model", "EMBEDDING_MODEL"),
        ("asr_mode", "ASR_MODE"),
        ("asr_model", "ASR_MODEL"),
        ("whisper_model", "WHISPER_MODEL"),
        ("cookies_browser", "COOKIES_BROWSER"),
        ("public_base", "PUBLIC_BASE"),
        ("ui_language", "UI_LANGUAGE"),
        ("response_language", "RESPONSE_LANGUAGE"),
    ):
        if os.environ.get(env):
            settings[key] = os.environ[env]
    if settings["provider"] not in ("cursor", "openai"):
        settings["provider"] = "cursor"
    if settings["asr_mode"] not in ("auto", "local", "api"):
        settings["asr_mode"] = "auto"
    for key in ("ui_language", "response_language"):
        if settings[key] not in ("zh", "en"):
            settings[key] = "zh"
    return settings


def save_settings(patch: dict) -> dict:
    current = load_settings()
    allowed = set(_defaults())
    for key, value in patch.items():
        if key not in allowed or value is None:
            continue
        if key.endswith("_api_key") and isinstance(value, str) and (
            value == "" or value.startswith("****")
        ):
            continue
        current[key] = value
    if current["provider"] not in ("cursor", "openai"):
        current["provider"] = "cursor"
    for key in ("ui_language", "response_language"):
        if current.get(key) not in ("zh", "en"):
            current[key] = "zh"
    path = data_dir() / "settings.json"
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return current


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return "****"
    return "****" + value[-4:]


def public_settings() -> dict:
    settings = load_settings()
    return {
        "provider": settings["provider"],
        "cursor_model": settings["cursor_model"],
        "cursor_key_set": bool(settings["cursor_api_key"]),
        "cursor_key_hint": mask_secret(settings["cursor_api_key"]),
        "llm_base_url": settings["llm_base_url"],
        "llm_model": settings["llm_model"],
        "llm_vision_model": settings["llm_vision_model"],
        "embedding_model": settings["embedding_model"],
        "llm_key_set": bool(settings["llm_api_key"]),
        "llm_key_hint": mask_secret(settings["llm_api_key"]),
        "asr_mode": settings["asr_mode"],
        "asr_model": settings["asr_model"],
        "whisper_model": settings["whisper_model"],
        "cookies_browser": settings["cookies_browser"],
        "public_base": settings["public_base"],
        "ui_language": settings["ui_language"],
        "response_language": settings["response_language"],
    }


def resolved_asr_mode(settings: dict | None = None) -> str:
    settings = settings or load_settings()
    mode = settings["asr_mode"]
    if mode in ("local", "api"):
        return mode
    if settings["provider"] == "cursor":
        return "local"
    if settings["llm_api_key"]:
        return "api"
    return "local"
