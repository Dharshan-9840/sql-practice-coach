"""Tests for the hint giver.

No test needs Ollama: we inject a fake chat function. That is why get_hint takes
a chat_fn parameter - tests must never depend on a running AI model.
"""

from __future__ import annotations

import pytest

from src.hints import (
    LLMUnavailable,
    build_prompt,
    get_hint,
    hint_reveals_answer,
    load_prompt,
    squash,
)

CORRECT_SQL = "SELECT full_name, cgpa FROM students WHERE cgpa > 8.0"

PROMPT_ARGS = {
    "question": "List students above 8.0 CGPA",
    "student_sql": "SELECT * FROM students",
    "outcome": "The query runs but the result is wrong.",
    "schema": "students(student_id INTEGER, full_name TEXT, cgpa REAL)",
}


def fake_chat(reply: str):
    """Build a chat function that always replies with the same text."""

    def _chat(_prompt: str, _model: str) -> str:
        return reply

    return _chat


# --------------------------------------------------------------------------
# The guard that stops the model giving away the answer
# --------------------------------------------------------------------------
def test_squash_removes_spacing_case_and_backticks() -> None:
    assert squash("SELECT  `a`\nFROM t") == "selectafromt"


def test_hint_that_is_the_answer_is_detected() -> None:
    hint = f"Just use: {CORRECT_SQL}"
    assert hint_reveals_answer(hint, CORRECT_SQL) is True


def test_answer_with_different_spacing_and_case_is_still_detected() -> None:
    hint = "``select full_name,  CGPA\n from students where cgpa>8.0``"
    assert hint_reveals_answer(hint, CORRECT_SQL) is True


def test_normal_sentence_hint_is_allowed() -> None:
    hint = "Check your WHERE clause: you are filtering on the wrong column."
    assert hint_reveals_answer(hint, CORRECT_SQL) is False


def test_partial_clause_is_allowed() -> None:
    """Naming a clause is a level-3 hint and is meant to be allowed."""
    assert hint_reveals_answer("Try adding WHERE cgpa > 8.0", CORRECT_SQL) is False


# --------------------------------------------------------------------------
# get_hint behaviour
# --------------------------------------------------------------------------
def test_get_hint_returns_the_model_reply() -> None:
    hint = get_hint(
        **PROMPT_ARGS,
        correct_sql=CORRECT_SQL,
        chat_fn=fake_chat("Think about which rows you want to keep."),
    )
    assert hint == "Think about which rows you want to keep."


def test_get_hint_asks_again_when_the_reply_reveals_the_answer() -> None:
    replies = iter([f"Here: {CORRECT_SQL}", "Look again at your WHERE filter."])

    def chat(_prompt: str, _model: str) -> str:
        return next(replies)

    hint = get_hint(**PROMPT_ARGS, correct_sql=CORRECT_SQL, chat_fn=chat)
    assert hint == "Look again at your WHERE filter."


def test_get_hint_gives_up_when_the_model_keeps_revealing() -> None:
    with pytest.raises(LLMUnavailable):
        get_hint(
            **PROMPT_ARGS,
            correct_sql=CORRECT_SQL,
            chat_fn=fake_chat(f"Sure: {CORRECT_SQL}"),
        )


def test_get_hint_gives_up_on_an_empty_reply() -> None:
    with pytest.raises(LLMUnavailable):
        get_hint(**PROMPT_ARGS, correct_sql=CORRECT_SQL, chat_fn=fake_chat("   "))


# --------------------------------------------------------------------------
# Prompt template
# --------------------------------------------------------------------------
def test_prompt_template_is_filled_in() -> None:
    prompt = build_prompt(load_prompt(), level=2, **PROMPT_ARGS)
    assert "{question}" not in prompt
    assert "students(student_id INTEGER" in prompt
    assert "level 2" in prompt
