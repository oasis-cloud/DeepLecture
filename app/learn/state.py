"""笔记、题库、再练间隔和知识点三态。"""

from __future__ import annotations

import hashlib
import json

from app.db import tx
from app.kb import store
from app.util import add_days, norm_text, now_iso

INTERVALS = (1, 3, 7)


def next_interval(current: int, correct: bool) -> int:
    if not correct:
        return 1
    if current not in INTERVALS:
        return INTERVALS[0]
    index = INTERVALS.index(current)
    return INTERVALS[min(index + 1, len(INTERVALS) - 1)]


def new_status(old: str | None, correct: bool) -> str:
    if not correct:
        return "unstable"
    if old in (None, "", "unknown", "unstable"):
        return "ok"
    return old


def choice_correct(question: dict, user_answer: str) -> bool:
    user = norm_text(user_answer)
    answer = norm_text(question.get("answer") or "")
    options = question.get("options") or []
    if user == answer:
        return True
    for index, option in enumerate(options):
        letter = chr(ord("a") + index)
        option_norm = norm_text(option)
        answer_hit = answer in {letter, option_norm}
        user_hit = user in {letter, option_norm}
        if answer_hit and user_hit:
            return True
    return False


def _fingerprint(bv: str, source: str, t: float, question: str) -> str:
    raw = f"{bv}|{source}|{int(float(t))}|{question.strip()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def sync_course_learning(bv: str, study: dict) -> None:
    def run(conn):
        stamp = now_iso()
        for point in study.get("knowledge_points") or []:
            conn.execute(
                """
                INSERT INTO mastery(bv, point_id, title, t, status, updated_at)
                VALUES (?, ?, ?, ?, 'unknown', ?)
                ON CONFLICT(bv, point_id) DO UPDATE SET
                    title = excluded.title,
                    t = excluded.t
                """,
                (bv, point.get("id") or "", point.get("title") or "", float(point.get("t") or 0), stamp),
            )
        for quiz in study.get("quizzes") or []:
            fp = _fingerprint(bv, "generated", float(quiz.get("t") or 0), quiz.get("question") or "")
            conn.execute(
                """
                INSERT INTO questions(
                    bv, point_id, t, type, question, options_json, answer, explain, source, fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'generated', ?, ?)
                ON CONFLICT(fingerprint) DO UPDATE SET
                    answer = excluded.answer,
                    explain = excluded.explain,
                    options_json = excluded.options_json,
                    point_id = excluded.point_id
                """,
                (
                    bv,
                    quiz.get("point_id") or "",
                    float(quiz.get("t") or 0),
                    quiz.get("type") or "short",
                    quiz.get("question") or "",
                    json.dumps(quiz.get("options") or [], ensure_ascii=False),
                    quiz.get("answer") or "",
                    quiz.get("explain") or "",
                    fp,
                    stamp,
                ),
            )

    tx(run)


def list_mastery(bv: str) -> list[dict]:
    def run(conn):
        rows = conn.execute(
            "SELECT point_id, title, t, status FROM mastery WHERE bv = ? ORDER BY t",
            (bv,),
        ).fetchall()
        return [dict(row) for row in rows]

    return tx(run)


def list_questions(bv: str) -> list[dict]:
    def run(conn):
        rows = conn.execute(
            """
            SELECT q.*, (
                SELECT COUNT(*) FROM attempts a WHERE a.question_id = q.id
            ) AS attempts
            FROM questions q WHERE q.bv = ? ORDER BY q.t, q.id
            """,
            (bv,),
        ).fetchall()
        return [_public_question(row) for row in rows]

    return tx(run)


def _public_question(row) -> dict:
    revealed = int(row["attempts"] or 0) > 0 if "attempts" in row.keys() else False
    options = json.loads(row["options_json"] or "[]")
    return {
        "id": row["id"],
        "bv": row["bv"],
        "point_id": row["point_id"],
        "t": row["t"],
        "type": row["type"],
        "question": row["question"],
        "options": options,
        "explain": row["explain"] if revealed else "",
        "attempted": revealed,
        "source": row["source"],
    }


def due_reviews() -> list[dict]:
    def run(conn):
        rows = conn.execute(
            """
            SELECT q.*, 0 AS attempts, r.next_review_at, r.interval_days
            FROM reviews r
            JOIN questions q ON q.id = r.question_id
            WHERE r.next_review_at <= ?
            ORDER BY r.next_review_at
            """,
            (now_iso(),),
        ).fetchall()
        public = []
        for row in rows:
            item = _public_question(row)
            item["attempted"] = False
            item["explain"] = ""
            item["next_review_at"] = row["next_review_at"]
            public.append(item)
        return public

    return tx(run)


def _load_question(conn, question_id: int):
    row = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
    if row is None:
        raise ValueError("题目不存在")
    question = dict(row)
    question["options"] = json.loads(question["options_json"] or "[]")
    return question


