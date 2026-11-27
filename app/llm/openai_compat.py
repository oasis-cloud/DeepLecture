"""OpenAI Chat Completions 兼容实现。"""

from __future__ import annotations

import base64
from pathlib import Path

import httpx


class OpenAICompat:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 180):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def complete(self, messages: list[dict], images: list[Path] | None = None) -> str:
        if not self.api_key:
            raise RuntimeError("error.openai_key")
        payload_messages = [dict(m) for m in messages]
        if images:
            last = payload_messages[-1]
            content = [{"type": "text", "text": last.get("content") or ""}]
            for image in images:
                encoded = base64.standard_b64encode(image.read_bytes()).decode("ascii")
                suffix = image.suffix.lower().lstrip(".") or "jpeg"
                mime = "jpeg" if suffix in {"jpg", "jpeg"} else suffix
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/{mime};base64,{encoded}"},
                    }
                )
            last["content"] = content
        body = {"model": self.model, "messages": payload_messages, "temperature": 0.2}
        response = self._post("/chat/completions", body)
        return response["choices"][0]["message"]["content"] or ""

    def embed(self, texts: list[str], model: str) -> list[list[float]]:
        response = self._post("/embeddings", {"model": model, "input": texts})
        rows = sorted(response["data"], key=lambda item: item["index"])
        return [row["embedding"] for row in rows]

    def transcribe(self, audio_path: Path, model: str) -> dict:
        with audio_path.open("rb") as handle:
            files = {"file": (audio_path.name, handle, "application/octet-stream")}
            data = {"model": model, "response_format": "verbose_json", "language": "zh"}
            response = self._post_form("/audio/transcriptions", data, files)
        return response

    def _post(self, path: str, body: dict) -> dict:
        last_error = None
        for _ in range(3):
            try:
                response = httpx.post(
                    self.base_url + path,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=body,
                    timeout=self.timeout,
                )
                if response.status_code in {429, 500, 502, 503}:
                    last_error = RuntimeError(f"模型接口暂时失败（{response.status_code}）")
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError as exc:
                last_error = exc
        raise RuntimeError(f"模型接口调用失败：{last_error}")

    def _post_form(self, path: str, data: dict, files: dict) -> dict:
        response = httpx.post(
            self.base_url + path,
            headers={"Authorization": f"Bearer {self.api_key}"},
            data=data,
            files=files,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()
