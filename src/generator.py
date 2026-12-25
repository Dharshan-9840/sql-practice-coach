"""Ask the local model for a new practice question, then verify it before use.

The golden rule of this file: AI text is a suggestion, never a fact. A generated
question only reaches the question bank after (a) the JSON parses, (b) the SQL
passes the same safe runner students use, and (c) I approve it by hand.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from src.checker import QueryError, load_questions, run_query
from src.config import (
    COLLEGE_DB_PATH,
    GENERATION_STATS_PATH,
    OLLAMA_MODEL,
    PROMPTS_DIR,
    QUESTIONS_PATH,
)
from src.llm import LLMUnavailable, chat as ollama_chat

PROMPT_FILE = PROMPTS_DIR / "generate_v1.txt"

REQUIRED_KEYS = ("question", "topic", "difficulty", "correct_sql")

ChatFunction = Callable[[str, str], str]


class GenerationError(Exception):
    """Raised when the model reply cannot be turned into a usable question."""


# ---------------------------------------------------------------------------
# Prompt building
# ---------------------------------------------------------------------------
def build_generate_prompt(
    template: str,
    *,
    schema: str,
    topic: str,
    difficulty: str,
) -> str:
    filled = template
    for placeholder, value in (
        ("{schema}", schema),
        ("{topic}", topic),
        ("{difficulty}", difficulty),
    ):
        filled = filled.replace(placeholder, value)
    return filled


# ---------------------------------------------------------------------------
# Defensive parsing: models add chatter and code fences around their JSON
# ---------------------------------------------------------------------------
def extract_json_object(reply: str) -> dict[str, Any]:
    """Find the first {...} block in a model reply and parse it as JSON."""
    text = re.sub(r"```[a-zA-Z]*", "", reply or "").replace("```", "")
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        raise GenerationError("The model reply contained no JSON object.")
    raw = text[start : end + 1]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GenerationError(f"The model reply was not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise GenerationError("The model reply was JSON, but not a JSON object.")
    return data


def validate_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Check the four keys exist and hold non-empty text.

    Raises GenerationError with a message that says which key is at fault, so
    the fix (prompt or parser) is obvious.
    """
    cleaned: dict[str, Any] = {}
    for key in REQUIRED_KEYS:
        value = candidate.get(key)
        if not isinstance(value, str) or not value.strip():
            raise GenerationError(f"The generated question is missing a usable '{key}'.")
        cleaned[key] = value.strip()
    return cleaned


# ---------------------------------------------------------------------------
# Verification: the same walls a student query has to pass
# ---------------------------------------------------------------------------
def verify_candidate(
    candidate: dict[str, Any],
    db_path: Path | str = COLLEGE_DB_PATH,
) -> tuple[bool, str]:
    """Return (is_valid, message). A candidate is valid only if its SQL works.

    Checks, in order: it must be a single SELECT (enforced by run_query), it
    must not raise, and it must return at least one row.
    """
    try:
        result = run_query(candidate["correct_sql"], db_path)
    except QueryError as exc:
        return False, f"Rejected: {exc}"

    if result.row_count < 1:
        return False, "Rejected: the SQL runs but returns no rows, so there is no answer to check."

    return True, (
        f"Verified: {result.row_count} row(s) and {len(result.columns)} column(s)."
    )


# ---------------------------------------------------------------------------
# The full generate -> parse -> verify pipeline
# ---------------------------------------------------------------------------
def generate_candidate(
    *,
    schema: str,
    topic: str,
    difficulty: str,
    model: str = OLLAMA_MODEL,
    chat_fn: ChatFunction | None = None,
) -> dict[str, Any]:
    """Ask the model once and return a validated candidate dict.

    Raises LLMUnavailable if the model cannot be reached, or GenerationError if
    the reply cannot be used.
    """
    prompt = build_generate_prompt(
        Path(PROMPT_FILE).read_text(encoding="utf-8"),
        schema=schema,
        topic=topic,
        difficulty=difficulty,
    )
    caller: ChatFunction = chat_fn or ollama_chat
    reply = caller(prompt, model)
    return validate_candidate(extract_json_object(reply))


# ---------------------------------------------------------------------------
# Saving, with manual approval
# ---------------------------------------------------------------------------
def _next_generated_id(existing: list[dict[str, Any]]) -> str:
    """Give generated questions their own id range, so they are easy to spot."""
    numbers = [
        int(match.group(1))
        for question in existing
        if (match := re.fullmatch(r"gen-(\d+)", str(question.get("id", ""))))
    ]
    return f"gen-{(max(numbers) + 1) if numbers else 1:03d}"


def append_question(
    candidate: dict[str, Any],
    questions_path: Path | str = QUESTIONS_PATH,
) -> str:
    """Add an approved question to data/questions.json and return its new id."""
    path = Path(questions_path)
    questions = load_questions(path)

    # A generated question needs an order_matters flag for the checker. We can
    # guess it from the SQL: ORDER BY in the answer means order is part of it.
    order_matters = bool(re.search(r"\border\s+by\b", candidate["correct_sql"], re.IGNORECASE))

    question = {
        "id": _next_generated_id(questions),
        "question": candidate["question"],
        "topic": candidate["topic"],
        "difficulty": candidate["difficulty"],
        "correct_sql": candidate["correct_sql"],
        "order_matters": order_matters,
        "source": "ai-generated",
    }
    questions.append(question)

    # Write through a temporary file, then replace. If the program dies halfway
    # we lose the new question, not the whole question bank.
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(questions, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    return question["id"]


def record_generation_result(
    accepted: bool,
    stats_path: Path | str = GENERATION_STATS_PATH,
) -> dict[str, int]:
    """Count accepted vs rejected candidates, to measure how good the AI really is."""
    path = Path(stats_path)
    stats = {"generated": 0, "accepted": 0, "rejected": 0}
    if path.exists():
        try:
            stats.update(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            # A broken counter file must never stop the practice tool.
            pass

    stats["generated"] = int(stats.get("generated", 0)) + 1
    key = "accepted" if accepted else "rejected"
    stats[key] = int(stats.get(key, 0)) + 1

    path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    return stats


def load_stats(stats_path: Path | str = GENERATION_STATS_PATH) -> dict[str, int]:
    """Read the counters, or return zeros if nothing has been generated yet."""
    path = Path(stats_path)
    if not path.exists():
        return {"generated": 0, "accepted": 0, "rejected": 0}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"generated": 0, "accepted": 0, "rejected": 0}


__all__ = [
    "GenerationError",
    "LLMUnavailable",
    "append_question",
    "build_generate_prompt",
    "extract_json_object",
    "generate_candidate",
    "load_stats",
    "record_generation_result",
    "validate_candidate",
    "verify_candidate",
]
