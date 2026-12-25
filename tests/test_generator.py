"""Tests for the question generator's parsing, verification and counters.

The model itself is never called here: only the code that must not trust it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.generator import (
    GenerationError,
    append_question,
    extract_json_object,
    generate_candidate,
    load_stats,
    record_generation_result,
    validate_candidate,
    verify_candidate,
)

GOOD_REPLY = json.dumps(
    {
        "question": "How many courses have 4 credits?",
        "topic": "Aggregates",
        "difficulty": "easy",
        "correct_sql": "SELECT COUNT(*) FROM courses WHERE credits = 4",
    }
)


# --------------------------------------------------------------------------
# Defensive parsing
# --------------------------------------------------------------------------
def test_plain_json_reply_parses() -> None:
    assert extract_json_object(GOOD_REPLY)["topic"] == "Aggregates"


def test_fenced_json_with_chatter_parses() -> None:
    reply = f"Sure! Here is your question:\n```json\n{GOOD_REPLY}\n```\nHope it helps."
    assert extract_json_object(reply)["difficulty"] == "easy"


def test_reply_without_json_raises() -> None:
    with pytest.raises(GenerationError):
        extract_json_object("I could not think of a question, sorry.")


def test_broken_json_raises() -> None:
    with pytest.raises(GenerationError):
        extract_json_object('{"question": "unclosed string, "topic": "x"}')


def test_missing_key_raises_with_the_key_name() -> None:
    with pytest.raises(GenerationError) as excinfo:
        validate_candidate({"question": "q", "topic": "t", "difficulty": "easy"})
    assert "correct_sql" in str(excinfo.value)


def test_empty_value_raises() -> None:
    with pytest.raises(GenerationError):
        validate_candidate(
            {"question": "  ", "topic": "t", "difficulty": "easy", "correct_sql": "SELECT 1"}
        )


# --------------------------------------------------------------------------
# Verification: AI SQL is treated exactly like a student query
# --------------------------------------------------------------------------
def test_valid_candidate_is_verified(db_path: Path) -> None:
    ok, message = verify_candidate(
        {
            "question": "How many courses have 4 credits?",
            "topic": "Aggregates",
            "difficulty": "easy",
            "correct_sql": "SELECT COUNT(*) FROM courses WHERE credits = 4",
        },
        db_path,
    )
    assert ok is True
    assert "Verified" in message


def test_candidate_that_writes_is_rejected(db_path: Path) -> None:
    ok, message = verify_candidate(
        {
            "question": "bad",
            "topic": "t",
            "difficulty": "easy",
            "correct_sql": "DROP TABLE students",
        },
        db_path,
    )
    assert ok is False
    assert "SELECT" in message


def test_candidate_with_empty_result_is_rejected(db_path: Path) -> None:
    ok, message = verify_candidate(
        {
            "question": "bad",
            "topic": "t",
            "difficulty": "easy",
            "correct_sql": "SELECT * FROM students WHERE cgpa > 99",
        },
        db_path,
    )
    assert ok is False
    assert "no rows" in message


def test_generate_candidate_uses_the_injected_chat_function() -> None:
    def chat(_prompt: str, _model: str) -> str:
        return GOOD_REPLY

    candidate = generate_candidate(schema="students(id INTEGER)", topic="Aggregates",
                                  difficulty="easy", chat_fn=chat)
    assert candidate["correct_sql"].startswith("SELECT")


# --------------------------------------------------------------------------
# Manual approval writes to the bank
# --------------------------------------------------------------------------
def test_approving_a_question_appends_it_with_a_generated_id(tmp_path: Path) -> None:
    bank = tmp_path / "questions.json"
    bank.write_text("[]", encoding="utf-8")

    candidate = validate_candidate(json.loads(GOOD_REPLY))
    new_id = append_question(candidate, bank)

    saved = json.loads(bank.read_text(encoding="utf-8"))
    assert new_id == "gen-001"
    assert saved[0]["id"] == "gen-001"
    assert saved[0]["source"] == "ai-generated"
    assert saved[0]["order_matters"] is False


def test_approving_detects_order_by_in_generated_sql(tmp_path: Path) -> None:
    bank = tmp_path / "questions.json"
    bank.write_text("[]", encoding="utf-8")

    candidate = {
        "question": "Sorted list",
        "topic": "ORDER BY",
        "difficulty": "easy",
        "correct_sql": "SELECT full_name FROM students ORDER BY full_name",
    }
    append_question(candidate, bank)
    saved = json.loads(bank.read_text(encoding="utf-8"))
    assert saved[0]["order_matters"] is True


# --------------------------------------------------------------------------
# Counters: how reliable was the AI, really?
# --------------------------------------------------------------------------
def test_generation_counters_are_kept(tmp_path: Path) -> None:
    stats_file = tmp_path / "stats.json"
    record_generation_result(True, stats_file)
    record_generation_result(False, stats_file)
    stats = record_generation_result(False, stats_file)

    assert stats == {"generated": 3, "accepted": 1, "rejected": 2}
    assert load_stats(stats_file)["rejected"] == 2


def test_a_broken_counter_file_does_not_crash(tmp_path: Path) -> None:
    stats_file = tmp_path / "stats.json"
    stats_file.write_text("not json at all", encoding="utf-8")
    assert record_generation_result(True, stats_file)["accepted"] == 1


def test_missing_counter_file_reads_as_zero(tmp_path: Path) -> None:
    assert load_stats(tmp_path / "nothing_here.json")["generated"] == 0
