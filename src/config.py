"""Shared paths and settings.

Why a separate module: every other file needs to know *where* the data lives.
Keeping those paths in one place means we never repeat a path string, and we
can move the project folder without breaking anything.
"""

from __future__ import annotations

import os
from pathlib import Path

# Path(__file__) is ".../sql-practice-coach/src/config.py".
# .parent.parent walks up two folders to the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
PROMPTS_DIR = PROJECT_ROOT / "prompts"

COLLEGE_DB_PATH = DATA_DIR / "college.db"
QUESTIONS_PATH = DATA_DIR / "questions.json"

# The progress table lives in its own file on purpose: student queries open
# college.db in read-only mode, and mixing "never write" and "must write"
# rules inside one file is asking for trouble.
PROGRESS_DB_PATH = DATA_DIR / "progress.db"
GENERATION_STATS_PATH = DATA_DIR / "generation_stats.json"

# Any local Ollama model can be used. Override without editing code:
#   $env:OLLAMA_MODEL = "qwen2.5:3b"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

# How many rows we are willing to bring back from a student query.
MAX_ROWS = 200
