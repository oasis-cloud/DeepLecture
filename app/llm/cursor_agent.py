"""Cursor 本地 Agent。一次提问一次调用，用量计入 Cursor 订阅。"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path


def _render(messages: list[dict]) -> str:
    parts = []
    for message in messages:
        parts.append(f"[{message.get('role', 'user')}]\n{message.get('content', '')}")
    parts.append("只输出要求的内容。不要调用工具，不要创建或修改任何文件。")
    return "\n\n".join(parts)


class CursorAgentLLM:
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model or "composer-2.5"

    def complete(self, messages: list[dict], images: list[Path] | None = None) -> str:
        if not self.api_key:
            raise RuntimeError("error.cursor_key")
        try:
            from cursor_sdk import Agent, AgentOptions, LocalAgentOptions, UserMessage, SDKImage
        except ImportError as exc:
            raise RuntimeError("error.cursor_sdk") from exc

        text = _render(messages)
        workspace = Path(tempfile.mkdtemp(prefix="bili-study-"))
        try:
            message: str | object
            if images:
                message = UserMessage(
                    text=text,
                    images=[SDKImage.from_file(str(path)) for path in images],
                )
            else:
                message = text
            result = Agent.prompt(
                message,
                AgentOptions(
                    api_key=self.api_key,
                    model=self.model,
                    local=LocalAgentOptions(cwd=str(workspace)),
                ),
            )
        finally:
            shutil.rmtree(workspace, ignore_errors=True)
        status = getattr(result, "status", "")
        output = getattr(result, "result", "") or ""
        if status and status != "finished":
            raise RuntimeError(output or f"Cursor Agent 没有完成（{status}）")
        return output
