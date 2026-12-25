"""Stage 1 acceptance test: every question in the bank must really work.

If someone (me, or the AI generator) adds a question whose correct_sql returns
zero rows or crashes, this test fails. That is the point.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.checker import load_questions, run_query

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
