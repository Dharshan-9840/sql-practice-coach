"""Ask the local AI model for a hint. Never for the answer.

Two safety ideas live here:

* Prompt rules  - the model is told it must not write a complete statement.
* Result guard  - we do not trust the prompt. If the reply still contains the
  correct SQL, we throw the reply away and ask again.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from src.config import OLLAMA_MODEL, PROMPTS_DIR
from src.llm import LLMUnavailable, chat as ollama_chat

PROMPT_FILE = PROMPTS_DIR / "hint_v1.txt"

# How many times we re-ask before giving up on a hint.
MAX_ATTEMPTS = 3
MIN_LEVEL = 1
MAX_LEVEL = 3

# Shortest text we treat as "the answer". Stops a nonsense match like "select 1".
MIN_ANSWER_LENGTH = 12

ChatFunction = Callable[[str, str], str]


def load_prompt(path: Path | str = PROMPT_FILE) -> str:
    """Read a prompt template from the prompts/ folder (UTF-8 for Windows)."""
    return Path(path).read_text(encoding="utf-8")


def build_prompt(
    template: str,
    *,
    question: str,
    student_sql: str,
    outcome: str,
    schema: str,
    level: int,
) -> str:
    """Fill the template placeholders.

    We use replace() instead of format(), because a prompt may contain curly
    braces that format() would try to interpret.
    """
    filled = template
    for placeholder, value in (
        ("{question}", question),
        ("{student_sql}", student_sql),
        ("{outcome}", outcome),
        ("{schema}", schema),
        ("{level}", str(level)),
    ):
        filled = filled.replace(placeholder, value)
    return filled


def squash(text: str) -> str:
    """Lowercase the text and remove every space, newline and backtick.

    Why: the model may write 'SELECT  full_name' or add backticks or change the
    case, and still be giving away the answer. Squashing removes all those
    differences in one step.
    """
    return re.sub(r"[\s`]+", "", text).lower()


def hint_reveals_answer(hint: str, correct_sql: str) -> bool:
    """True if the hint contains the correct query, ignoring case and spacing."""
    answer = squash(correct_sql).rstrip(";")
    if len(answer) < MIN_ANSWER_LENGTH:
        return False
    return answer in squash(hint).rstrip(";")


def get_hint(
    question: str,
    student_sql: str,
    outcome: str,
    schema: str,
    *,
    correct_sql: str | None = None,
    level: int = MIN_LEVEL,
    model: str = OLLAMA_MODEL,
    chat_fn: ChatFunction | None = None,
) -> str:
    """Return one short hint for the student.

    Raises LLMUnavailable if the model cannot be reached, or if it kept
    revealing the answer. The caller shows a message in that case; the practice
    session continues either way.
    """
    level = max(MIN_LEVEL, min(level, MAX_LEVEL))
    template = load_prompt()
    prompt = build_prompt(
        template,
        question=question,
        student_sql=student_sql,
        outcome=outcome,
        schema=schema,
        level=level,
    )

    caller: ChatFunction = chat_fn or ollama_chat
    last_reply = ""

    for _attempt in range(MAX_ATTEMPTS):
        last_reply = caller(prompt, model).strip()
        leaked = bool(correct_sql) and hint_reveals_answer(last_reply, correct_sql or "")
        if last_reply and not leaked:
            return last_reply
        # Re-ask, but make the broken rule impossible to miss.
        prompt += (
            "\n\nREMINDER: your previous reply broke rule 1 because it contained a "
            "complete SQL statement. Reply again using no SQL statement at all."
        )

    if not last_reply:
        raise LLMUnavailable("The local model returned an empty reply.")
    raise LLMUnavailable(
        "The local model kept writing the full query, so the hint was hidden. "
        "Try again, or lower the hint level."
    )
