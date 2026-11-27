"""模型调用协议。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class LLM(Protocol):
    def complete(self, messages: list[dict], images: list[Path] | None = None) -> str: ...
