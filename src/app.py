"""Streamlit page for the SQL Practice Coach.

Run it with:
    python -m streamlit run src/app.py

This file is the layout only. Every calculation is done by the modules in src/,
which are all testable without a browser.

The interface is deliberately dashboard-like and interactive: a dark gradient
backdrop, frosted "glass" cards, inline SVG charts, a clickable table browser in
the sidebar, a question navigator, a one-click SQL formatter and side-by-side
"your output" vs "expected output" tables. Everything is plain CSS + HTML
injected with st.markdown, so there is no extra dependency to install.
"""

from __future__ import annotations

import html
import re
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

from src.checker import QueryResult, format_result, grade_query, load_questions  # noqa: E402
from src.config import COLLEGE_DB_PATH, OLLAMA_MODEL  # noqa: E402
from src.db_setup import build_database, describe_schema, table_summary  # noqa: E402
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
    get_solved_question_ids,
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


# ---------------------------------------------------------------------------
# Small inline SVG icons. They use currentColor so CSS controls their colour.
# ---------------------------------------------------------------------------
_SVG_OPEN = (
    '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
)
_ICON_TREND = _SVG_OPEN + '<path d="M3 17l5-5 4 3 8-8"/><path d="M15 7h6v6"/></svg>'
_ICON_BARS = _SVG_OPEN + '<path d="M5 20V10"/><path d="M11 20V4"/><path d="M17 20v-7"/><path d="M22 20H2"/></svg>'
_ICON_BULB = _SVG_OPEN + '<path d="M9 18h6"/><path d="M10 21h4"/><path d="M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.4 1 2.5h6c0-1.1.3-1.8 1-2.5A6 6 0 0 0 12 3z"/></svg>'
_ICON_SPARKLE = _SVG_OPEN + '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/></svg>'
_ICON_CHECK = _SVG_OPEN + '<path d="M20 6L9 17l-5-5"/></svg>'


# ---------------------------------------------------------------------------
# Tiny chart builders. Returning SVG keeps the page dependency-free.
# ---------------------------------------------------------------------------
def _sparkline(values: list[float], uid: str = "s") -> str:
    """A smooth-ish line with a soft fill under it, like the reference cards."""
    pts = [float(v) for v in values]
    if not pts:
        pts = [0.0, 0.0]
    if len(pts) == 1:
        pts = pts * 2

    w, h = 220.0, 58.0
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1.0
    step = w / (len(pts) - 1)

    coords = []
    for i, v in enumerate(pts):
        x = i * step
        y = h - (v - lo) / span * (h - 10) - 5
        coords.append((x, y))

    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = f"0.0,{h:.0f} " + line + f" {w:.0f},{h:.0f}"
    last_x, last_y = coords[-1]

    return (
        f'<svg viewBox="0 0 {w:.0f} {h:.0f}" width="100%" height="{h:.0f}" preserveAspectRatio="none">'
        f'<defs><linearGradient id="sg{uid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="#8fb6ff" stop-opacity="0.45"/>'
        f'<stop offset="100%" stop-color="#8fb6ff" stop-opacity="0"/>'
        f"</linearGradient></defs>"
        f'<polygon points="{area}" fill="url(#sg{uid})"/>'
        f'<polyline points="{line}" fill="none" stroke="#9cc0ff" stroke-width="2.5" '
        f'stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="3.2" fill="#ffffff"/>'
        f"</svg>"
    )


def _bars(values: list[float], uid: str = "b") -> str:
    """A row of rounded bars, tallest value fully opaque."""
    vals = [float(v) for v in values] or [0.0]
    w, h = 220.0, 58.0
    n = len(vals)
    gap = 6.0
    bar_w = (w - gap * (n - 1)) / n
    hi = max(vals) or 1.0

    bars = []
    for i, v in enumerate(vals):
        bar_h = max(3.0, (v / hi) * (h - 6))
        x = i * (bar_w + gap)
        y = h - bar_h
        opacity = 0.45 + 0.55 * (v / hi)
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
            f'rx="4" fill="url(#bg{uid})" opacity="{opacity:.2f}"/>'
        )

    return (
        f'<svg viewBox="0 0 {w:.0f} {h:.0f}" width="100%" height="{h:.0f}" preserveAspectRatio="none">'
        f'<defs><linearGradient id="bg{uid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="#c4b5fd"/><stop offset="100%" stop-color="#6d8bff"/>'
        f"</linearGradient></defs>" + "".join(bars) + "</svg>"
    )


