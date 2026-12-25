"""Run a student's SQL safely, then compare the result with the expected one.

Two jobs live here, and they are deliberately separate:

1. run_query()   - "get me the rows, and do not let anything bad happen"
2. compare_results() - "are these two results the same answer?"

Why compare results instead of comparing SQL text: the same question can be
answered by many different correct queries. Only the result is a fair judge.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from src.config import COLLEGE_DB_PATH, MAX_ROWS, QUESTIONS_PATH

# Two floating point numbers that "should" be equal often differ in the last
# bits (0.1 + 0.2 != 0.3 in a computer). We therefore round before comparing.
FLOAT_DECIMALS = 6

# Words that must never appear as the first word of a student query.
FORBIDDEN_FIRST_WORDS = (
    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "create",
    "replace",
    "attach",
    "detach",
    "pragma",
    "vacuum",
    "reindex",
    "begin",
    "commit",
    "rollback",
)


class QueryError(Exception):
    """Raised when we refuse to run a query, or when SQLite reports an error.

    Why a custom exception: the caller needs one single thing to catch, and a
    message that is safe to show to a student.
    """


@dataclass(frozen=True)
class QueryResult:
    """The shape of a query answer: column names plus rows of values."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]

    @property
    def row_count(self) -> int:
        return len(self.rows)


@dataclass(frozen=True)
class ComparisonResult:
    is_correct: bool
    reason: str


@dataclass(frozen=True)
class GradingResult:
    """Everything the interface needs to show after one attempt."""

    is_correct: bool
    reason: str
    outcome: str  # short text we hand to the AI when asking for a hint
    student_result: QueryResult | None
    expected_result: QueryResult | None
    error: str | None


# ---------------------------------------------------------------------------
# Guards: cheap checks we can do before touching the database at all.
# ---------------------------------------------------------------------------
def _strip_comments(sql: str) -> str:
    """Remove -- line comments so a comment cannot hide a second statement."""
    kept_lines = []
    for line in sql.splitlines():
        if line.strip().startswith("--"):
            continue
        # Cut a trailing comment: "SELECT 1 -- note"
        code, marker, _comment = line.partition("--")
        kept_lines.append(code if marker else line)
    return "\n".join(kept_lines)


def _single_statement(sql: str) -> str:
    """Return the query text, or refuse if it is not one single statement."""
    text = _strip_comments(sql).strip()
    if not text:
        raise QueryError("The query is empty. Type a SELECT statement first.")

    # A single trailing semicolon is normal typing, so we allow exactly that.
    text = text.rstrip(";").strip()
    if ";" in text:
        raise QueryError("Only one statement is allowed, so please remove every ';' except an optional last one.")
    return text


def _assert_select_only(text: str) -> None:
    """Refuse anything that is not a plain SELECT.

    This is the first of three walls. Wall two is the read-only SQLite
    connection, wall three is SQLite's own parser. Defence in depth: if one
    wall is ever bypassed, the others still hold.
    """
    first_word = text.split(None, 1)[0].lower()
    if first_word in FORBIDDEN_FIRST_WORDS:
        raise QueryError(
            f"'{first_word.upper()}' is not allowed. Student queries may only read data, "
            "so the query has to start with SELECT."
        )
    if first_word != "select":
        raise QueryError(
            "The query must start with SELECT. "
            "(Reading data is allowed; changing data is not.)"
        )


