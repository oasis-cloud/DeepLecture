"""按设置选择模型来源。"""

from __future__ import annotations

from app.config import load_settings
from app.llm.cursor_agent import CursorAgentLLM
from app.llm.openai_compat import OpenAICompat


def get_llm(purpose: str = "text"):
    settings = load_settings()
    if settings["provider"] == "cursor":
        return CursorAgentLLM(settings["cursor_api_key"], settings["cursor_model"])
    model = settings["llm_model"]
    if purpose == "vision" and settings["llm_vision_model"]:
        model = settings["llm_vision_model"]
    return OpenAICompat(settings["llm_base_url"], settings["llm_api_key"], model)


def get_openai_client() -> OpenAICompat | None:
    settings = load_settings()
    if settings["provider"] != "openai" or not settings["llm_api_key"]:
        return None
    return OpenAICompat(settings["llm_base_url"], settings["llm_api_key"], settings["llm_model"])


def embedding_model() -> str:
    settings = load_settings()
    if settings["provider"] != "openai":
        return ""
    return (settings.get("embedding_model") or "").strip()