def _donut(percent: float, size: int = 72) -> str:
    """A single-value ring with the percentage written in the middle."""
    value = max(0.0, min(100.0, float(percent)))
    r = 26.0
    circumference = 2 * 3.141592653589793 * r
    dash = circumference * value / 100.0

    return (
        f'<svg viewBox="0 0 64 64" width="{size}" height="{size}">'
        f'<defs><linearGradient id="dgrad" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#c4b5fd"/><stop offset="100%" stop-color="#6d8bff"/>'
        f"</linearGradient></defs>"
        f'<circle cx="32" cy="32" r="{r:.0f}" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="8"/>'
        f'<circle cx="32" cy="32" r="{r:.0f}" fill="none" stroke="url(#dgrad)" stroke-width="8" '
        f'stroke-linecap="round" stroke-dasharray="{dash:.1f} {circumference - dash:.1f}" '
        f'transform="rotate(-90 32 32)"/>'
        f'<text x="32" y="36" text-anchor="middle" fill="#ffffff" font-size="14" '
        f'font-weight="700">{int(round(value))}%</text>'
        f"</svg>"
    )


def _rolling_accuracy(flags: list[int]) -> list[float]:
    """Accuracy over a moving window of the 5 most recent attempts, in order."""
    out: list[float] = []
    for i in range(len(flags)):
        window = flags[max(0, i - 4) : i + 1]
        out.append(100.0 * sum(window) / len(window))
    return out


# ---------------------------------------------------------------------------
# SQL formatter: uppercase keywords and put each clause on its own line.
# ---------------------------------------------------------------------------
_CLAUSES = [
    "inner join",
    "left join",
    "right join",
    "cross join",
    "full join",
    "group by",
    "order by",
    "union all",
    "union",
    "select",
    "from",
    "where",
    "having",
    "limit",
    "join",
]
_CLAUSE_RE = re.compile(
    r"\s*\b(" + "|".join(re.escape(clause) for clause in _CLAUSES) + r")\b",
    flags=re.IGNORECASE,
)
_KEYWORDS = [
    "and", "or", "on", "as", "not", "null", "is", "in", "between", "like",
    "distinct", "asc", "desc", "count", "sum", "avg", "min", "max", "round",
]
_KEYWORD_RE = re.compile(
    r"\b(" + "|".join(_KEYWORDS) + r")\b", flags=re.IGNORECASE
)


def _format_sql(sql: str) -> str:
    """A friendly formatter, not a real parser: good enough for practice queries."""
    if not sql.strip():
        return sql
    text = _CLAUSE_RE.sub(lambda m: "\n" + m.group(1).upper(), sql.strip())
    text = _KEYWORD_RE.sub(lambda m: m.group(1).upper(), text)
    return text.strip()


def _format_callback(widget_key: str) -> None:
    """Button callback: runs before the rerun, so editing the widget is allowed."""
    st.session_state[widget_key] = _format_sql(st.session_state.get(widget_key, ""))


