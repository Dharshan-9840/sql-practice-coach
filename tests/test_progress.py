"""Tests for the progress table."""

from __future__ import annotations

from pathlib import Path

from src.progress import (
    get_overall_stats,
    get_recent_attempts,
    get_solved_question_ids,
    get_topic_stats,
    init_progress_db,
    record_attempt,
)


def test_progress_file_is_created(tmp_path: Path) -> None:
    path = init_progress_db(tmp_path / "progress.db")
    assert path.exists()


def test_attempts_are_counted_per_topic(tmp_path: Path) -> None:
    db = tmp_path / "progress.db"
    record_attempt("q01", "SELECT / WHERE", True, 0, db)
    record_attempt("q02", "SELECT / WHERE", False, 2, db)
    record_attempt("q10", "LEFT JOIN", True, 1, db)

    stats = {row["topic"]: row for row in get_topic_stats(db)}

    assert stats["SELECT / WHERE"]["attempts"] == 2
    assert stats["SELECT / WHERE"]["correct"] == 1
    assert stats["SELECT / WHERE"]["hints_used"] == 2
    assert stats["SELECT / WHERE"]["score_percent"] == 50.0
    assert stats["LEFT JOIN"]["correct"] == 1


def test_history_is_newest_first(tmp_path: Path) -> None:
    db = tmp_path / "progress.db"
    record_attempt("q01", "ORDER BY", False, 0, db)
    record_attempt("q02", "ORDER BY", True, 0, db)

    recent = get_recent_attempts(10, db)
    assert recent[0]["question_id"] == "q02"


def test_overall_totals_on_an_empty_database(tmp_path: Path) -> None:
    totals = get_overall_stats(tmp_path / "progress.db")
    assert totals == {"attempts": 0, "correct": 0, "hints_used": 0}


def test_same_question_can_be_attempted_many_times(tmp_path: Path) -> None:
    db = tmp_path / "progress.db"
    for _ in range(3):
        record_attempt("q05", "Aggregates", False, 1, db)
    assert get_overall_stats(db)["attempts"] == 3


def test_solved_ids_only_include_questions_answered_correctly(tmp_path: Path) -> None:
    db = tmp_path / "progress.db"
    record_attempt("q01", "SELECT / WHERE", False, 0, db)
    record_attempt("q01", "SELECT / WHERE", True, 0, db)
    record_attempt("q02", "ORDER BY", False, 0, db)

    solved = get_solved_question_ids(db)

    assert solved == {"q01"}
    assert get_solved_question_ids(tmp_path / "fresh.db") == set()
