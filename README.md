# SQL Practice Coach

A local practice tool for SQL. It gives me a question about a small college
database, runs my query safely, checks whether my **result** is right, and asks a
local AI model for a **hint** (never the full answer) when I am stuck.

Everything runs on my own machine. No paid APIs, no API keys.

## Status

| Stage | What it adds | State |
|---|---|---|
| 0 | Project skeleton, venv, git | in progress |
| 1 | Database + questions.json | not started |
| 2 | Result checker + tests | not started |
| 3 | Local AI hints (Ollama) | not started |
| 4 | AI question generator + verification | not started |
| 5 | Streamlit app + progress tracker | not started |
| 6 | Docs, write-up, optional embeddings | not started |

## How to install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## How to run

```powershell
python src\hello.py
```

## How to test

```powershell
python -m pytest
```

## What I learned

_(To be filled in as I go. One short entry per stage.)_

## Known limits

_(To be filled in at Stage 6.)_