# ---------------------------------------------------------------------------
# Running the query
# ---------------------------------------------------------------------------
def connect_read_only(db_path: Path | str = COLLEGE_DB_PATH) -> sqlite3.Connection:
    """Open the database so that writing is impossible, at the file level.

    'mode=ro' is why even a hidden write inside a SELECT cannot succeed: SQLite
    receives a read-only file handle. We build a file: URI because that is the
    documented way to ask SQLite for a mode.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        raise QueryError(
            f"Database not found at {db_path}. Build it first with: python -m src.db_setup"
        )
    uri = "file:///" + db_path.resolve().as_posix().lstrip("/") + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def run_query(
    sql: str,
    db_path: Path | str = COLLEGE_DB_PATH,
    max_rows: int = MAX_ROWS,
) -> QueryResult:
    """Run one SELECT and return its columns and rows.

    Raises QueryError with a readable message for every failure case:
    empty query, several statements, not a SELECT, SQL error, too many rows.
    """
    text = _single_statement(sql)
    _assert_select_only(text)

    conn = connect_read_only(db_path)
    try:
        cursor = conn.execute(text)
        # fetchmany asks for one row extra: if it comes back, we know the
        # result was too big without loading the whole thing into memory.
        fetched = cursor.fetchmany(max_rows + 1)
        if len(fetched) > max_rows:
            raise QueryError(
                f"That query returns more than {max_rows} rows. "
                "Add a WHERE or a LIMIT so the answer stays readable."
            )
        columns = tuple(description[0] for description in cursor.description or ())
        return QueryResult(columns=columns, rows=tuple(tuple(row) for row in fetched))
    except QueryError:
        raise
    except sqlite3.Error as exc:
        # SQLite's own wording is the best teaching feedback ("no such column").
        raise QueryError(f"SQLite error: {exc}") from exc
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Comparing two results
# ---------------------------------------------------------------------------
def _normalise_value(value: Any) -> Any:
    """Make values comparable: 10 and 10.0 should not count as different."""
    if isinstance(value, float):
        return round(value, FLOAT_DECIMALS)
    return value


def _normalise_rows(result: QueryResult) -> list[tuple[Any, ...]]:
    return [tuple(_normalise_value(value) for value in row) for row in result.rows]


def compare_results(
    expected: QueryResult,
    actual: QueryResult,
    order_matters: bool = False,
) -> ComparisonResult:
    """Decide whether the student's result is the same answer as ours."""
    # Column COUNT must match; column NAMES may differ because aliases are free.
    if len(actual.columns) != len(expected.columns):
        return ComparisonResult(
            False,
            f"Column count is wrong: the expected answer has {len(expected.columns)} "
            f"column(s), your query returned {len(actual.columns)}.",
        )

    expected_rows = _normalise_rows(expected)
    actual_rows = _normalise_rows(actual)

    if order_matters:
        if expected_rows == actual_rows:
            return ComparisonResult(True, "Correct.")
        # Point at the first row that differs: much more useful than "wrong".
        for index, (want, got) in enumerate(zip(expected_rows, actual_rows)):
            if want != got:
                return ComparisonResult(
                    False,
                    f"Right rows, wrong order: row {index + 1} should be {want!r}, "
                    f"but your query put {got!r} there.",
                )
        return ComparisonResult(
            False,
            f"Row count is wrong: expected {len(expected_rows)} row(s), got {len(actual_rows)}.",
        )

    # Order does not matter: compare as bags (multisets), so duplicates are
    # still caught. Sorting would lose duplicate counting; Counter does not.
    expected_bag = Counter(expected_rows)
    actual_bag = Counter(actual_rows)

    if expected_bag == actual_bag:
        return ComparisonResult(True, "Correct.")

    missing = list((expected_bag - actual_bag).elements())
    extra = list((actual_bag - expected_bag).elements())

    parts: list[str] = []
    if missing:
        parts.append(f"missing {len(missing)} row(s), for example {missing[0]!r}")
    if extra:
        parts.append(f"{len(extra)} unexpected row(s), for example {extra[0]!r}")
    if not missing and not extra:
        parts.append("the values are close but not equal")
    return ComparisonResult(False, "Wrong result: " + "; ".join(parts) + ".")


# ---------------------------------------------------------------------------
# Question bank helpers + the one function interfaces should call
# ---------------------------------------------------------------------------
def load_questions(path: Path | str = QUESTIONS_PATH) -> list[dict[str, Any]]:
    """Read data/questions.json (UTF-8, because Windows defaults differ)."""
    path = Path(path)
    with path.open(encoding="utf-8") as handle:
        questions = json.load(handle)
    if not isinstance(questions, list):
        raise ValueError(f"{path} should contain a JSON list of questions.")
    return questions


def grade_query(
    question: dict[str, Any],
    student_sql: str,
    db_path: Path | str = COLLEGE_DB_PATH,
) -> GradingResult:
    """Compare a student query against the correct_sql of one question.

    Never raises for a bad student query: a wrong query is a normal event, so
    the failure is returned as data (GradingResult) instead of an exception.
    """
    order_matters = bool(question.get("order_matters", False))

    try:
        student_result = run_query(student_sql, db_path)
    except QueryError as exc:
        return GradingResult(
            is_correct=False,
            reason=str(exc),
            outcome=f"The query could not run: {exc}",
            student_result=None,
            expected_result=None,
            error=str(exc),
        )

    expected_result = run_query(question["correct_sql"], db_path)
    comparison = compare_results(expected_result, student_result, order_matters)

    if comparison.is_correct:
        outcome = "The query is correct."
    else:
        outcome = (
            f"The query runs without error but the result is wrong. {comparison.reason}"
        )

    return GradingResult(
        is_correct=comparison.is_correct,
        reason=comparison.reason,
        outcome=outcome,
        student_result=student_result,
        expected_result=expected_result,
        error=None,
    )


def format_result(result: QueryResult, limit: int = 10) -> str:
    """Turn a QueryResult into aligned text, for the command line."""
    if result is None:
        return "(no result)"
    header = " | ".join(result.columns)
    lines = [header, "-" * len(header)]
    for row in result.rows[:limit]:
        lines.append(" | ".join("NULL" if value is None else str(value) for value in row))
    if result.row_count > limit:
        lines.append(f"... and {result.row_count - limit} more row(s)")
    if result.row_count == 0:
        lines.append("(no rows)")
    return "\n".join(lines)
