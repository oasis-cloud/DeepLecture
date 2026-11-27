"""让模型返回 JSON，失败时再要求一次。"""

from __future__ import annotations

from pathlib import Path

from app.i18n import phrase
from app.util import extract_json


def complete_json(llm, messages: list[dict], images: list[Path] | None = None):
    text = llm.complete(messages, images)
    try:
        return extract_json(text)
    except ValueError:
        retry = list(messages) + [
            {"role": "assistant", "content": (text or "")[:2000]},
            {"role": "user", "content": phrase("json_retry")},
        ]
        return extract_json(llm.complete(retry, images))
