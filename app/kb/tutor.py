"""多轮助教。检索课程片段，回答带来源，考题先不泄露答案。"""

from __future__ import annotations

import json
import uuid

from app.db import tx
from app.i18n import phrase
from app.kb import store
from app.learn.state import grade_question, save_tutor_question
from app.llm.jsoncall import complete_json
from app.util import fmt_time, now_iso


def create_session(scope: str, bv: str = "") -> dict:
    session_id = uuid.uuid4().hex[:12]

    def run(conn):
        conn.execute(
            "INSERT INTO sessions(id, scope, bv, pending_question_id, created_at) VALUES (?, ?, ?, NULL, ?)",
            (session_id, scope, bv, now_iso()),
        )

    tx(run)
    return {"id": session_id, "scope": scope, "bv": bv, "messages": []}


def get_session(session_id: str) -> dict:
    def run(conn):
        session = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if session is None:
            raise FileNotFoundError("对话不存在")
        messages = conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        pending = None
        if session["pending_question_id"]:
            pending = _public_pending(conn, session["pending_question_id"])
        return {
            "id": session["id"],
            "scope": session["scope"],
            "bv": session["bv"],
            "pending": pending,
            "messages": [_public_message(row) for row in messages],
        }

    return tx(run)


def _public_message(row) -> dict:
    extra = json.loads(row["extra_json"] or "{}")
    quote = json.loads(row["quote_json"]) if row["quote_json"] else None
    return {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "citations": json.loads(row["citations_json"] or "[]"),
        "quote": quote,
        "quiz": extra.get("quiz"),
        "correct": extra.get("correct"),
        "seek": extra.get("seek"),
    }


def _public_pending(conn, question_id: int):
    row = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "type": row["type"],
        "question": row["question"],
        "options": json.loads(row["options_json"] or "[]"),
        "t": row["t"],
    }


def _history_for_model(rows: list) -> list[dict]:
    tail = rows[-12:]
    last_user_index = max((i for i, row in enumerate(tail) if row["role"] == "user"), default=-1)
    messages = []
    for index, row in enumerate(tail):
        content = (row["content"] or "")[:800]
        if row["role"] == "user" and row["quote_json"] and index == last_user_index:
            quote = json.loads(row["quote_json"])
            content = f"本轮焦点引用（{fmt_time(quote.get('t'))}）：{quote.get('text')}\n{content}"
        messages.append({"role": row["role"], "content": content})
    return messages


def _context_blocks(chunks: list[dict]) -> tuple[str, list[dict]]:
    lines = []
    mapped = []
    for index, chunk in enumerate(chunks, start=1):
        mapped.append(chunk)
        lines.append(
            f"[{index}] 课程 {chunk['bv']} 时间 {fmt_time(chunk['t'])} 类型 {chunk['kind']}\n{chunk['text'][:500]}"
        )
    return "\n\n".join(lines), mapped


def _gather(session: dict, query: str, t: float | None, exclude_quiz: bool) -> list[dict]:
    exclude = ["quiz"] if exclude_quiz else None
    bv = session["bv"] if session["scope"] == "course" else None
    found = store.search(query, bv=bv, limit=6, exclude_kinds=exclude)
    if t is not None and session.get("bv"):
        extra = store.nearby(session["bv"], t, exclude_kinds=exclude)
        seen = {item["id"] for item in found}
        for item in extra:
            if item["id"] not in seen:
                found.append(item)
    return found[:8]


def _citations(mapped: list[dict], indexes: list) -> list[dict]:
    cites = []
    for raw in indexes or []:
        try:
            number = int(raw)
        except (TypeError, ValueError):
            continue
        if number < 1 or number > len(mapped):
            continue
        chunk = mapped[number - 1]
        cites.append(
            {
                "bv": chunk["bv"],
                "t": chunk["t"],
                "summary": (chunk["text"] or "")[:80],
                "title": chunk["title"],
            }
        )
    return cites