# ---------------------------------------------------------------------------
# The look. One big stylesheet, injected once per run.
# ---------------------------------------------------------------------------
APP_CSS = """
<style>
/* ---------- base backdrop ---------- */
.stApp { background: transparent !important; }
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(1100px 720px at 88% -12%, rgba(124,92,255,0.50), transparent 60%),
    radial-gradient(950px 720px at 4% 114%, rgba(56,110,255,0.42), transparent 60%),
    radial-gradient(760px 560px at 56% 46%, rgba(255,110,196,0.10), transparent 72%),
    linear-gradient(155deg, #080d1e 0%, #0b1130 48%, #070b19 100%);
  background-attachment: fixed;
}
[data-testid="stHeader"], [data-testid="stToolbar"] { background: transparent !important; }
[data-testid="stDecoration"] { display: none !important; }
.block-container { padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1180px; }

h1, h2, h3, h4, h5 { color: #f3f6ff; letter-spacing: -0.02em; }
p, span, label, li, .stMarkdown { color: #cfd8f7; }
a { color: #9db4ff; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, rgba(23,29,62,0.88), rgba(11,15,34,0.94)) !important;
  border-right: 1px solid rgba(255,255,255,0.08);
  backdrop-filter: blur(22px);
}
[data-testid="stSidebar"] [data-testid="stRadio"] label > div:first-child { display: none; }
[data-testid="stSidebar"] [role="radiogroup"] label {
  padding: 9px 14px; border-radius: 14px; margin: 3px 0; transition: background .15s ease;
}
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(124,92,255,0.18); }
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight: 600; font-size: 0.95rem; }

.sc-brand { display:flex; align-items:center; gap:10px; font-size:1.15rem; font-weight:800;
  color:#fff; padding:2px 0 10px; letter-spacing:-0.02em; }
.sc-logo { display:grid; place-items:center; width:36px; height:36px; border-radius:12px;
  background:linear-gradient(135deg,#7c5cff,#4f7dff); box-shadow:0 12px 24px -10px #6a6bff; color:#fff; }
.sc-badge { display:flex; align-items:center; gap:8px; font-size:0.8rem; font-weight:600; color:#d6e2ff;
  background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.12);
  padding:8px 12px; border-radius:12px; margin:12px 0 4px; }
.sc-dot { width:8px; height:8px; border-radius:50%; background:#34d399; box-shadow:0 0 10px #34d399; }
.sc-dot.off { background:#f59e0b; box-shadow:0 0 10px #f59e0b; }

.sc-col { display:flex; justify-content:space-between; gap:8px; padding:5px 2px;
  border-bottom:1px dashed rgba(255,255,255,0.07); font-size:0.82rem; }
.sc-col-name { color:#dfe6ff; font-weight:600; }
.sc-col-type { color:#8893bd; font-size:0.74rem; }

/* ---------- hero ---------- */
.schero { padding: 4px 2px 14px; }
.schero-kicker { font-size:0.78rem; font-weight:700; letter-spacing:0.16em; text-transform:uppercase; color:#8f9dd6; }
.schero h1 { font-size: 2.7rem; line-height:1.03; margin:8px 0 6px; font-weight:800;
  background: linear-gradient(120deg,#ffffff 12%, #c9d6ff 58%, #9fb4ff 100%);
  -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.schero-sub { color:#93a0cb; font-size:1rem; }

/* ---------- glass cards ---------- */
.sccard { position:relative; padding:18px; border-radius:22px; height:100%;
  background: linear-gradient(160deg, rgba(255,255,255,0.12), rgba(255,255,255,0.028));
  border:1px solid rgba(255,255,255,0.14);
  box-shadow: 0 26px 50px -26px rgba(0,0,0,0.85), inset 0 1px 0 rgba(255,255,255,0.12);
  backdrop-filter: blur(18px); overflow:hidden; }
.sc-label { display:flex; align-items:center; justify-content:space-between; gap:8px;
  color:#a7b2da; font-size:0.82rem; font-weight:600; }
.sc-icon { display:grid; place-items:center; width:30px; height:30px; border-radius:10px;
  background:rgba(255,255,255,0.08); border:1px solid rgba(255,255,255,0.12); color:#cbd6ff; }
.sc-value { font-size:2rem; font-weight:800; color:#fff; margin-top:10px; letter-spacing:-0.03em; }
.sc-sub { color:#8b97c2; font-size:0.82rem; margin-top:2px; }
.sc-chart { margin-top:12px; }

.sc-sect { font-size:1.02rem; font-weight:700; color:#e9edff; margin:22px 0 10px; }

/* pills */
.scpill { display:inline-block; padding:4px 12px; border-radius:999px; font-size:0.76rem; font-weight:700;
  border:1px solid rgba(255,255,255,0.18); background:rgba(124,92,255,0.18); color:#ded9ff; margin-right:6px; }
.scpill.easy { background:rgba(52,211,153,0.18); border-color:rgba(52,211,153,0.38); color:#a7f3d4; }
.scpill.medium { background:rgba(251,191,36,0.18); border-color:rgba(251,191,36,0.38); color:#ffe6ad; }
.scpill.hard { background:rgba(248,113,113,0.18); border-color:rgba(248,113,113,0.38); color:#ffc9c9; }

/* task banner */
.sctask { display:flex; flex-wrap:wrap; align-items:center; gap:10px; padding:16px 20px;
  border-radius:18px; margin:6px 0 2px;
  background: linear-gradient(120deg, rgba(124,92,255,0.24), rgba(79,125,255,0.10));
  border:1px solid rgba(160,150,255,0.35); }
.sctask-kicker { font-size:0.7rem; font-weight:800; letter-spacing:0.16em; text-transform:uppercase; color:#b9a8ff; }
.sctask-q { font-size:1.1rem; font-weight:700; color:#ffffff; flex:1 1 100%; }

/* recent attempt rows */
.sc-list { display:flex; flex-direction:column; gap:8px; }
.sc-row { display:flex; align-items:center; gap:12px; padding:10px 14px; border-radius:14px;
  background:rgba(255,255,255,0.045); border:1px solid rgba(255,255,255,0.09); font-size:0.86rem; }
.sc-row-id { font-weight:700; color:#dfe6ff; min-width:66px; }
.sc-row-time { margin-left:auto; color:#8893bd; }

/* ---------- widgets ---------- */
.stTextArea textarea, .stTextInput input, [data-baseweb="select"] > div {
  background: rgba(10,15,36,0.72) !important; color:#eaf0ff !important;
  border:1px solid rgba(255,255,255,0.14) !important; border-radius:14px !important;
}
.stTextArea textarea { font-family: "Cascadia Code", "Consolas", monospace !important; font-size: 0.92rem !important; }
.stTextArea textarea:focus, .stTextInput input:focus {
  border-color:rgba(124,92,255,0.85) !important; box-shadow:0 0 0 3px rgba(124,92,255,0.22) !important; }
[data-baseweb="select"], [data-baseweb="select"] * { color:#eaf0ff !important; }
[data-baseweb="popover"] ul, [role="listbox"] { background:rgba(16,22,48,0.98) !important; }
[role="option"] { color:#eaf0ff !important; }

.stButton > button {
  border-radius:14px !important; border:1px solid rgba(255,255,255,0.16) !important;
  background:rgba(255,255,255,0.06) !important; color:#eaf0ff !important; font-weight:600 !important;
  padding:0.5rem 0.9rem !important; transition: transform .12s ease, background .12s ease; }
.stButton > button:hover { transform: translateY(-1px); background:rgba(255,255,255,0.13) !important; }
.stButton > button[data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg,#7c5cff,#4f7dff) !important;
  border:1px solid rgba(255,255,255,0.22) !important;
  box-shadow:0 16px 32px -14px rgba(96,86,255,0.95) !important; }
.stButton > button[data-testid="stBaseButton-primary"]:hover { filter:brightness(1.06); }

[data-testid="stAlert"] { border-radius:16px !important; border:1px solid rgba(255,255,255,0.12) !important;
  backdrop-filter: blur(12px); }
[data-testid="stExpander"] { border-radius:16px !important; border:1px solid rgba(255,255,255,0.12) !important;
  background:rgba(255,255,255,0.03) !important; }
[data-testid="stCode"] pre, .stCode pre { background:rgba(6,10,24,0.8) !important;
  border-radius:14px !important; border:1px solid rgba(255,255,255,0.10) !important; }
[data-testid="stDataFrame"] { border-radius:16px !important; border:1px solid rgba(255,255,255,0.1) !important;
  overflow:hidden; }
[data-testid="stProgress"] > div > div > div { background: linear-gradient(90deg,#7c5cff,#4f7dff) !important; }
hr { border-color: rgba(255,255,255,0.08) !important; }
</style>
"""


