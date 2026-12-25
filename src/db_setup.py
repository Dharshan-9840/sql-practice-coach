"""Build the practice database (data/college.db) from scratch.

Why this file exists
--------------------
The practice database is disposable. One command throws the old file away and
builds a fresh one, so:
  * the sample data can never drift away from the questions, and
  * we never have to commit a binary .db file to Git.

Run it with:
    python -m src.db_setup
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from src.config import COLLEGE_DB_PATH

# ---------------------------------------------------------------------------
# Schema. Read the FOREIGN KEY lines as "this column must be an id that exists
# in that other table". That is how we avoid storing the same fact twice
# (normal form): a student keeps only a department_id, never the department
# name, so renaming a department touches exactly one row.
# ---------------------------------------------------------------------------
SCHEMA_SQL = """
CREATE TABLE departments (
    department_id INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    building      TEXT
);

CREATE TABLE students (
    student_id     INTEGER PRIMARY KEY,
    roll_no        TEXT NOT NULL UNIQUE,
    full_name      TEXT NOT NULL,
    email          TEXT NOT NULL UNIQUE,
    department_id  INTEGER NOT NULL,
    admission_year INTEGER NOT NULL,
    cgpa           REAL,
    FOREIGN KEY (department_id) REFERENCES departments (department_id)
);

CREATE TABLE courses (
    course_id     INTEGER PRIMARY KEY,
    course_code   TEXT NOT NULL UNIQUE,
    title         TEXT NOT NULL,
    credits       INTEGER NOT NULL,
    department_id INTEGER NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments (department_id)
);

