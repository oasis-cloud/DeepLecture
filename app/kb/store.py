"""片段检索。关键词始终可用，向量只在 OpenAI 兼容来源下混合。"""

from __future__ import annotations

import json
import math
import re
import struct

from app.db import tx
from app.util import rrf

_CLEAN = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def add_chunk(bv: str, kind: str, t: float, title: str, text: str) -> int:
    def run(conn):
        cur = conn.execute(
            "INSERT INTO chunks(bv, kind, t, title, text) VALUES (?, ?, ?, ?, ?)",
            (bv, kind, t, title, text),
        )
        return int(cur.lastrowid)

    return tx(run)


def delete_chunk(chunk_id: int) -> None:
    def run(conn):
        conn.execute("DELETE FROM chunks WHERE id = ?", (chunk_id,))

    tx(run)


def replace_model_chunks(bv: str, rows: list[dict]) -> None:
    def run(conn):
        conn.execute(
            "DELETE FROM chunks WHERE bv = ? AND kind != 'note'",
            (bv,),
        )
        for row in rows:
            conn.execute(
                "INSERT INTO chunks(bv, kind, t, title, text) VALUES (?, ?, ?, ?, ?)",
                (bv, row["kind"], float(row.get("t") or 0), row.get("title") or "", row.get("text") or ""),
            )

    tx(run)


def _pack(vector: list[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def _unpack(blob: bytes) -> list[float]:
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob))


def store_embeddings(pairs: list[tuple[int, list[float]]]) -> None:
    def run(conn):
        for chunk_id, vector in pairs:
            conn.execute("UPDATE chunks SET embedding = ? WHERE id = ?", (_pack(vector), chunk_id))

    tx(run)


def missing_embeddings(bv: str) -> list[dict]:
    def run(conn):
        rows = conn.execute(
            "SELECT id, text FROM chunks WHERE bv = ? AND embedding IS NULL AND text != ''",
            (bv,),
        ).fetchall()
        return [dict(row) for row in rows]

    return tx(run)


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    na = math.sqrt(sum(a * a for a in left))
    nb = math.sqrt(sum(b * b for b in right))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _match_clause(query: str) -> str:
    return _CLEAN.sub(" ", query).strip()


def search(query: str, bv: str | None = None, limit: int = 8, exclude_kinds: list[str] | None = None, query_vector: list[float] | None = None) -> list[dict]:
    text = (query or "").strip()
    if not text and query_vector is None:
        return []
    exclude = set(exclude_kinds or [])

    def run(conn):
        lists: list[list[int]] = []
        match = _match_clause(text)
        if match:
            sql = """
                SELECT chunks.id AS id
                FROM chunks_fts
                JOIN chunks ON chunks.id = chunks_fts.rowid
                WHERE chunks_fts MATCH ?
            """
            args: list = [match]
            if bv:
                sql += " AND chunks.bv = ?"
                args.append(bv)
            sql += " LIMIT 20"
            try:
                rows = conn.execute(sql, args).fetchall()
                lists.append([row["id"] for row in rows])
            except Exception:
                lists.append([])
            like_sql = "SELECT id FROM chunks WHERE text LIKE ?"
            like_args: list = [f"%{match[:40]}%"]
            if bv:
                like_sql += " AND bv = ?"
                like_args.append(bv)
            like_sql += " LIMIT 20"
            rows = conn.execute(like_sql, like_args).fetchall()
            lists.append([row["id"] for row in rows])
        if query_vector is not None:
            vec_sql = "SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL"
            vec_args: list = []
            if bv:
                vec_sql += " AND bv = ?"
                vec_args.append(bv)
            scored = []
            for row in conn.execute(vec_sql, vec_args):
                score = _cosine(query_vector, _unpack(row["embedding"]))
                scored.append((score, row["id"]))
            scored.sort(reverse=True)
            lists.append([item_id for _score, item_id in scored[:20]])
        ranked = rrf([items for items in lists if items])
        if not ranked:
            return []
        found = []
        for chunk_id in ranked:
            row = conn.execute("SELECT * FROM chunks WHERE id = ?", (chunk_id,)).fetchone()
            if row is None or row["kind"] in exclude:
                continue
            found.append(
                {
                    "id": row["id"],
                    "bv": row["bv"],
                    "kind": row["kind"],
                    "t": row["t"],
                    "title": row["title"],
                    "text": row["text"],
                }
            )
            if len(found) >= limit:
                break
        return found

    return tx(run)


def nearby(bv: str, t: float, window: float = 60, limit: int = 4, exclude_kinds: list[str] | None = None) -> list[dict]:
    exclude = set(exclude_kinds or [])

    def run(conn):
        rows = conn.execute(
            """
            SELECT * FROM chunks
            WHERE bv = ? AND t >= ? AND t <= ?
            ORDER BY ABS(t - ?)
            LIMIT 12
            """,
            (bv, t - window, t + window, t),
        ).fetchall()
        found = []
        for row in rows:
            if row["kind"] in exclude:
                continue
            found.append(
                {
                    "id": row["id"],
                    "bv": row["bv"],
                    "kind": row["kind"],
                    "t": row["t"],
                    "title": row["title"],
                    "text": row["text"],
                }
            )
            if len(found) >= limit:
                break
        return found

    return tx(run)


def dump_embeddings_debug(blob: bytes) -> str:
    return json.dumps(_unpack(blob))