def inject_styles() -> None:
    st.markdown(APP_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------
def hero(kicker: str, title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="schero"><div class="schero-kicker">{html.escape(kicker)}</div>'
        f"<h1>{html.escape(title)}</h1>"
        f'<div class="schero-sub">{html.escape(subtitle)}</div></div>',
        unsafe_allow_html=True,
    )


def section(text: str) -> None:
    st.markdown(f'<div class="sc-sect">{html.escape(text)}</div>', unsafe_allow_html=True)


def stat_card(label: str, value: str, *, sub: str = "", icon: str = "", chart: str = "") -> str:
    """One frosted card: a label, a big number, an optional line and chart."""
    parts = [
        '<div class="sccard">',
        f'<div class="sc-label"><span>{html.escape(label)}</span>'
        f'<span class="sc-icon">{icon}</span></div>',
        f'<div class="sc-value">{html.escape(value)}</div>',
    ]
    if sub:
        parts.append(f'<div class="sc-sub">{html.escape(sub)}</div>')
    if chart:
        parts.append(f'<div class="sc-chart">{chart}</div>')
    parts.append("</div>")
    return "".join(parts)


def _pill(text: str, extra_class: str = "") -> str:
    return f'<span class="scpill {extra_class}">{html.escape(text)}</span>'


def _difficulty_class(difficulty: str) -> str:
    difficulty = difficulty.lower()
    return difficulty if difficulty in ("easy", "medium", "hard") else ""


def _task_banner(question: dict[str, Any]) -> str:
    return (
        '<div class="sctask">'
        '<div class="sctask-kicker">Your task</div>'
        f'<div class="sctask-q">{html.escape(str(question["question"]))}</div>'
        f'{_pill(str(question["topic"]))}'
        f'{_pill(str(question["difficulty"]), _difficulty_class(str(question["difficulty"])))}'
        "</div>"
    )


def _rows_for_table(result: QueryResult | None) -> list[dict[str, Any]]:
    """QueryResult -> list of dicts, which st.dataframe renders as a grid."""
    if result is None:
        return []
    return [dict(zip(result.columns, row)) for row in result.rows]


def ensure_databases() -> None:
    """Build what is missing on first start, so the page never opens broken."""
    if not COLLEGE_DB_PATH.exists():
        build_database()
    init_progress_db()


def database_browser(tables: list[dict[str, Any]]) -> None:
    """Sidebar: click a table to see its columns and row count."""
    st.sidebar.markdown('<div class="sc-sect">Database</div>', unsafe_allow_html=True)
    for table in tables:
        with st.sidebar.expander(f"🗂 {table['name']}  ·  {table['rows']} rows"):
            for column in table["columns"]:
                key_mark = " 🔑" if column["pk"] else ""
                st.markdown(
                    f'<div class="sc-col"><span class="sc-col-name">'
                    f'{html.escape(str(column["name"]))}</span>'
                    f'<span class="sc-col-type">{html.escape(str(column["type"]))}'
                    f"{key_mark}</span></div>",
                    unsafe_allow_html=True,
                )


# ---------------------------------------------------------------------------
# Page 1: practice
# ---------------------------------------------------------------------------
def practice_page(questions: list[dict[str, Any]], schema: str) -> None:
    totals = get_overall_stats()
    recent = get_recent_attempts(30)
    topic_rows = get_topic_stats()
    solved_ids = get_solved_question_ids()

    hero(
        "Practice arena",
        "Sharpen your SQL",
        f"{len(questions)} questions in the bank · {len(solved_ids)} solved so far",
    )

    attempts = totals["attempts"]
    correct = totals["correct"]
    hints_used = totals["hints_used"]
    accuracy = (100.0 * correct / attempts) if attempts else 0.0
    no_hint_solves = (
        100.0 * sum(1 for r in recent if not r["hints_used"]) / len(recent) if recent else 0.0
    )
    rolling = _rolling_accuracy([r["was_correct"] for r in reversed(recent)])
    topic_attempts = [row["attempts"] for row in topic_rows] or [0]

    first, second, third = st.columns(3, gap="large")
    first.markdown(
        stat_card(
            "Accuracy",
            f"{accuracy:.0f}%" if attempts else "-",
            sub=f"{correct} of {attempts} correct",
            icon=_ICON_TREND,
            chart=_sparkline(rolling, "acc"),
        ),
        unsafe_allow_html=True,
    )
    second.markdown(
        stat_card(
            "Attempts",
            str(attempts),
            sub=f"across {len(topic_rows)} topic(s)",
            icon=_ICON_BARS,
            chart=_bars(topic_attempts, "att"),
        ),
        unsafe_allow_html=True,
    )
    third.markdown(
        stat_card(
            "No-hint solves",
            f"{no_hint_solves:.0f}%" if recent else "-",
            sub=f"{hints_used} hints used",
            icon=_ICON_BULB,
            chart=_donut(no_hint_solves, 72),
        ),
        unsafe_allow_html=True,
    )

    # ----- filters ---------------------------------------------------------
    section("Choose a question")
    filter_col, diff_col = st.columns([1, 1])
    topic_filter = filter_col.selectbox("Topic", ["All topics", *TOPICS])
    difficulty_filter = diff_col.radio(
        "Difficulty",
        ["All", *DIFFICULTIES],
        horizontal=True,
        label_visibility="collapsed",
    )
    st.caption("Difficulty")

    shown = [
        q
        for q in questions
        if topic_filter in ("All topics", q["topic"])
        and difficulty_filter in ("All", q["difficulty"])
    ]
    if not shown:
        st.info("No questions match that filter. Try another topic or difficulty.")
        return

    solved_here = sum(1 for q in shown if q["id"] in solved_ids)
    st.progress(
        solved_here / len(shown),
        text=f"{solved_here} of {len(shown)} shown questions solved",
    )

    # ----- interactive question navigator ----------------------------------
    shown_ids = [q["id"] for q in shown]
    requested = st.session_state.get("pending_qid")
    question_id = requested if requested in shown_ids else st.session_state.get("active_qid")
    if question_id not in shown_ids:
        question_id = shown_ids[0]

    indexed = list(enumerate(shown, start=1))
    for start in range(0, len(indexed), 10):
        cols = st.columns(10)
        for col, (number, item) in zip(cols, indexed[start : start + 10]):
            tick = "✓ " if item["id"] in solved_ids else ""
            col.button(
                f"{tick}{number}",
                key=f"nav_{item['id']}",
                help=item["question"][:110],
                type="primary" if item["id"] == question_id else "secondary",
                on_click=lambda qid=item["id"]: st.session_state.update(pending_qid=qid),
            )

    question = next(q for q in shown if q["id"] == question_id)
    position = shown_ids.index(question_id) + 1

    # When a different question is picked, forget the old attempt and its hints.
    if st.session_state.get("active_qid") != question_id:
        st.session_state["active_qid"] = question_id
        st.session_state["hints_used"] = 0
        st.session_state["hint"] = ""
        st.session_state["grading"] = None
        st.session_state["celebrate"] = False

    st.markdown(_task_banner(question), unsafe_allow_html=True)

    # ----- editor + side panel --------------------------------------------
    editor_col, side_col = st.columns([2, 1], gap="large")

    with editor_col:
        sql_text = st.text_area(
            "Your query",
            key=f"sql_{question_id}",
            height=190,
            placeholder="SELECT ...",
        )
        run_col, format_col, hint_col = st.columns([2, 1, 1])
        check_clicked = run_col.button("▶  Check my answer", type="primary")
        format_col.button(
            "🪄 Format",
            key=f"fmt_{question_id}",
            help="Upper-case keywords and split the query into lines.",
            on_click=_format_callback,
            args=(f"sql_{question_id}",),
        )
        hint_clicked = hint_col.button("💡 Hint")
        st.caption("Tip: after you click Check, the result table appears right below.")

        if check_clicked:
            if not sql_text.strip():
                st.warning("Type a query first.")
            else:
                grading = grade_query(question, sql_text)
                st.session_state["grading"] = grading
                st.session_state["celebrate"] = grading.is_correct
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
            st.info(
                f"Hint (level {st.session_state.get('hints_used', 1)}): "
                f"{st.session_state['hint']}"
            )

        grading = st.session_state.get("grading")
        if grading is not None:
            if grading.is_correct:
                st.success("Correct! Nice work.")
                if st.session_state.pop("celebrate", False):
                    st.balloons()
            elif grading.error:
                st.error(grading.error)
            else:
                st.error(f"Not correct. {grading.reason}")

            if grading.student_result is not None:
                out_col, cmp_col = st.columns(2)
                with out_col:
                    st.caption(f"Your output · {grading.student_result.row_count} row(s)")
                    st.dataframe(
                        _rows_for_table(grading.student_result), width="stretch"
                    )
                if not grading.is_correct and grading.expected_result is not None:
                    with cmp_col:
                        st.caption(
                            f"Expected output · {grading.expected_result.row_count} row(s)"
                        )
                        st.dataframe(
                            _rows_for_table(grading.expected_result), width="stretch"
                        )

    with side_col:
        solved = question_id in solved_ids
        st.markdown(
            '<div class="sccard">'
            f'<div class="sc-label"><span>Question {position} of {len(shown)}</span>'
            f'<span class="sc-icon">{_ICON_CHECK if solved else _ICON_SPARKLE}</span></div>'
            f'<div class="sc-value">{"Solved" if solved else "Open"}</div>'
            f'<div class="sc-sub">{html.escape(str(question["topic"]))} · '
            f'{html.escape(str(question["difficulty"]))}</div></div>',
            unsafe_allow_html=True,
        )
        with st.expander("📋 Expected output"):
            expected = grade_query(question, question["correct_sql"]).student_result
            st.dataframe(_rows_for_table(expected), width="stretch")
        with st.expander("🗂 Database schema"):
            st.code(schema, language="text")
        with st.expander("🔑 Reveal solution"):
            st.warning("Try a hint first — you learn more by getting there yourself.")
            st.code(question["correct_sql"], language="sql")


# ---------------------------------------------------------------------------
# Page 2: generate new questions with the local model
# ---------------------------------------------------------------------------
def generate_page(schema: str) -> None:
    hero(
        "Question forge",
        "Create a new challenge",
        "The local model drafts a question; its SQL is verified with the same safe runner before you save it.",
    )

    stats = load_stats()
    generated = stats.get("generated", 0)
    accepted = stats.get("accepted", 0)
    rejected = stats.get("rejected", 0)
    accept_rate = (100.0 * accepted / generated) if generated else 0.0

    first, second, third = st.columns(3, gap="large")
    first.markdown(
        stat_card("Drafted", str(generated), sub="by the local model", icon=_ICON_SPARKLE),
        unsafe_allow_html=True,
    )
    second.markdown(
        stat_card(
            "Accepted",
            str(accepted),
            sub=f"{rejected} rejected",
            icon=_ICON_CHECK,
            chart=_bars([generated or 1, accepted, rejected], "gen"),
        ),
        unsafe_allow_html=True,
    )
    third.markdown(
        stat_card(
            "Accept rate",
            f"{accept_rate:.0f}%" if generated else "-",
            sub="drafted to verified",
            icon=_ICON_TREND,
            chart=_donut(accept_rate, 72),
        ),
        unsafe_allow_html=True,
    )

    section("Forge one")
    topic = st.selectbox("Topic", TOPICS, key="gen_topic")
    difficulty = st.selectbox("Difficulty", DIFFICULTIES, index=1, key="gen_difficulty")

    if st.button("✨ Generate a candidate"):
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


# ---------------------------------------------------------------------------
# Page 3: my progress
# ---------------------------------------------------------------------------
def progress_page() -> None:
    totals = get_overall_stats()
    recent = get_recent_attempts(30)
    topic_rows = get_topic_stats()
    solved_ids = get_solved_question_ids()
    total_questions = len(load_questions())

    hero("Progress", "Your learning curve", "Every attempt is stored locally. Watch the numbers climb.")

    st.progress(
        len(solved_ids) / total_questions if total_questions else 0.0,
        text=f"{len(solved_ids)} of {total_questions} questions solved",
    )

    attempts = totals["attempts"]
    correct = totals["correct"]
    hints_used = totals["hints_used"]
    accuracy = (100.0 * correct / attempts) if attempts else 0.0
    no_hint_solves = (
        100.0 * sum(1 for r in recent if not r["hints_used"]) / len(recent) if recent else 0.0
    )
    rolling = _rolling_accuracy([r["was_correct"] for r in reversed(recent)])
    topic_attempts = [row["attempts"] for row in topic_rows] or [0]

    first, second, third = st.columns(3, gap="large")
    first.markdown(
        stat_card(
            "Accuracy",
            f"{accuracy:.0f}%" if attempts else "-",
            sub=f"{correct} of {attempts} correct",
            icon=_ICON_TREND,
            chart=_sparkline(rolling, "pacc"),
        ),
        unsafe_allow_html=True,
    )
    second.markdown(
        stat_card(
            "Attempts",
            str(attempts),
            sub=f"across {len(topic_rows)} topic(s)",
            icon=_ICON_BARS,
            chart=_bars(topic_attempts, "patt"),
        ),
        unsafe_allow_html=True,
    )
    third.markdown(
        stat_card(
            "No-hint solves",
            f"{no_hint_solves:.0f}%" if recent else "-",
            sub=f"{hints_used} hints used",
            icon=_ICON_BULB,
            chart=_donut(no_hint_solves, 72),
        ),
        unsafe_allow_html=True,
    )

    section("By topic")
    if topic_rows:
        st.dataframe(topic_rows, width="stretch")
    else:
        st.info("No attempts yet. Go and practise on the Practice page.")

    section("Recent attempts")
    if recent:
        rows = []
        for attempt in recent:
            mark = "Correct" if attempt["was_correct"] else "Wrong"
            rows.append(
                '<div class="sc-row">'
                f'<span class="sc-row-id">{html.escape(str(attempt["question_id"]))}</span>'
                f'<span class="scpill">{html.escape(str(attempt["topic"]))}</span>'
                f'<span class="sc-row-time">{html.escape(str(attempt["timestamp"]))} · {mark}</span>'
                "</div>"
            )
        st.markdown(f'<div class="sc-list">{"".join(rows)}</div>', unsafe_allow_html=True)
    else:
        st.info("Nothing yet. Your attempts will show up here.")


def main() -> None:
    # page_icon is left as a plain emoji on purpose: the ":material/..." form
    # only works in newer Streamlit versions, and we care about it working.
    st.set_page_config(page_title="SQL Practice Coach", page_icon="🗄️", layout="wide")
    inject_styles()
    ensure_databases()
    schema = describe_schema()

    st.sidebar.markdown(
        '<div class="sc-brand"><span class="sc-logo">◈</span>SQL Coach</div>',
        unsafe_allow_html=True,
    )

    page_labels = {
        "Practice": "🎯  Practice",
        "Generate": "✨  Generate",
        "My progress": "📈  Progress",
    }
    page = st.sidebar.radio(
        "Navigate",
        list(page_labels),
        format_func=page_labels.get,
        label_visibility="collapsed",
    )

    ready, message = check_available(OLLAMA_MODEL)
    dot_class = "sc-dot" if ready else "sc-dot off"
    badge_text = "AI hints online" if ready else "AI hints offline"
    st.sidebar.markdown(
        f'<div class="sc-badge"><span class="{dot_class}"></span>{badge_text}</div>',
        unsafe_allow_html=True,
    )

    database_browser(table_summary())
    st.sidebar.caption(message)

    questions = load_questions()
    if page == "Practice":
        practice_page(questions, schema)
    elif page == "Generate":
        generate_page(schema)
    else:
        progress_page()


main()