CREATE TABLE enrollments (
    enrollment_id INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL,
    course_id     INTEGER NOT NULL,
    semester      TEXT NOT NULL,
    grade         TEXT,
    FOREIGN KEY (student_id) REFERENCES students (student_id),
    FOREIGN KEY (course_id)  REFERENCES courses (course_id),
    UNIQUE (student_id, course_id, semester)
);
"""

DEPARTMENTS = [
    (1, "Computer Science", "Block A"),
    (2, "Electronics", "Block B"),
    (3, "Mechanical", "Block C"),
    (4, "Management", "Block D"),
]

# (student_id, roll_no, full_name, email, department_id, admission_year, cgpa)
STUDENTS = [
    (1, "CSE2201", "Aarav Sharma", "aarav@college.edu", 1, 2022, 8.6),
    (2, "CSE2202", "Diya Nair", "diya@college.edu", 1, 2022, 9.1),
    (3, "CSE2301", "Kabir Rao", "kabir@college.edu", 1, 2023, 7.8),
    (4, "ECE2201", "Meera Iyer", "meera@college.edu", 2, 2022, 8.2),
    (5, "ECE2301", "Rohan Gupta", "rohan@college.edu", 2, 2023, 6.9),
    (6, "ECE2302", "Sana Khan", "sana@college.edu", 2, 2023, 8.9),
    (7, "MEC2201", "Vikram Singh", "vikram@college.edu", 3, 2022, 7.4),
    (8, "MEC2301", "Ananya Das", "ananya@college.edu", 3, 2023, 8.0),
    (9, "MBA2401", "Ishaan Verma", "ishaan@college.edu", 4, 2024, 7.1),
    (10, "MBA2402", "Tara Menon", "tara@college.edu", 4, 2024, 8.4),
]

# (course_id, course_code, title, credits, department_id)
COURSES = [
    (1, "CS101", "Introduction to Programming", 4, 1),
    (2, "CS201", "Database Systems", 3, 1),
    (3, "EC101", "Digital Circuits", 4, 2),
    (4, "ME201", "Thermodynamics", 3, 3),
    (5, "MB101", "Principles of Management", 3, 4),
]

# (student_id, course_id, semester, grade)
# Two deliberate oddities, because practice data should contain real-world traps:
#   * Tara Menon (10) has NO enrollments -> needed by the LEFT JOIN question.
#   * Two enrollments have grade = NULL (course still running) -> AVG/COUNT
#     behave differently with NULL, which is a classic exam question.
ENROLLMENTS = [
    (1, 1, "2022-ODD", "A"),
    (1, 2, "2023-EVEN", "B+"),
    (2, 1, "2022-ODD", "A+"),
    (2, 2, "2023-EVEN", "A"),
    (2, 3, "2023-EVEN", "B"),
    (3, 1, "2023-ODD", "B"),
    (3, 2, "2024-EVEN", "C"),
    (3, 5, "2024-EVEN", "B+"),
    (4, 3, "2022-ODD", "A"),
    (4, 5, "2024-EVEN", "A"),
    (5, 3, "2023-ODD", "C"),
    (5, 4, "2023-ODD", "F"),
    (6, 3, "2023-ODD", "A+"),
    (6, 5, "2024-EVEN", "A"),
    (7, 1, "2022-ODD", "C"),
    (7, 4, "2022-ODD", "B"),
    (8, 4, "2023-ODD", "A"),
    (9, 5, "2024-ODD", "B"),
    (2, 5, "2025-EVEN", None),
    (1, 5, "2025-EVEN", None),
]


def build_database(db_path: Path | str = COLLEGE_DB_PATH) -> Path:
    """Delete the old database file and create a fresh one with sample data.

    Returns the path of the database that was written.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Start clean every time. A half-old database is the number one cause of
    # "my query gives weird answers" during practice.
    db_path.unlink(missing_ok=True)

    # 'with' closes the connection for us, even if something raises.
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.executemany(
            "INSERT INTO departments (department_id, name, building) VALUES (?, ?, ?)",
            DEPARTMENTS,
        )
        conn.executemany(
            """INSERT INTO students
               (student_id, roll_no, full_name, email, department_id, admission_year, cgpa)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            STUDENTS,
        )
        conn.executemany(
            """INSERT INTO courses
               (course_id, course_code, title, credits, department_id)
               VALUES (?, ?, ?, ?, ?)""",
            COURSES,
        )
        # enrollment_id is left out, so SQLite numbers the rows for us.
        conn.executemany(
            """INSERT INTO enrollments
               (student_id, course_id, semester, grade)
               VALUES (?, ?, ?, ?)""",
            ENROLLMENTS,
        )
        conn.commit()

    return db_path


def describe_schema(db_path: Path | str = COLLEGE_DB_PATH) -> str:
    """Return the table/column list as plain text, for AI prompts and help text.

    We read the real database instead of keeping a second copy of the schema in
    a string. Two copies always drift apart; one copy cannot.
    """
    lines: list[str] = []
    with sqlite3.connect(db_path) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
        for (table_name,) in tables:
            columns = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            # PRAGMA table_info gives (cid, name, type, notnull, dflt, pk)
            column_text = ", ".join(f"{col[1]} {col[2]}" for col in columns)
            lines.append(f"{table_name}({column_text})")
    return "\n".join(lines)


def row_counts(db_path: Path | str = COLLEGE_DB_PATH) -> dict[str, int]:
    """Small helper so the script can prove it really inserted data."""
    counts: dict[str, int] = {}
    with sqlite3.connect(db_path) as conn:
        for table in ("departments", "students", "courses", "enrollments"):
            (count,) = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            counts[table] = count
    return counts


def table_summary(db_path: Path | str = COLLEGE_DB_PATH) -> list[dict[str, Any]]:
    """Structured version of the schema, for the interactive table browser.

    describe_schema() returns one big string for AI prompts. The app instead
    needs to know each table separately, its columns and how many rows it holds,
    so it can draw a clickable list. Reading the real database keeps the two in
    sync automatically.
    """
    summary: list[dict[str, Any]] = []
    with sqlite3.connect(db_path) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
        for (table_name,) in tables:
            columns = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            (count,) = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
            summary.append(
                {
                    "name": table_name,
                    "rows": count,
                    # PRAGMA table_info gives (cid, name, type, notnull, dflt, pk)
                    "columns": [
                        {"name": col[1], "type": col[2], "pk": bool(col[5])}
                        for col in columns
                    ],
                }
            )
    return summary


if __name__ == "__main__":
    path = build_database()
    print(f"Fresh database written to: {path}")
    for table, count in row_counts(path).items():
        print(f"  {table:<12} {count} rows")
    print()
    print("Schema:")
    print(describe_schema(path))
