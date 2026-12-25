"""Tests for the safe query runner and the result comparator.

The list of cases comes straight from the Stage 2 plan:
correct answer, wrong answer, syntax error, DROP TABLE attempt, same rows in a
different order, and a query returning extra columns.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.checker import (
    QueryError,
    QueryResult,
    compare_results,
    connect_read_only,
    grade_query,
    run_query,
)


# --------------------------------------------------------------------------
# 1. A correct query
# --------------------------------------------------------------------------
def test_correct_query_returns_the_expected_rows(db_path: Path) -> None:
    result = run_query("SELECT full_name, cgpa FROM students WHERE cgpa > 8.0", db_path)
    assert result.row_count == 5
    assert result.columns == ("full_name", "cgpa")


def test_correct_student_query_is_marked_correct(db_path: Path) -> None:
    question = {"correct_sql": "SELECT COUNT(*) FROM students", "order_matters": False}
    graded = grade_query(question, "SELECT COUNT(*) FROM students;", db_path)
    assert graded.is_correct is True
    assert graded.error is None


# --------------------------------------------------------------------------
# 2. A wrong answer (runs fine, wrong rows)
# --------------------------------------------------------------------------
def test_wrong_student_query_is_marked_incorrect(db_path: Path) -> None:
    question = {"correct_sql": "SELECT COUNT(*) FROM students", "order_matters": False}
    graded = grade_query(question, "SELECT COUNT(*) FROM students WHERE cgpa > 9", db_path)
    assert graded.is_correct is False
    assert graded.error is None  # no crash, just a different answer
    assert "Wrong result" in graded.reason


def test_extra_column_is_rejected(db_path: Path) -> None:
    question = {
        "correct_sql": "SELECT full_name FROM students WHERE student_id = 1",
        "order_matters": False,
    }
    graded = grade_query(question, "SELECT full_name, cgpa FROM students WHERE student_id = 1", db_path)
    assert graded.is_correct is False
    assert "Column count" in graded.reason


# --------------------------------------------------------------------------
# 3. A syntax error must be reported, never crash the program
# --------------------------------------------------------------------------
def test_syntax_error_is_reported_as_text(db_path: Path) -> None:
    graded = grade_query({"correct_sql": "SELECT COUNT(*) FROM students"}, "SELECT FROM", db_path)
    assert graded.is_correct is False
    assert graded.error is not None
    assert "SQLite error" in graded.error


def test_run_query_raises_query_error_on_bad_sql(db_path: Path) -> None:
    with pytest.raises(QueryError):
        run_query("SELECT no_such_column FROM students", db_path)


# --------------------------------------------------------------------------
# 4. Destructive statements must be blocked
# --------------------------------------------------------------------------
def test_drop_table_is_blocked(db_path: Path) -> None:
    with pytest.raises(QueryError) as excinfo:
        run_query("DROP TABLE students", db_path)
    assert "SELECT" in str(excinfo.value)
    # Proof it was blocked and not merely refused on paper: the data is intact.
    assert run_query("SELECT COUNT(*) FROM students", db_path).rows == ((10,),)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM students",
        "UPDATE students SET cgpa = 10",
        "INSERT INTO students (student_id) VALUES (99)",
        "ALTER TABLE students ADD COLUMN age INTEGER",
    ],
)
def test_writing_statements_are_blocked(sql: str, db_path: Path) -> None:
    with pytest.raises(QueryError):
        run_query(sql, db_path)


def test_two_statements_are_blocked(db_path: Path) -> None:
    with pytest.raises(QueryError) as excinfo:
        run_query("SELECT 1; DROP TABLE students", db_path)
    assert "one statement" in str(excinfo.value).lower()


def test_a_comment_cannot_smuggle_a_second_statement(db_path: Path) -> None:
    """Everything after -- is stripped, so a hidden DROP never reaches SQLite.

    This test first failed on purpose: SQLite happily reads 'SELECT 1 google' as
    "column 1 with the alias google", so the hidden text must be removed before
    the query is sent, not caught afterwards.
    """
    result = run_query("SELECT COUNT(*) FROM students -- ; DROP TABLE students", db_path)
    assert result.rows == ((10,),)
    # The table is still there, which is the point.
    assert run_query("SELECT COUNT(*) FROM students", db_path).rows == ((10,),)


def test_the_database_file_itself_is_read_only(db_path: Path) -> None:
    """Even if every parser guard failed, SQLite would still refuse the write."""
    conn = connect_read_only(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO students (student_id, roll_no, full_name, email, "
                         "department_id, admission_year, cgpa) VALUES (99,'X','X','x@x',1,2020,1.0)")
    finally:
        conn.close()


def test_too_many_rows_are_refused(db_path: Path) -> None:
    # 10 * 10 * 10 = 1000 rows without a JOIN, which trips the row limit.
    with pytest.raises(QueryError) as excinfo:
        run_query("SELECT a.student_id FROM students a, students b, students c", db_path)
    assert "LIMIT" in str(excinfo.value)


# --------------------------------------------------------------------------
# 5. Row order: ignored unless the question says otherwise
# --------------------------------------------------------------------------
def test_row_order_is_ignored_when_it_does_not_matter() -> None:
    expected = QueryResult(("n",), ((1,), (2,), (3,)))
    shuffled = QueryResult(("n",), ((3,), (1,), (2,)))
    assert compare_results(expected, shuffled, order_matters=False).is_correct is True


def test_row_order_is_checked_when_it_matters() -> None:
    expected = QueryResult(("n",), ((1,), (2,), (3,)))
    shuffled = QueryResult(("n",), ((3,), (1,), (2,)))
    result = compare_results(expected, shuffled, order_matters=True)
    assert result.is_correct is False
    assert "order" in result.reason.lower()


def test_duplicate_rows_are_counted_not_ignored() -> None:
    expected = QueryResult(("n",), ((1,), (1,), (2,)))
    actual = QueryResult(("n",), ((1,), (2,), (2,)))
    assert compare_results(expected, actual).is_correct is False


def test_column_names_may_differ_because_aliases_are_free() -> None:
    expected = QueryResult(("full_name",), (("Diya Nair",),))
    actual = QueryResult(("name",), (("Diya Nair",),))
    assert compare_results(expected, actual).is_correct is True


def test_float_totals_are_compared_with_a_tolerance() -> None:
    expected = QueryResult(("avg",), ((8.5,),))
    actual = QueryResult(("avg",), ((8.499999999999998,),))
    assert compare_results(expected, actual).is_correct is True


def test_the_right_answer_via_the_cli_style_entry_point(db_path: Path) -> None:
    """A joined query, to prove grade_query works on a multi-table answer."""
    question = {
        "correct_sql": (
            "SELECT s.full_name, COUNT(e.enrollment_id) FROM students s "
            "LEFT JOIN enrollments e ON e.student_id = s.student_id "
            "GROUP BY s.student_id, s.full_name ORDER BY s.full_name"
        ),
        "order_matters": True,
    }
    student_sql = (
        "SELECT st.full_name, COUNT(en.enrollment_id) FROM students AS st "
        "LEFT OUTER JOIN enrollments AS en ON en.student_id = st.student_id "
        "GROUP BY st.student_id, st.full_name ORDER BY st.full_name ASC"
    )
    assert grade_query(question, student_sql, db_path).is_correct is True
