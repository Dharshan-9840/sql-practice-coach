# SQL Practice Coach

A local practice tool for SQL. It gives me a question about a small college
database, runs my query safely, checks whether my **result** is right, and asks a
local AI model for a **hint** (never the full answer) when I am stuck.

Everything runs on my own machine. No paid APIs, no API keys.

## Why this exists

I am learning SQL and I wanted to practice without a human sitting next to me.
Existing sites either hide their answer-checking logic or cost money. This tool
is small enough that I can read every line, so I can explain it in a viva.

## What it does

1. **A practice question** about a college database (students, departments,
   courses, enrollments) — 10 hand-written questions across 6 topics.
2. **Runs your SQL safely** and grades the *result*, not the text. Your column
   names and spacing can differ; only the rows (and optionally the order) have to
   match.
3. **Gives an AI hint when stuck** — via a local model through Ollama. The hint
   is checked so it never contains the answer. If Ollama is not running the app
   still works; it just says it cannot reach the model.
4. **Generates new questions on request** — a local model proposes a question +
   reference SQL, and the app *verifies* that SQL actually runs and returns rows
   before offering it. Bad candidates are rejected and logged.
5. **Tracks progress** — attempts, correct answers and hints used per topic, kept
   in a small local SQLite file.

## Status

| Stage | What it adds | State |
|---|---|---|
| 0 | Project skeleton, venv, git | done |
| 1 | Database + questions.json | done |
| 2 | Result checker + tests | done |
| 3 | Local AI hints (Ollama) | done |
| 4 | AI question generator + verification | done |
| 5 | Streamlit app + progress tracker | done |
| 6 | Docs, write-up, optional embeddings | done (embeddings skipped on purpose) |

## How to install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Only three dependencies: `streamlit`, `ollama`, `pytest`. Everything else is in
the Python standard library (`sqlite3`, `json`, `pathlib`).

## How to build the database

The database file is generated, not committed, so it can always be rebuilt:

```powershell
python -m src.db_setup
```

This writes `data/college.db` with 4 departments, 10 students, 5 courses and 20
enrollments.

## How to run the app

```powershell
streamlit run src/app.py
```

Three pages in the sidebar:

- **Practice** — pick a topic/difficulty, write SQL, submit, get feedback, ask
  for a hint.
- **Generate** — ask the model for a new question; it is verified before use.
- **My progress** — attempts / correct / hints per topic.

### Optional: enable AI hints

Hints and question generation need a local model. Install
[Ollama](https://ollama.com/download), then:

```powershell
ollama pull llama3.2
ollama serve
```

If Ollama is off, the app still runs and simply reports that the model is
unreachable.

### Run one question in the terminal instead

```powershell
python -m src.cli
```

## How to test

```powershell
python -m pytest
```

74 tests. The whole suite runs with **no Ollama and no network**, because the
AI calls are injected as a fake function in the tests.

## Design notes

- **Three walls around student SQL.** A parser guard strips comments and allows a
  single statement that must start with `SELECT`/`WITH`; the SQLite connection is
  opened **read-only** via a `file:///...?mode=ro` URI; and SQLite itself parses
  the statement. Even if the first wall were bypassed, the file cannot be written.
- **Result comparison, not text matching.** Rows are compared as a multiset
  (`Counter`) so order does not matter unless a question says it does; floats are
  rounded before comparing; column *counts* must match but column *names* need not.
- **The answer never leaks.** The AI hint is normalized and checked for the
  reference SQL before it is shown; the app re-asks up to 3 times, then falls back
  to a generic hint.
- **AI output is verified, not trusted.** A generated question is only offered if
  its reference SQL passes the same safe-runner and returns at least one row.
- **Progress lives in a separate file** (`data/progress.db`) from the college data
  (`data/college.db`), so the read-only guarantee on the practice data is intact.

## What I learned

- **Grading the result, not the SQL text.** Two correct queries can look totally
  different. Comparing the *rows* (as a multiset, with floats rounded) is far more
  forgiving and more correct than string matching.
- **Read-only is a mode, not a promise.** Checking a string for `DROP` is weak.
  Opening SQLite with `?mode=ro` makes write attempts fail at the engine level —
  defence in depth beats a single clever regex.
- **AI needs a safety net.** Local models sometimes return the answer instead of a
  hint, or invent SQL that does not run. Both are handled: hints are screened, and
  generated SQL is executed and rejected if it fails.
- **Graceful degradation matters.** Designing the AI layer to raise a clear
  `LLMUnavailable` exception means the whole app stays usable with the model off,
  and tests never need a model.
- **Testability comes from design.** Passing the chat function in as an argument
  (`chat_fn=...`) is what let me test the AI code paths deterministically.

## Known limits

- The question bank is small (10 hand-written questions). The generator adds more
  but depends on a local model being installed.
- The AI hint quality depends on the model; a tiny model can still produce weak or
  slightly-off hints. The app only guarantees the hint does not contain the exact
  reference SQL.
- Generation verifies that the SQL runs and returns rows, but it cannot judge
  whether the question is *pedagogically good* — a human still has to curate.
- The college database is tiny and synthetic; it is for learning SQL, not a model
  of a real college.
- No vector database / semantic search yet. I decided to add it only after I have
  actually learned embeddings, to keep the project honest.

## Project layout

```
sql-practice-coach/
├── data/            # college.db, questions.json, progress.db (generated)
├── notes/           # one short write-up per stage
├── prompts/         # prompt templates for hints and generation
├── src/             # application code
│   ├── config.py        # paths + settings
│   ├── db_setup.py      # builds the college database
│   ├── checker.py       # safe SQL runner + result grading
│   ├── llm.py           # thin wrapper over Ollama
│   ├── hints.py         # hint generation + answer-leak guard
│   ├── generator.py     # question generation + verification
│   ├── progress.py      # progress tracking
│   ├── cli.py           # terminal version
│   └── app.py           # Streamlit UI
├── tests/           # pytest suite (74 tests)
├── README.md
└── requirements.txt
```
