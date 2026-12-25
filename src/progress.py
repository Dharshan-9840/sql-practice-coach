"""Store my practice attempts and report my progress.

Why a separate database file: the college database is opened READ-ONLY for
student queries. My own history must be written, so it lives in its own file
where writing is normal and expected.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import PROGRESS_DB_PATH

PROGRESS_SCHEMA = """
CREATE TABLE IF NOT EXISTS progress (
    progress_id INTEGER PRIMARY KEY,
    question_id TEXT NOT NULL,
    topic       TEXT NOT NULL,
    timestamp   TEXT NOT NULL,
    was_correct INTEGER NOT NULL,
    hints_used  INTEGER NOT NULL DEFAULT 0
);
"""


def init_progress_db(db_path: Path | str = PROGRESS_DB_PATH) -> Path:
    """Create the progress file and table if they do not exist yet.

    'IF NOT EXISTS' is why this is safe to call on every program start: unlike
    the practice database, my history must never be wiped.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(PROGRESS_SCHEMA)
        conn.commit()
    return db_path


def record_attempt(
    question_id: str,
    topic: str,
    was_correct: bool,
    hints_used: int = 0,
    db_path: Path | str = PROGRESS_DB_PATH,
) -> None:
    """Save one attempt. Parameters are placeholders (?), never string joins."""
    db_path = init_progress_db(db_path)
    timestamp = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """INSERT INTO progress (question_id, topic, timestamp, was_correct, hints_used)
               VALUES (?, ?, ?, ?, ?)""",
            (str(question_id), topic, timestamp, 1 if was_correct else 0, int(hints_used)),
        )
        conn.commit()


def get_topic_stats(db_path: Path | str = PROGRESS_DB_PATH) -> list[dict[str, Any]]:
    """Per topic: how many attempts, how many correct, how many hints.

    SUM(was_correct) works because correct is stored as 1 and wrong as 0.
    """
    db_path = init_progress_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """SELECT topic,
                      COUNT(*)                      AS attempts,
                      SUM(was_correct)              AS correct,
                      SUM(hints_used)               AS hints_used,
                      ROUND(100.0 * SUM(was_correct) / COUNT(*), 1) AS score_percent
               FROM progress
               GROUP BY topic
               ORDER BY topic"""
        ).fetchall()
    return [dict(row) for row in rows]


def get_recent_attempts(
    limit: int = 20,
    db_path: Path | str = PROGRESS_DB_PATH,
) -> list[dict[str, Any]]:
    """The newest attempts first, for the 'what did I do today' view."""
    db_path = init_progress_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """SELECT question_id, topic, timestamp, was_correct, hints_used
               FROM progress
               ORDER BY progress_id DESC
               LIMIT ?""",
            (int(limit),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_overall_stats(db_path: Path | str = PROGRESS_DB_PATH) -> dict[str, int]:
    """One line of totals, for the top of the progress page."""
    db_path = init_progress_db(db_path)
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """SELECT COUNT(*) AS attempts,
                      COALESCE(SUM(was_correct), 0) AS correct,
                      COALESCE(SUM(hints_used), 0)  AS hints_used
               FROM progress"""
        ).fetchone()
    return {"attempts": row[0], "correct": row[1], "hints_used": row[2]}


def get_solved_question_ids(db_path: Path | str = PROGRESS_DB_PATH) -> set[str]:
    """Question ids that have been answered correctly at least once.

    The Practice page marks those with a tick, so the learner can see at a
    glance which questions are still open without loading the whole history.
    """
    db_path = init_progress_db(db_path)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT question_id FROM progress WHERE was_correct = 1"
        ).fetchall()
    return {row[0] for row in rows}