def judge(question: dict, user_answer: str, llm=None) -> tuple[bool, str]:
    if question["type"] == "single":
        return choice_correct(question, user_answer), question.get("explain") or ""
    user = norm_text(user_answer)
    answer = norm_text(question.get("answer") or "")
    if answer and user and (user in answer or answer in user) and len(answer) <= 40:
        return True, question.get("explain") or ""
    if llm is None:
        return False, question.get("explain") or ""
    from app.llm.jsoncall import complete_json

    data = complete_json(
        llm,
        [
            {
                "role": "user",
                "content": (
                    "判断学生简答是否正确。只输出 JSON："
                    '{"correct":true,"explain":"..."}\n'
                    f"题目：{question['question']}\n参考答案：{question['answer']}\n学生：{user_answer}"
                ),
            }
        ],
    )
    return bool(data.get("correct")), data.get("explain") or question.get("explain") or ""


def grade_question(question_id: int, user_answer: str, llm=None) -> dict:
    def run(conn):
        question = _load_question(conn, question_id)
        return question

    question = tx(run)
    correct, explain = judge(question, user_answer, llm)
    _record(question, user_answer, correct)
    return {
        "question_id": question_id,
        "correct": correct,
        "explain": explain,
        "t": question["t"],
        "bv": question["bv"],
        "point_id": question["point_id"],
    }


def _record(question: dict, user_answer: str, correct: bool) -> None:
    def run(conn):
        conn.execute(
            "INSERT INTO attempts(question_id, correct, user_answer, answered_at) VALUES (?, ?, ?, ?)",
            (question["id"], 1 if correct else 0, user_answer, now_iso()),
        )
        if question.get("point_id"):
            row = conn.execute(
                "SELECT status FROM mastery WHERE bv = ? AND point_id = ?",
                (question["bv"], question["point_id"]),
            ).fetchone()
            old = row["status"] if row else "unknown"
            status = new_status(old, correct)
            conn.execute(
                """
                INSERT INTO mastery(bv, point_id, title, t, status, updated_at)
                VALUES (?, ?, '', ?, ?, ?)
                ON CONFLICT(bv, point_id) DO UPDATE SET
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (question["bv"], question["point_id"], question["t"], status, now_iso()),
            )
        review = conn.execute(
            "SELECT interval_days FROM reviews WHERE question_id = ?",
            (question["id"],),
        ).fetchone()
        if correct:
            if review:
                interval = next_interval(int(review["interval_days"]), True)
                conn.execute(
                    """
                    UPDATE reviews
                    SET next_review_at = ?, interval_days = ?, streak = streak + 1
                    WHERE question_id = ?
                    """,
                    (add_days(interval), interval, question["id"]),
                )
        else:
            conn.execute(
                """
                INSERT INTO reviews(question_id, next_review_at, interval_days, streak)
                VALUES (?, ?, 1, 0)
                ON CONFLICT(question_id) DO UPDATE SET
                    next_review_at = excluded.next_review_at,
                    interval_days = 1,
                    streak = 0
                """,
                (question["id"], add_days(1)),
            )

    tx(run)


def save_tutor_question(bv: str, quiz: dict, t: float) -> dict:
    point_id = quiz.get("point_id") or ""
    when = float(quiz.get("t") or t or 0)
    fp = _fingerprint(bv, "tutor", when, quiz.get("question") or "") + hashlib.sha1(
        now_iso().encode("utf-8")
    ).hexdigest()[:8]

    def run(conn):
        cur = conn.execute(
            """
            INSERT INTO questions(
                bv, point_id, t, type, question, options_json, answer, explain, source, fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'tutor', ?, ?)
            """,
            (
                bv,
                point_id,
                when,
                quiz.get("type") if quiz.get("type") in {"single", "short"} else "short",
                quiz.get("question") or "",
                json.dumps(quiz.get("options") or [], ensure_ascii=False),
                quiz.get("answer") or "",
                quiz.get("explain") or "",
                fp,
                now_iso(),
            ),
        )
        return int(cur.lastrowid)

    question_id = tx(run)
    return {"id": question_id, "type": quiz.get("type") or "short", "question": quiz.get("question") or "", "options": quiz.get("options") or [], "t": when}


def add_note(bv: str, t: float, text: str, quote: str = "") -> dict:
    chunk_id = store.add_chunk(bv, "note", t, "笔记", text if not quote else f"{quote}\n{text}")

    def run(conn):
        cur = conn.execute(
            "INSERT INTO notes(bv, t, text, quote, chunk_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (bv, t, text, quote, chunk_id, now_iso()),
        )
        return int(cur.lastrowid)

    note_id = tx(run)
    return {"id": note_id, "bv": bv, "t": t, "text": text, "quote": quote}


def list_notes(bv: str) -> list[dict]:
    def run(conn):
        rows = conn.execute(
            "SELECT id, bv, t, text, quote, created_at FROM notes WHERE bv = ? ORDER BY t, id",
            (bv,),
        ).fetchall()
        return [dict(row) for row in rows]

    return tx(run)


def delete_note(note_id: int) -> None:
    def run(conn):
        row = conn.execute("SELECT chunk_id FROM notes WHERE id = ?", (note_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return row["chunk_id"]

    chunk_id = tx(run)
    if chunk_id:
        store.delete_chunk(chunk_id)
