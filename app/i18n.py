"""界面文案键由网页翻译。模型回答语言单独选择。"""

from __future__ import annotations

from app.config import load_settings

_PHRASES = {
    "zh": {
        "insufficient": "这里材料不足，知识库里没有对上的内容。",
        "insufficient_short": "这里材料不足。",
        "no_quiz": "这附近没有足够材料出题。",
        "right": "答对了",
        "wrong": "答错了",
        "reply": "用简体中文。",
        "json_retry": "上次不是合法 JSON。请只输出一个 JSON 对象或数组，不要使用 Markdown。",
    },
    "en": {
        "insufficient": "There is not enough material in the library to answer that.",
        "insufficient_short": "There is not enough material.",
        "no_quiz": "There is not enough material nearby to write a question.",
        "right": "Correct",
        "wrong": "Incorrect",
        "reply": "Write in English.",
        "json_retry": "That was not valid JSON. Output one JSON object or array only, with no Markdown.",
    },
}


def response_language() -> str:
    lang = (load_settings().get("response_language") or "zh").lower()
    return "en" if lang == "en" else "zh"


def phrase(key: str) -> str:
    pack = _PHRASES.get(response_language()) or _PHRASES["zh"]
    return pack.get(key) or _PHRASES["zh"].get(key) or key


def reply_line() -> str:
    return phrase("reply")
