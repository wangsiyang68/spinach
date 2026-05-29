"""
SQLite persistence layer.

Schema:
  sessions              – one row per evaluation session
  dataset_entries       – the uploaded prompts
  rubrics               – versioned rubrics (one per generate/refine cycle)
  score_results         – judge scores tied to a rubric version
  conversation_messages – chat history (context = 'main' or 'feedback')
"""
from __future__ import annotations
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Dict, Generator, List, Optional, Tuple

from app.config import DB_PATH
from app.models import DatasetEntry, Rubric, ScoreResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id  TEXT PRIMARY KEY,
    dataset_name TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'chatting'
);

CREATE TABLE IF NOT EXISTS dataset_entries (
    id         TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    prompt     TEXT NOT NULL,
    metadata   TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (id, session_id)
);

CREATE TABLE IF NOT EXISTS rubrics (
    rubric_id   TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL REFERENCES sessions(session_id),
    version     INTEGER NOT NULL DEFAULT 1,
    rubric_json TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS score_results (
    result_id        TEXT PRIMARY KEY,
    session_id       TEXT NOT NULL REFERENCES sessions(session_id),
    rubric_id        TEXT NOT NULL REFERENCES rubrics(rubric_id),
    entry_id         TEXT NOT NULL,
    score            INTEGER NOT NULL,
    criterion_scores TEXT NOT NULL DEFAULT '{}',
    explanation      TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    context    TEXT NOT NULL DEFAULT 'main',
    role       TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


@contextmanager
def _conn() -> Generator[sqlite3.Connection, None, None]:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_db() -> None:
    with _conn() as con:
        con.executescript(_SCHEMA)


# ── Sessions ───────────────────────────────────────────────────────────────────

def create_session(dataset_name: str) -> str:
    sid = str(uuid.uuid4())
    with _conn() as con:
        con.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?)",
            (sid, dataset_name, datetime.utcnow().isoformat(), "chatting"),
        )
    return sid


def get_session(session_id: str) -> Optional[Dict]:
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        return dict(row) if row else None


def update_status(session_id: str, status: str) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE sessions SET status = ? WHERE session_id = ?", (status, session_id)
        )


# ── Entries ────────────────────────────────────────────────────────────────────

def save_entries(session_id: str, entries: List[DatasetEntry]) -> None:
    with _conn() as con:
        con.executemany(
            "INSERT INTO dataset_entries VALUES (?, ?, ?, ?)",
            [(e.id, session_id, e.prompt, json.dumps(e.metadata)) for e in entries],
        )


def get_entries(session_id: str) -> List[DatasetEntry]:
    with _conn() as con:
        rows = con.execute(
            "SELECT id, prompt, metadata FROM dataset_entries WHERE session_id = ?",
            (session_id,),
        ).fetchall()
    return [
        DatasetEntry(id=r["id"], prompt=r["prompt"], metadata=json.loads(r["metadata"]))
        for r in rows
    ]


# ── Rubrics ────────────────────────────────────────────────────────────────────

def save_rubric(session_id: str, rubric: Rubric) -> str:
    rid = str(uuid.uuid4())
    with _conn() as con:
        row = con.execute(
            "SELECT MAX(version) AS v FROM rubrics WHERE session_id = ?", (session_id,)
        ).fetchone()
        version = (row["v"] or 0) + 1
        con.execute(
            "INSERT INTO rubrics VALUES (?, ?, ?, ?, ?)",
            (rid, session_id, version, rubric.model_dump_json(), datetime.utcnow().isoformat()),
        )
    return rid


def get_latest_rubric(session_id: str) -> Optional[Tuple[str, Rubric]]:
    with _conn() as con:
        row = con.execute(
            "SELECT rubric_id, rubric_json FROM rubrics WHERE session_id = ? ORDER BY version DESC LIMIT 1",
            (session_id,),
        ).fetchone()
    if row is None:
        return None
    return row["rubric_id"], Rubric.model_validate_json(row["rubric_json"])


# ── Score results ──────────────────────────────────────────────────────────────

def save_results(session_id: str, rubric_id: str, results: List[ScoreResult]) -> None:
    with _conn() as con:
        con.executemany(
            "INSERT INTO score_results VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    str(uuid.uuid4()),
                    session_id,
                    rubric_id,
                    r.entry_id,
                    r.score,
                    json.dumps(r.criterion_scores),
                    r.explanation,
                )
                for r in results
            ],
        )


def get_results(session_id: str, rubric_id: str) -> List[ScoreResult]:
    with _conn() as con:
        rows = con.execute(
            """
            SELECT sr.entry_id, de.prompt, sr.score, sr.criterion_scores, sr.explanation
            FROM score_results sr
            JOIN dataset_entries de
              ON sr.entry_id = de.id AND sr.session_id = de.session_id
            WHERE sr.session_id = ? AND sr.rubric_id = ?
            ORDER BY sr.score DESC
            """,
            (session_id, rubric_id),
        ).fetchall()
    return [
        ScoreResult(
            entry_id=r["entry_id"],
            prompt=r["prompt"],
            score=r["score"],
            criterion_scores=json.loads(r["criterion_scores"]),
            explanation=r["explanation"],
        )
        for r in rows
    ]


def get_latest_run_id(session_id: str) -> Optional[str]:
    """Return the rubric_id of the most recent evaluation run."""
    with _conn() as con:
        row = con.execute(
            """
            SELECT r.rubric_id
            FROM rubrics r
            WHERE r.session_id = ?
              AND EXISTS (
                SELECT 1 FROM score_results sr
                WHERE sr.rubric_id = r.rubric_id
              )
            ORDER BY r.version DESC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()
    return row["rubric_id"] if row else None


# ── Conversation ───────────────────────────────────────────────────────────────

def add_message(session_id: str, role: str, content: str, context: str = "main") -> None:
    with _conn() as con:
        con.execute(
            "INSERT INTO conversation_messages (session_id, context, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, context, role, content, datetime.utcnow().isoformat()),
        )


def get_history(session_id: str, context: str = "main") -> List[Dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT role, content FROM conversation_messages WHERE session_id = ? AND context = ? ORDER BY id",
            (session_id, context),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in rows]
