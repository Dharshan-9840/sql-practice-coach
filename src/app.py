"""Streamlit page for the SQL Practice Coach.

Run it with:
    python -m streamlit run src/app.py

This file is the layout only. Every calculation is done by the modules in src/,
which are all testable without a browser.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# WHY this block exists: `streamlit run src/app.py` puts the *src* folder on
# sys.path, so "from src.checker import ..." would fail. Adding the project root
# first makes the imports below work the same way they do in the tests.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st  # noqa: E402 - must come after the sys.path fix

from src.checker import format_result, grade_query, load_questions  # noqa: E402
from src.config import COLLEGE_DB_PATH, OLLAMA_MODEL  # noqa: E402
from src.db_setup import build_database, describe_schema  # noqa: E402
from src.generator import (  # noqa: E402
    GenerationError,
    append_question,
    generate_candidate,
    load_stats,
    record_generation_result,
    verify_candidate,
)
from src.hints import get_hint  # noqa: E402
from src.llm import LLMUnavailable, check_available  # noqa: E402
from src.progress import (  # noqa: E402
    get_overall_stats,
    get_recent_attempts,
    get_topic_stats,
    init_progress_db,
    record_attempt,
)

TOPICS = [
    "SELECT / WHERE",
    "ORDER BY",
    "Aggregates",
    "GROUP BY / HAVING",
    "INNER JOIN",
    "LEFT JOIN",
]
DIFFICULTIES = ["easy", "medium", "hard"]


def ensure_databases() -> None:
    """Build what is missing on first start, so the page never opens broken."""
    if not COLLEGE_DB_PATH.exists():
        build_database()
    init_progress_db()


# ---------------------------------------------------------------------------
# Page 1: practice
# ---------------------------------------------------------------------------
def practice_page(questions: list[dict[str, Any]], schema: str) -> None:
    st.header("Practice")

    topic_filter = st.selectbox("Topic", ["All topics", *TOPICS])
    shown = [q for q in questions if topic_filter in ("All topics", q["topic"])]
    if not shown:
        st.info("No questions for this topic yet. Generate one on the 'Generate' page.")
        return

    labels = {q["id"]: f"[{q['difficulty']}] {q['question']}" for q in shown}
    question_id = st.selectbox("Question", list(labels), format_func=labels.get)
    question = next(q for q in shown if q["id"] == question_id)

    # When a different question is picked, forget the old attempt and its hints.
    if st.session_state.get("active_qid") != question_id:
        st.session_state["active_qid"] = question_id
        st.session_state["hints_used"] = 0
        st.session_state["hint"] = ""
        st.session_state["grading"] = None

    st.markdown(f"**{question['question']}**")
    with st.expander("Show the database schema"):
        st.code(schema, language="text")

    sql_text = st.text_area(
        "Your query",
        key=f"sql_{question_id}",
        height=140,
        placeholder="SELECT ...",
    )

    left, right = st.columns([1, 1])
    check_clicked = left.button("Check my answer", type="primary")
    hint_clicked = right.button("Give me a hint")

    if check_clicked:
        if not sql_text.strip():
            st.warning("Type a query first.")
        else:
            grading = grade_query(question, sql_text)
            st.session_state["grading"] = grading
            # Progress is stored with the number of hints used on this attempt.
            record_attempt(
                question_id,
                question["topic"],
                grading.is_correct,
                st.session_state.get("hints_used", 0),
            )

    if hint_clicked:
        if not sql_text.strip():
            st.warning("Type the query you have so far, then ask for a hint.")
        else:
            level = min(st.session_state.get("hints_used", 0) + 1, 3)
            st.session_state["hints_used"] = st.session_state.get("hints_used", 0) + 1
            try:
                st.session_state["hint"] = get_hint(
                    question=question["question"],
                    student_sql=sql_text,
                    outcome="The student asked for help before the result was checked.",
                    schema=schema,
                    correct_sql=question["correct_sql"],
                    level=level,
                )
            except LLMUnavailable as exc:
                st.session_state["hint"] = None
                st.warning(str(exc))

    if st.session_state.get("hint"):
        st.info(f"Hint (level {st.session_state.get('hints_used', 1)}): {st.session_state['hint']}")

    grading = st.session_state.get("grading")
    if grading is not None:
        if grading.is_correct:
            st.success("Correct!")
        elif grading.error:
            st.error(grading.error)
        else:
            st.error(f"Not correct. {grading.reason}")

        if grading.student_result is not None:
            st.caption(f"Your result ({grading.student_result.row_count} row(s))")
            st.code(format_result(grading.student_result, limit=20), language="text")


# ---------------------------------------------------------------------------
# Page 2: generate new questions with the local model
# ---------------------------------------------------------------------------
def generate_page(schema: str) -> None:
    st.header("Generate a new question")
    st.caption(
        "The local model suggests a question. Its SQL is then verified with the same "
        "safe runner students use. Nothing is saved without your approval."
    )

    topic = st.selectbox("Topic", TOPICS, key="gen_topic")
    difficulty = st.selectbox("Difficulty", DIFFICULTIES, index=1, key="gen_difficulty")

    if st.button("Generate a candidate"):
        try:
            candidate = generate_candidate(
                schema=schema, topic=topic, difficulty=difficulty
            )
            ok, message = verify_candidate(candidate)
            st.session_state["candidate"] = candidate
            st.session_state["candidate_ok"] = ok
            st.session_state["candidate_message"] = message
        except LLMUnavailable as exc:
            st.warning(str(exc))
        except GenerationError as exc:
            st.error(f"The model reply could not be used: {exc}")

    candidate = st.session_state.get("candidate")
    if candidate:
        is_valid = bool(st.session_state.get("candidate_ok"))
        st.markdown(f"**Question:** {candidate['question']}")
        st.code(candidate["correct_sql"], language="sql")
        if is_valid:
            st.success(st.session_state.get("candidate_message", "Verified."))
        else:
            st.error(st.session_state.get("candidate_message", "Rejected."))

        approve_col, reject_col = st.columns([1, 1])
        if approve_col.button("Approve and save", disabled=not is_valid):
            new_id = append_question(candidate)
            record_generation_result(True)
            st.session_state["candidate"] = None
            st.success(f"Saved as {new_id}. Reload the page to practise it.")
        if reject_col.button("Reject and discard"):
            record_generation_result(False)
            st.session_state["candidate"] = None
            st.info("Discarded. The counters recorded a rejection.")

    stats = load_stats()
    st.markdown("---")
    st.caption(
        f"Generated: {stats.get('generated', 0)} | "
        f"accepted: {stats.get('accepted', 0)} | "
        f"rejected: {stats.get('rejected', 0)}"
    )


# ---------------------------------------------------------------------------
# Page 3: my progress
# ---------------------------------------------------------------------------
def progress_page() -> None:
    st.header("My progress")
    totals = get_overall_stats()

    first, second, third = st.columns(3)
    first.metric("Attempts", totals["attempts"])
    second.metric("Correct", totals["correct"])
    third.metric("Hints used", totals["hints_used"])

    st.subheader("By topic")
    topic_rows = get_topic_stats()
    if topic_rows:
        st.dataframe(topic_rows, use_container_width=True)
    else:
        st.info("No attempts yet. Go and practise on the Practice page.")

    st.subheader("Last 20 attempts")
    recent = get_recent_attempts(20)
    if recent:
        st.dataframe(recent, use_container_width=True)


def main() -> None:
    # page_icon is left as a plain emoji on purpose: the ":material/..." form
    # only works in newer Streamlit versions, and we care about it working.
    st.set_page_config(page_title="SQL Practice Coach", page_icon="🗄️", layout="wide")
    ensure_databases()
    schema = describe_schema()

    st.sidebar.title("SQL Practice Coach")
    page = st.sidebar.radio("Go to", ["Practice", "Generate", "My progress"])

    ready, message = check_available(OLLAMA_MODEL)
    st.sidebar.caption(("Hints: " if ready else "Hints off: ") + message)

    questions = load_questions()
    if page == "Practice":
        practice_page(questions, schema)
    elif page == "Generate":
        generate_page(schema)
    else:
        progress_page()


main()
