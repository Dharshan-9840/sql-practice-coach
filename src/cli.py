"""Command-line practice loop.

Run it with:
    python -m src.cli

Why a CLI exists even though there is a web page: it is far quicker to test the
logic without a browser, and a program that only works inside a UI hides its
bugs.
"""

from __future__ import annotations

from typing import Any

from src.checker import (
    GradingResult,
    format_result,
    grade_query,
    load_questions,
)
from src.config import COLLEGE_DB_PATH, OLLAMA_MODEL
from src.db_setup import build_database, describe_schema
from src.hints import get_hint
from src.llm import LLMUnavailable, check_available
from src.progress import record_attempt


def _read_sql() -> str:
    """Read a query from the keyboard. Several lines allowed, empty line ends it."""
    print("Type your SQL (Enter on an empty line runs it, 'x' alone skips):")
    lines: list[str] = []
    while True:
        try:
            line = input("  sql> ")
        except EOFError:  # Ctrl+Z then Enter on Windows
            break
        if not lines and line.strip().lower() == "x":
            return ""
        if not line.strip():
            break
        lines.append(line)
    return "\n".join(lines)


def _show_hint(
    question: dict[str, Any],
    student_sql: str,
    outcome: str,
    schema: str,
    hints_used: int,
) -> None:
    """Ask for a hint and print it. Never prints the answer, even on failure."""
    level = min(hints_used, 3)  # the hint gets more specific each time
    print(f"\nAsking the local model for a level {level} hint...")
    try:
        hint = get_hint(
            question=question["question"],
            student_sql=student_sql,
            outcome=outcome,
            schema=schema,
            correct_sql=question["correct_sql"],
            level=level,
        )
        print(f"\nHINT: {hint}\n")
    except LLMUnavailable as exc:
        # The practice session must survive a missing AI model.
        print(f"\n(No hint available: {exc})\n")


def run_one_question(question: dict[str, Any], schema: str) -> bool:
    """Practise one question until it is correct or skipped. Returns was_correct."""
    print("\n" + "=" * 70)
    print(f"[{question['id']}] {question['topic']} | {question['difficulty']}")
    print("-" * 70)
    print(question["question"])
    print("=" * 70)

    hints_used = 0
    grading: GradingResult | None = None

    while True:
        sql = _read_sql()
        if not sql:
            print("Skipped.")
            if hints_used:
                record_attempt(question["id"], question["topic"], False, hints_used)
            return False

        grading = grade_query(question, sql)

        if grading.error:
            print(f"\nProblem: {grading.error}\n")
        else:
            print("\nYour result:")
            print(format_result(grading.student_result))
            print()

        if grading.is_correct:
            print("Correct!\n")
            record_attempt(question["id"], question["topic"], True, hints_used)
            return True

        print(f"Not correct yet. {grading.reason}\n")

        action = ""
        while action not in ("r", "h", "s"):
            action = input("Next: [r]etry  [h]int  [s]kip ? ").strip().lower()
        if action == "s":
            record_attempt(question["id"], question["topic"], False, hints_used)
            return False
        if action == "h":
            hints_used += 1
            _show_hint(question, sql, grading.outcome, schema, hints_used)
        # 'r' falls through to the SQL prompt again.


def main() -> None:
    if not COLLEGE_DB_PATH.exists():
        print("Practice database missing, building it now...\n")
        build_database()

    schema = describe_schema()
    questions = load_questions()

    ready, message = check_available(OLLAMA_MODEL)
    print(f"AI hints: {message}")
    if not ready:
        print("The tool works fine without hints; pressing 'h' will just say so.\n")

    attempted = 0
    correct_count = 0

    while True:
        print("\nQuestions:")
        for index, question in enumerate(questions, start=1):
            print(f"  {index:>2}. [{question['topic']}] {question['question'][:60]}...")
        print("   a. work through all questions in order")
        print("   q. quit")

        choice = input("\nPick one: ").strip().lower()
        if choice in ("q", "quit", "exit"):
            break

        if choice == "a":
            for question in questions:
                attempted += 1
                if run_one_question(question, schema):
                    correct_count += 1
            continue

        if not choice.isdigit() or not 1 <= int(choice) <= len(questions):
            print("Please type a number from the list, 'a', or 'q'.")
            continue

        attempted += 1
        if run_one_question(questions[int(choice) - 1], schema):
            correct_count += 1

    print(f"\nThis session: {correct_count} correct out of {attempted} question(s).")
    print("Progress is saved. For the full view run: python -m streamlit run src/app.py")


if __name__ == "__main__":
    main()