def send_message(session_id: str, content: str, llm, mode: str = "chat", t: float | None = None, quote: dict | None = None) -> dict:
    session = get_session(session_id)
    if session["pending"]:
        return _answer_pending(session, content, llm)

    text = (content or "").strip()
    if mode == "explain":
        text = text or "请讲解当前这一段。"
    elif mode == "quiz":
        text = text or "请根据当前位置出一道题，先不要给出答案。"
    if not text:
        raise ValueError("请输入想问的内容")

    def store_user(conn):
        conn.execute(
            """
            INSERT INTO messages(session_id, role, content, citations_json, quote_json, extra_json, created_at)
            VALUES (?, 'user', ?, '[]', ?, '{}', ?)
            """,
            (session_id, text, json.dumps(quote, ensure_ascii=False) if quote else "", now_iso()),
        )

    tx(store_user)
    exclude_quiz = mode == "quiz"
    chunks = _gather(session, text, t, exclude_quiz)
    context, mapped = _context_blocks(chunks)
    history = _history_for_model(_rows(session_id))
    if not chunks:
        data = {
            "reply": phrase("insufficient"),
            "cite": [],
            "seek": t,
        }
    else:
        ask = (
            "你是这门课的助教。只根据材料回答，材料没有的内容要写明材料不足，不要编造老师讲过的话。"
            + phrase("reply")
            + "\n"
            "只输出 JSON：{\"reply\":\"\",\"cite\":[1],\"seek\":null,\"quiz\":null}。\n"
            "cite 是材料编号。seek 是建议跳转的秒数，可以是 null。\n"
        )
        if mode == "quiz":
            ask += (
                "这一轮要出题。quiz 形如 "
                '{"type":"single","question":"","options":["","","",""],"answer":"","explain":"","point_id":""}。'
                "reply 里只放题干，不要放答案。\n"
            )
        else:
            ask += "不要出题，quiz 设为 null。\n"
        data = complete_json(
            llm,
            history
            + [
                {
                    "role": "user",
                    "content": ask + f"\n当前播放秒数：{t}\n\n材料：\n{context}",
                }
            ],
        )
        if not isinstance(data, dict):
            data = {"reply": str(data), "cite": [], "seek": None, "quiz": None}
    quiz_public = None
    if mode == "quiz" and isinstance(data.get("quiz"), dict) and data["quiz"].get("question") and data["quiz"].get("answer"):
        quiz_public = save_tutor_question(session["bv"] or _guess_bv(mapped), data["quiz"], t or 0)
        _set_pending(session_id, quiz_public["id"])
    elif mode == "quiz":
        data["reply"] = data.get("reply") or phrase("no_quiz")
    cites = _citations(mapped, data.get("cite"))
    extra = {"seek": data.get("seek"), "quiz": quiz_public}
    reply = data.get("reply") or phrase("insufficient_short")
    _store_assistant(session_id, reply, cites, extra)
    return get_session(session_id)


def _answer_pending(session: dict, content: str, llm) -> dict:
    pending_id = session["pending"]["id"]
    graded = grade_question(pending_id, content, llm if session["pending"]["type"] == "short" else None)
    chunks = _gather(session, content, graded.get("t"), exclude_quiz=False)
    context, mapped = _context_blocks(chunks)
    verdict = phrase("right") if graded["correct"] else phrase("wrong")
    data = complete_json(
        llm,
        [
            {
                "role": "user",
                "content": (
                    f"学生刚答完题，判定：{verdict}。请解释，不要改判定。{phrase('reply')}"
                    "只输出 JSON：{\"reply\":\"\",\"cite\":[1],\"seek\":null}。材料不足就说明。\n"
                    f"解析提示：{graded['explain']}\n材料：\n{context}"
                ),
            }
        ],
    )
    if not isinstance(data, dict):
        data = {"reply": graded["explain"] or verdict, "cite": []}
    reply = f"{verdict}。{data.get('reply') or graded['explain']}"
    tx(
        lambda conn: conn.execute(
            """
            INSERT INTO messages(session_id, role, content, citations_json, quote_json, extra_json, created_at)
            VALUES (?, 'user', ?, '[]', '', '{}', ?)
            """,
            (session["id"], content, now_iso()),
        )
    )
    _store_assistant(
        session["id"],
        reply,
        _citations(mapped, data.get("cite")),
        {"seek": data.get("seek") or graded.get("t"), "correct": graded["correct"]},
    )
    _set_pending(session["id"], None)
    return get_session(session["id"])


def _rows(session_id: str):
    def run(conn):
        return conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()

    return tx(run)


def _store_assistant(session_id: str, content: str, citations: list[dict], extra: dict) -> None:
    def run(conn):
        conn.execute(
            """
            INSERT INTO messages(session_id, role, content, citations_json, quote_json, extra_json, created_at)
            VALUES (?, 'assistant', ?, ?, '', ?, ?)
            """,
            (
                session_id,
                content,
                json.dumps(citations, ensure_ascii=False),
                json.dumps(extra, ensure_ascii=False),
                now_iso(),
            ),
        )

    tx(run)


def _set_pending(session_id: str, question_id: int | None) -> None:
    def run(conn):
        conn.execute(
            "UPDATE sessions SET pending_question_id = ? WHERE id = ?",
            (question_id, session_id),
        )

    tx(run)


def _guess_bv(mapped: list[dict]) -> str:
    return mapped[0]["bv"] if mapped else ""
