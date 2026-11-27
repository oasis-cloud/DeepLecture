"""SQLite：知识库片段、笔记、题库、对话。"""

from __future__ import annotations

import sqlite3
import threading

from app.config import data_dir

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _tokenize() -> str:
    if sqlite3.sqlite_version_info >= (3, 34, 0):
        return "trigram"
    return "unicode61"


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY,
            bv TEXT NOT NULL,
            kind TEXT NOT NULL,
            t REAL NOT NULL DEFAULT 0,
            title TEXT NOT NULL DEFAULT '',
            text TEXT NOT NULL DEFAULT '',
            embedding BLOB
        );
        CREATE INDEX IF NOT EXISTS idx_chunks_bv ON chunks(bv, kind, t);

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY,
            bv TEXT NOT NULL,
            t REAL NOT NULL,
            text TEXT NOT NULL,
            quote TEXT NOT NULL DEFAULT '',
            chunk_id INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY,
            bv TEXT NOT NULL,
            point_id TEXT NOT NULL DEFAULT '',
            t REAL NOT NULL DEFAULT 0,
            type TEXT NOT NULL,
            question TEXT NOT NULL,
            options_json TEXT NOT NULL DEFAULT '[]',
            answer TEXT NOT NULL DEFAULT '',
            explain TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_questions_fp ON questions(fingerprint);

        CREATE TABLE IF NOT EXISTS attempts (
            id INTEGER PRIMARY KEY,
            question_id INTEGER NOT NULL,
            correct INTEGER NOT NULL,
            user_answer TEXT NOT NULL DEFAULT '',
            answered_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reviews (
            question_id INTEGER PRIMARY KEY,
            next_review_at TEXT NOT NULL,
            interval_days INTEGER NOT NULL,
            streak INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS mastery (
            bv TEXT NOT NULL,
            point_id TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            t REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (bv, point_id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL,
            bv TEXT NOT NULL DEFAULT '',
            pending_question_id INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            citations_json TEXT NOT NULL DEFAULT '[]',
            quote_json TEXT NOT NULL DEFAULT '',
            extra_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        """
    )
    token = _tokenize()
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='chunks_fts'"
    ).fetchone()
    if row is None:
        conn.execute(
            f"""
            CREATE VIRTUAL TABLE chunks_fts USING fts5(
                text, title, content='chunks', content_rowid='id', tokenize='{token}'
            )
            """
        )
        conn.executescript(
            """
            CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
                INSERT INTO chunks_fts(rowid, text, title) VALUES (new.id, new.text, new.title);
            END;
            CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
                INSERT INTO chunks_fts(chunks_fts, rowid, text, title)
                VALUES ('delete', old.id, old.text, old.title);
            END;
            CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
                INSERT INTO chunks_fts(chunks_fts, rowid, text, title)
                VALUES ('delete', old.id, old.text, old.title);
                INSERT INTO chunks_fts(rowid, text, title) VALUES (new.id, new.text, new.title);
            END;
            """
        )


def get_conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            path = data_dir() / "kb.sqlite"
            conn = sqlite3.connect(path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            init_db(conn)
            conn.commit()
            _conn = conn
        return _conn


def tx(fn):
    conn = get_conn()
    with _lock:
        try:
            result = fn(conn)
            conn.commit()
            return result
        except Exception:
            conn.rollback()
            raise


def reset_conn_for_tests() -> None:
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None
