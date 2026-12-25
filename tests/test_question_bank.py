"""Stage 1 acceptance test: every question in the bank must really work.

If someone (me, or the AI generator) adds a question whose correct_sql returns
zero rows or crashes, this test fails. That is the point.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.checker import load_questions, run_query
from src.db_setup import table_summary

REQUIRED_KEYS = {"id", "question", "topic", "difficulty", "correct_sql"}
COVERED_TOPICS = {
    "SELECT / WHERE",
    "ORDER BY",
    "Aggregates",
    "GROUP BY / HAVING",
    "INNER JOIN",
    "LEFT JOIN",
}

QUESTIONS: list[dict[str, Any]] = load_questions()


@pytest.mark.parametrize("question", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_correct_sql_runs_and_returns_at_least_one_row(question: dict[str, Any], db_path: Path) -> None:
    result = run_query(question["correct_sql"], db_path)
    assert result.row_count >= 1, f"{question['id']} returns no rows"
    assert len(result.columns) >= 1


@pytest.mark.parametrize("question", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_question_has_all_required_fields(question: dict[str, Any]) -> None:
    assert REQUIRED_KEYS.issubset(question), f"{question['id']} is missing keys"
    assert isinstance(question["order_matters"], bool)


def test_every_planned_topic_is_covered() -> None:
    topics = {question["topic"] for question in QUESTIONS}
    assert COVERED_TOPICS.issubset(topics), COVERED_TOPICS - topics


def test_question_ids_are_unique() -> None:
    ids = [question["id"] for question in QUESTIONS]
    assert len(ids) == len(set(ids))


def test_bank_has_ten_questions() -> None:
    assert len(QUESTIONS) >= 10


def test_table_summary_describes_every_table(db_path: Path) -> None:
    summary = {table["name"]: table for table in table_summary(db_path)}

    assert set(summary) == {"departments", "students", "courses", "enrollments"}
    assert summary["students"]["rows"] == 10
    assert summary["enrollments"]["rows"] == 20
    column_names = {column["name"] for column in summary["students"]["columns"]}
    assert {"student_id", "full_name", "department_id"}.issubset(column_names)
