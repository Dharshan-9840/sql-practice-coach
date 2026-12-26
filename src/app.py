"""Streamlit page for the SQL Practice Coach.

Run it with:
    python -m streamlit run src/app.py

This file is the layout only. Every calculation is done by the modules in src/,
which are all testable without a browser.

The interface follows one reference design: a near-black canvas with purple
glow, a left rail (logo, icon nav, a "Keep Going" card, a theme pill), a top
search row, a gradient hero, three trend stat cards, a "Choose a Question"
card with difficulty pills and a numbered navigator, a Quick Tips card, a
"Your Task" banner and the query editor beside the question card. All of it is
plain CSS + HTML injected with st.markdown, so there is no extra dependency.
"""

from __future__ import annotations

import html
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

# WHY this block exists: `streamlit run src/app.py` puts the *src* folder on
# sys.path, so "from src.checker import ..." would fail. Adding the project root
# first makes the imports below work the same way they do in the tests.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st  # noqa: E402 - must come after the sys.path fix

from src.checker import QueryResult, grade_query, load_questions  # noqa: E402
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
# The pills carry a coloured dot, just like the reference: 🟣 all, 🟢 easy...
DIFFICULTY_PILLS = {"🟣  All": "All", "🟢  Easy": "easy", "🟡  Medium": "medium", "🔴  Hard": "hard"}

TIP_BY_TOPIC = {
    "SELECT / WHERE": "Use SELECT, FROM, WHERE to filter data.",
    "ORDER BY": "Add ORDER BY column ASC or DESC to sort the rows.",
    "Aggregates": "COUNT, SUM, AVG, MIN and MAX collapse many rows into one.",
    "GROUP BY / HAVING": "GROUP BY makes the buckets; HAVING filters the buckets.",
    "INNER JOIN": "INNER JOIN keeps only students who have a matching row.",
    "LEFT JOIN": "LEFT JOIN keeps every left row, even with no match.",
}
DEFAULT_TIP = "Use SELECT, FROM, WHERE to filter data."


# ---------------------------------------------------------------------------
# Small inline SVG icons. They use currentColor so CSS controls their colour.
# ---------------------------------------------------------------------------
_SVG_OPEN = (
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
)
_ICON_TREND = _SVG_OPEN + '<path d="M3 17l5-5 4 3 8-8"/><path d="M15 7h6v6"/></svg>'
_ICON_BARS = _SVG_OPEN + '<path d="M5 20V10"/><path d="M11 20V4"/><path d="M17 20v-7"/><path d="M22 20H2"/></svg>'
_ICON_BULB = _SVG_OPEN + '<path d="M9 18h6"/><path d="M10 21h4"/><path d="M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.4 1 2.5h6c0-1.1.3-1.8 1-2.5A6 6 0 0 0 12 3z"/></svg>'
_ICON_SPARKLE = _SVG_OPEN + '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/></svg>'
_ICON_CHECK = _SVG_OPEN + '<path d="M20 6L9 17l-5-5"/></svg>'
_ICON_TARGET = _SVG_OPEN + '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.6"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/></svg>'
_ICON_CLIPBOARD = _SVG_OPEN + '<rect x="6" y="4" width="12" height="17" rx="2.5"/><path d="M9.5 4V3h5v1"/><path d="M9 13l2 2 4-4"/></svg>'
_ICON_PLAY = _SVG_OPEN + '<path d="M8 5l11 7-11 7z" fill="currentColor"/></svg>'
_ICON_BOLT = _SVG_OPEN + '<path d="M13 3L5 13h6l-1 8 8-10h-6z"/></svg>'
_ICON_FLASK = _SVG_OPEN + '<path d="M9 3h6"/><path d="M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/></svg>'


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
        f'<stop offset="0%" stop-color="#a78bfa" stop-opacity="0.45"/>'
        f'<stop offset="100%" stop-color="#a78bfa" stop-opacity="0"/>'
        f"</linearGradient></defs>"
        f'<polygon points="{area}" fill="url(#sg{uid})"/>'
        f'<polyline points="{line}" fill="none" stroke="#a78bfa" stroke-width="2.5" '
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
        opacity = 0.4 + 0.6 * (v / hi)
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
            f'rx="4" fill="url(#bg{uid})" opacity="{opacity:.2f}"/>'
        )

    return (
        f'<svg viewBox="0 0 {w:.0f} {h:.0f}" width="100%" height="{h:.0f}" preserveAspectRatio="none">'
        f'<defs><linearGradient id="bg{uid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="#c4b5fd"/><stop offset="100%" stop-color="#7c3aed"/>'
        f"</linearGradient></defs>" + "".join(bars) + "</svg>"
    )


def _donut(percent: float, size: int = 72, uid: str = "d") -> str:
    """A single-value ring with the percentage written in the middle."""
    value = max(0.0, min(100.0, float(percent)))
    r = 26.0
    circumference = 2 * 3.141592653589793 * r
    dash = circumference * value / 100.0

    return (
        f'<svg viewBox="0 0 64 64" width="{size}" height="{size}">'
        f'<defs><linearGradient id="dg{uid}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#c4b5fd"/><stop offset="100%" stop-color="#7c3aed"/>'
        f"</linearGradient></defs>"
        f'<circle cx="32" cy="32" r="{r:.0f}" fill="none" stroke="rgba(255,255,255,0.13)" stroke-width="8"/>'
        f'<circle cx="32" cy="32" r="{r:.0f}" fill="none" stroke="url(#dg{uid})" stroke-width="8" '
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


def _accuracy(flags: list[int]) -> float:
    return 100.0 * sum(flags) / len(flags) if flags else 0.0


# ---------------------------------------------------------------------------
# SQL formatter: uppercase keywords and put each clause on its own line.
# ---------------------------------------------------------------------------
_CLAUSES = [
    "inner join", "left join", "right join", "cross join", "full join",
    "group by", "order by", "union all", "union",
    "select", "from", "where", "having", "limit", "join",
]
_CLAUSE_RE = re.compile(
    r"\s*\b(" + "|".join(re.escape(clause) for clause in _CLAUSES) + r")\b",
    flags=re.IGNORECASE,
)
_KEYWORDS = [
    "and", "or", "on", "as", "not", "null", "is", "in", "between", "like",
    "distinct", "asc", "desc", "count", "sum", "avg", "min", "max", "round",
]
_KEYWORD_RE = re.compile(r"\b(" + "|".join(_KEYWORDS) + r")\b", flags=re.IGNORECASE)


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
/* ---------- base canvas ---------- */
.stApp { background: transparent !important; }
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(920px 620px at 90% -10%, rgba(124,58,237,0.42), transparent 62%),
    radial-gradient(760px 620px at -8% 112%, rgba(168,85,247,0.28), transparent 60%),
    radial-gradient(640px 460px at 58% -6%, rgba(79,70,229,0.16), transparent 70%),
    linear-gradient(160deg, #0a0918 0%, #0c0a1e 55%, #08070f 100%);
  background-attachment: fixed;
}
[data-testid="stHeader"], [data-testid="stToolbar"] { background: transparent !important; }
[data-testid="stDecoration"] { display: none !important; }
.block-container { padding-top: 1.3rem; padding-bottom: 3rem; max-width: 1200px; }

h1, h2, h3, h4, h5 { color: #f4f4ff; letter-spacing: -0.02em; }
p, span, label, li, .stMarkdown { color: #c9c9e0; }
a { color: #b6a8ff; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #100d22 0%, #0a0818 100%) !important;
  border-right: 1px solid rgba(139,92,246,0.16);
}
[data-testid="stSidebar"] [data-testid="stRadio"] > div > label > div:first-child { display: none; }
[data-testid="stSidebar"] [role="radiogroup"] { gap: 4px; }
[data-testid="stSidebar"] [role="radiogroup"] label {
  padding: 11px 14px; border-radius: 12px; margin: 0; transition: all .15s ease;
  border: 1px solid transparent;
}
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(139,92,246,0.14); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
  background: linear-gradient(135deg, #7c3aed, #9333ea);
  border: 1px solid rgba(192,132,252,0.55);
  box-shadow: 0 14px 30px -12px rgba(124,58,237,0.95);
}
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight: 600; font-size: 0.95rem; }

.sc-brand { display:flex; align-items:center; gap:12px; padding:6px 2px 18px; }
.sc-logo { width:42px; height:42px; border-radius:13px; display:grid; place-items:center;
  background:linear-gradient(135deg,#7c3aed,#a855f7); box-shadow:0 14px 30px -12px #7c3aed; color:#fff; flex:0 0 auto; }
.sc-brand-name { font-size:1.04rem; font-weight:800; color:#fff; line-height:1.15; }
.sc-brand-sub { font-size:0.72rem; color:#8b8ba7; font-weight:600; letter-spacing:0.02em; }

.sc-keep { border-radius:16px; padding:16px 16px 18px; margin-top:8px;
  background: linear-gradient(160deg, rgba(124,58,237,0.22), rgba(18,16,34,0.7));
  border:1px solid rgba(139,92,246,0.28); }
.sc-keep-head { display:flex; align-items:center; gap:9px; color:#fde68a; font-weight:800; font-size:0.98rem; }
.sc-keep-sub { color:#a8a8c0; font-size:0.78rem; margin:6px 0 2px; }
.sc-keep-track { height:7px; border-radius:999px; background:rgba(255,255,255,0.10); overflow:hidden; margin-top:10px; }
.sc-keep-fill { height:100%; border-radius:999px; background:linear-gradient(90deg,#fbbf24,#f59e0b); }
.sc-keep-pct { text-align:right; color:#fde68a; font-size:0.76rem; font-weight:700; margin-top:6px; }

.sc-theme { display:flex; gap:6px; justify-content:center; margin-top:16px; }
.sc-theme span { width:40px; height:30px; border-radius:10px; display:grid; place-items:center;
  background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.08); color:#8b8ba7; }
.sc-theme span.on { background:linear-gradient(135deg,#7c3aed,#a855f7); color:#fff; border-color:transparent; }

.sc-badge { display:flex; align-items:center; gap:8px; font-size:0.78rem; font-weight:600; color:#d6d2ff;
  background:rgba(139,92,246,0.12); border:1px solid rgba(139,92,246,0.28);
  padding:8px 12px; border-radius:12px; margin:6px 0 2px; }
.sc-dot { width:8px; height:8px; border-radius:50%; background:#34d399; box-shadow:0 0 10px #34d399; }
.sc-dot.off { background:#f59e0b; box-shadow:0 0 10px #f59e0b; }

.sc-dbhead { font-size:0.7rem; font-weight:800; letter-spacing:0.16em; text-transform:uppercase;
  color:#8b8ba7; margin:18px 0 6px; }
.sc-col { display:flex; justify-content:space-between; gap:8px; padding:5px 2px;
  border-bottom:1px dashed rgba(255,255,255,0.07); font-size:0.82rem; }
.sc-col-name { color:#dfe0ff; font-weight:600; }
.sc-col-type { color:#8893bd; font-size:0.74rem; }

/* ---------- top bar ---------- */
.sc-topright { display:flex; align-items:center; justify-content:flex-end; gap:12px; padding-top:4px; }
.sc-bell { position:relative; width:38px; height:38px; border-radius:12px; display:grid; place-items:center;
  background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.09); font-size:1rem; }
.sc-bell::after { content:""; position:absolute; top:8px; right:9px; width:7px; height:7px; border-radius:50%;
  background:#ef4444; box-shadow:0 0 8px #ef4444; }
.sc-avatar { width:38px; height:38px; border-radius:50%; display:grid; place-items:center; font-weight:800;
  color:#fff; background:linear-gradient(135deg,#7c3aed,#a855f7); box-shadow:0 10px 22px -10px #7c3aed; }

/* ---------- hero ---------- */
.schero-title { font-size:2.9rem; line-height:1.04; margin:6px 0 8px; font-weight:800; color:#ffffff;
  letter-spacing:-0.03em; }
.schero-title .grad { background:linear-gradient(120deg,#a855f7 0%,#7c3aed 60%,#8b5cf6 100%);
  -webkit-background-clip:text; background-clip:text; -webkit-text-fill-color:transparent; }
@keyframes scblink { 0%,49%{opacity:1} 50%,100%{opacity:0} }
.schero-title .cursor { color:#a855f7; font-weight:400; animation: scblink 1.1s steps(1) infinite; }
.schero-sub { color:#9a9ab8; font-size:1rem; }
.schero-sub b { color:#c9c9e0; }

.sc-illus { position:relative; border-radius:20px; padding:18px; height:100%;
  background: radial-gradient(120px 120px at 78% 20%, rgba(168,85,247,0.35), transparent 70%),
              linear-gradient(160deg, rgba(139,92,246,0.12), rgba(15,13,30,0.6));
  border:1px solid rgba(139,92,246,0.22); display:flex; flex-direction:column; gap:12px;
  align-items:center; justify-content:center; }
.sc-illus-code { font-family:"Cascadia Code","Consolas",monospace; font-size:0.82rem; color:#e9e6ff;
  background:rgba(8,7,18,0.75); border:1px solid rgba(139,92,246,0.3); border-radius:12px; padding:10px 14px; }
.sc-illus-code .k { color:#c084fc; font-weight:700; }

/* ---------- glass cards ---------- */
.sccard { position:relative; padding:18px; border-radius:20px; height:100%;
  background: linear-gradient(160deg, rgba(139,92,246,0.10), rgba(16,14,32,0.72));
  border:1px solid rgba(139,92,246,0.18);
  box-shadow: 0 30px 55px -34px rgba(0,0,0,0.95), inset 0 1px 0 rgba(255,255,255,0.05);
  overflow:hidden; }
.sc-label { display:flex; align-items:center; justify-content:space-between; gap:8px;
  color:#b9b9d6; font-size:0.86rem; font-weight:600; }
.sc-icon { display:grid; place-items:center; width:34px; height:34px; border-radius:11px;
  background:rgba(139,92,246,0.16); border:1px solid rgba(139,92,246,0.32); color:#c4b5fd; }
.sc-value { font-size:2rem; font-weight:800; color:#fff; margin-top:10px; letter-spacing:-0.03em; }
.sc-sub { color:#8b8ba7; font-size:0.82rem; margin-top:2px; }
.sc-trendup { color:#34d399; font-weight:700; font-size:0.82rem; margin-top:6px; }
.sc-streak { color:#fbbf24; font-weight:700; font-size:0.82rem; margin-top:6px; }
.sc-chart { margin-top:12px; }

/* ---------- section + pills ---------- */
.sc-cardhead { display:flex; align-items:center; gap:10px; font-size:1.06rem; font-weight:800; color:#fff; margin-bottom:14px; }
.sc-cardhead .sc-icon { width:30px; height:30px; }
.scpill { display:inline-block; padding:4px 12px; border-radius:999px; font-size:0.76rem; font-weight:700;
  border:1px solid rgba(139,92,246,0.4); background:rgba(139,92,246,0.16); color:#ded9ff; }
.scpill.easy { background:rgba(52,211,153,0.16); border-color:rgba(52,211,153,0.45); color:#a7f3d4; }
.scpill.medium { background:rgba(251,191,36,0.16); border-color:rgba(251,191,36,0.45); color:#ffe6ad; }
.scpill.hard { background:rgba(248,113,113,0.16); border-color:rgba(248,113,113,0.45); color:#ffc9c9; }

/* ---------- progress row ---------- */
.sc-progrow { display:flex; align-items:center; justify-content:space-between; margin:10px 0 8px; }
.sc-proglabel { color:#c9c9e0; font-size:0.88rem; font-weight:600; }
.sc-progpct { color:#c4b5fd; font-size:0.88rem; font-weight:800; }
.sc-track { height:7px; border-radius:999px; background:rgba(255,255,255,0.09); overflow:hidden; margin-bottom:14px; }
.sc-track > div { height:100%; border-radius:999px; background:linear-gradient(90deg,#7c3aed,#a855f7); }

/* ---------- quick tips ---------- */
.sc-tip-body { color:#c9c9e0; font-size:0.95rem; line-height:1.55; margin:4px 0 14px; }
.sc-tip-body b { color:#e9e6ff; }
.sc-tip-view { display:inline-flex; align-items:center; gap:6px; padding:8px 16px; border-radius:999px;
  background:linear-gradient(135deg,#7c3aed,#9333ea); color:#fff; font-weight:700; font-size:0.85rem;
  box-shadow:0 14px 28px -14px #7c3aed; }
.sc-tip-code { margin-top:16px; color:#6d6d92; font-family:"Cascadia Code","Consolas",monospace; font-size:1.3rem; }

/* ---------- your task banner ---------- */
.sctask { display:flex; flex-wrap:wrap; align-items:center; gap:12px; padding:16px 20px;
  border-radius:18px; margin:6px 0 4px;
  background: linear-gradient(120deg, rgba(124,58,237,0.26), rgba(79,70,229,0.08));
  border:1px solid rgba(168,85,247,0.34); }
.sctask-kicker { display:flex; align-items:center; gap:8px; font-size:0.72rem; font-weight:800;
  letter-spacing:0.14em; text-transform:uppercase; color:#c4b5fd; }
.sctask-q { font-size:1.02rem; font-weight:700; color:#ffffff; flex:1 1 60%; }
.sctask-btn { display:inline-flex; align-items:center; gap:8px; padding:11px 20px; border-radius:999px;
  background:linear-gradient(135deg,#7c3aed,#9333ea); color:#fff; font-weight:700; font-size:0.9rem;
  box-shadow:0 16px 30px -14px #7c3aed; white-space:nowrap; }

/* ---------- editor ---------- */
.sc-edhead { display:flex; align-items:center; justify-content:space-between; color:#c9c9e0;
  font-weight:700; font-size:0.9rem; margin:2px 0 6px; }
.sc-edhead .sc-expand { color:#6d6d92; }

/* ---------- recent attempts ---------- */
.sc-list { display:flex; flex-direction:column; gap:8px; }
.sc-row { display:flex; align-items:center; gap:12px; padding:10px 14px; border-radius:14px;
  background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); font-size:0.86rem; }
.sc-row-id { font-weight:700; color:#dfe0ff; min-width:66px; }
.sc-row-time { margin-left:auto; color:#8893bd; }

/* ---------- widgets ---------- */
.stTextArea textarea, .stTextInput input, [data-baseweb="select"] > div {
  background: rgba(9,8,20,0.72) !important; color:#eaeaff !important;
  border:1px solid rgba(139,92,246,0.22) !important; border-radius:13px !important;
}
.stTextInput input { padding:0.6rem 0.9rem !important; }
.stTextArea textarea { font-family:"Cascadia Code","Consolas",monospace !important; font-size:0.92rem !important; }
.stTextArea textarea:focus, .stTextInput input:focus {
  border-color:rgba(139,92,246,0.85) !important; box-shadow:0 0 0 3px rgba(139,92,246,0.22) !important; }
[data-baseweb="select"], [data-baseweb="select"] * { color:#eaeaff !important; }
[data-baseweb="popover"] ul, [role="listbox"] { background:rgba(16,13,32,0.98) !important; }
[role="option"] { color:#eaeaff !important; }

.stButton > button {
  border-radius:12px !important; border:1px solid rgba(139,92,246,0.22) !important;
  background:rgba(255,255,255,0.05) !important; color:#eaeaff !important; font-weight:600 !important;
  transition: transform .12s ease, background .12s ease; }
.stButton > button:hover { transform: translateY(-1px); background:rgba(139,92,246,0.18) !important; }
.stButton > button[data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg,#7c3aed,#9333ea) !important;
  border:1px solid rgba(192,132,252,0.5) !important;
  box-shadow:0 16px 32px -14px rgba(124,58,237,0.95) !important; }
.stButton > button[data-testid="stBaseButton-primary"]:hover { filter:brightness(1.07); }

/* navigator grid (scoped so global buttons are unaffected) */
.st-key-navgrid [data-testid="stHorizontalBlock"] { gap:8px; }
.st-key-navgrid .stButton > button { width:100%; height:46px; padding:0 !important; font-weight:700 !important;
  background:rgba(255,255,255,0.04) !important; border:1px solid rgba(139,92,246,0.16) !important; }
.st-key-navgrid .stButton > button[data-testid="stBaseButton-primary"] {
  background:linear-gradient(135deg,#7c3aed,#9333ea) !important; color:#fff !important;
  border:1px solid rgba(192,132,252,0.6) !important;
  box-shadow:0 12px 26px -12px rgba(124,58,237,0.95) !important; }

/* difficulty pills */
.st-key-diffrow [data-baseweb="button-group"] { gap:8px; flex-wrap:wrap; }
.st-key-diffrow button { border-radius:999px !important; border:1px solid rgba(139,92,246,0.22) !important;
  background:rgba(255,255,255,0.04) !important; color:#c9c9e0 !important; font-weight:600 !important; }
.st-key-diffrow button[aria-checked="true"], .st-key-diffrow button[data-checked="true"] {
  background:linear-gradient(135deg,#7c3aed,#9333ea) !important; color:#fff !important;
  border-color:rgba(192,132,252,0.6) !important; }

/* cards built from keyed containers */
.st-key-choose_card, .st-key-tips_card, .st-key-qcard {
  background: linear-gradient(160deg, rgba(139,92,246,0.09), rgba(15,13,30,0.72));
  border:1px solid rgba(139,92,246,0.18); border-radius:20px; padding:20px 22px;
  box-shadow: 0 30px 55px -34px rgba(0,0,0,0.95); }

[data-testid="stAlert"] { border-radius:14px !important; border:1px solid rgba(255,255,255,0.1) !important; }
[data-testid="stExpander"] { border-radius:14px !important; border:1px solid rgba(139,92,246,0.18) !important;
  background:rgba(255,255,255,0.02) !important; }
[data-testid="stCode"] pre, .stCode pre { background:rgba(6,5,16,0.85) !important;
  border-radius:13px !important; border:1px solid rgba(139,92,246,0.18) !important; }
[data-testid="stDataFrame"] { border-radius:14px !important; border:1px solid rgba(139,92,246,0.16) !important;
  overflow:hidden; }
[data-testid="stProgress"] > div > div > div { background: linear-gradient(90deg,#7c3aed,#a855f7) !important; }
hr { border-color: rgba(255,255,255,0.08) !important; }
</style>
"""


def inject_styles() -> None:
    st.markdown(APP_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------
def hero(title_html: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="schero-title">{title_html}</div>'
        f'<div class="schero-sub">{subtitle}</div>',
        unsafe_allow_html=True,
    )


def section(text: str) -> None:
    st.markdown(f'<div class="sc-cardhead">{html.escape(text)}</div>', unsafe_allow_html=True)


def stat_card(label: str, value: str, *, sub: str = "", icon: str = "", chart: str = "", trend: str = "") -> str:
    """One frosted card: an icon label, a big number, a trend line and a chart."""
    parts = [
        '<div class="sccard">',
        f'<div class="sc-label"><span>{html.escape(label)}</span>'
        f'<span class="sc-icon">{icon}</span></div>',
        f'<div class="sc-value">{html.escape(value)}</div>',
    ]
    if sub:
        parts.append(f'<div class="sc-sub">{html.escape(sub)}</div>')
    if trend:
        parts.append(trend)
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
        f'<div class="sctask-kicker">{_ICON_FLASK} Your Task</div>'
        f'<div class="sctask-q">{html.escape(str(question["question"]))}</div>'
        f'{_pill(str(question["topic"]))}'
        f'{_pill(str(question["difficulty"]), _difficulty_class(str(question["difficulty"])))}'
        '<span class="sctask-btn">Start Practice &nbsp;→</span>'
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
    st.sidebar.markdown('<div class="sc-dbhead">Database</div>', unsafe_allow_html=True)
    for table in tables:
        with st.sidebar.expander(f"🗂  {table['name']}  ·  {table['rows']} rows"):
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
# Page 1: practice (the "Home" dashboard)
# ---------------------------------------------------------------------------
def practice_page(questions: list[dict[str, Any]], schema: str) -> None:
    totals = get_overall_stats()
    recent = get_recent_attempts(30)
    topic_rows = get_topic_stats()
    solved_ids = get_solved_question_ids()

    attempts = totals["attempts"]
    correct = totals["correct"]
    hints_used = totals["hints_used"]
    accuracy = (100.0 * correct / attempts) if attempts else 0.0
    no_hint_solves = (
        100.0 * sum(1 for r in recent if not r["hints_used"]) / len(recent) if recent else 0.0
    )
    chronological = list(reversed(recent))
    rolling = _rolling_accuracy([r["was_correct"] for r in chronological])
    topic_attempts = [row["attempts"] for row in topic_rows] or [0]

    today = date.today().isoformat()
    attempts_today = sum(1 for r in recent if str(r["timestamp"])[:10] == today)
    flags = [r["was_correct"] for r in chronological]
    delta = _accuracy(flags[-5:]) - _accuracy(flags[-10:-5])
    streak = 0
    for r in recent:
        if r["was_correct"] and not r["hints_used"]:
            streak += 1
        else:
            break

    # ----- hero ------------------------------------------------------------
    hero_col, illus_col = st.columns([3, 1.15], gap="large")
    with hero_col:
        hero(
            'Sharpen your <span class="grad">SQL</span><span class="cursor">|</span>',
            "Practice <b>smarter</b>. Learn faster. Ace your interviews.",
        )
    with illus_col:
        st.markdown(
            '<div class="sc-illus">'
            '<div class="sc-illus-code"><span class="k">SELECT</span> * <span class="k">FROM</span> users;</div>'
            '<svg viewBox="0 0 120 96" width="118" height="94">'
            '<defs><linearGradient id="disc" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0%" stop-color="#c4b5fd"/><stop offset="100%" stop-color="#7c3aed"/></linearGradient></defs>'
            '<ellipse cx="60" cy="24" rx="40" ry="14" fill="url(#disc)"/>'
            '<path d="M20 24v20c0 7.7 17.9 14 40 14s40-6.3 40-14V24" fill="#6d28d9" opacity="0.85"/>'
            '<ellipse cx="60" cy="44" rx="40" ry="14" fill="#5b21b6" opacity="0.55"/>'
            '<path d="M20 44v20c0 7.7 17.9 14 40 14s40-6.3 40-14V44" fill="#4c1d95" opacity="0.7"/>'
            '<ellipse cx="60" cy="64" rx="40" ry="14" fill="#3b0f7a" opacity="0.55"/>'
            "</svg></div>",
            unsafe_allow_html=True,
        )

    # ----- stat cards ------------------------------------------------------
    first, second, third = st.columns(3, gap="large")
    first.markdown(
        stat_card(
            "Accuracy",
            f"{accuracy:.0f}%" if attempts else "-",
            icon=_ICON_TARGET,
            trend=f'<div class="sc-trendup">↑ {delta:+.0f}% vs previous 5</div>',
            chart=_sparkline(rolling, "acc"),
        ),
        unsafe_allow_html=True,
    )
    second.markdown(
        stat_card(
            "Attempts",
            str(attempts),
            icon=_ICON_CLIPBOARD,
            trend=f'<div class="sc-trendup">↑ +{attempts_today} today</div>',
            chart=_bars(topic_attempts, "att"),
        ),
        unsafe_allow_html=True,
    )
    third.markdown(
        stat_card(
            "No-hint Solves",
            f"{no_hint_solves:.0f}%" if recent else "-",
            icon=_ICON_BULB,
            trend=f'<div class="sc-streak">Perfect streak: {streak} 🔥</div>',
            chart=_donut(no_hint_solves, 72, "nh"),
        ),
        unsafe_allow_html=True,
    )

    # ----- choose a question | quick tips ----------------------------------
    left, right = st.columns([2.55, 1], gap="large")

    with left:
        with st.container(key="choose_card"):
            st.markdown(
                f'<div class="sc-cardhead"><span class="sc-icon">{_ICON_PLAY}</span>'
                "Choose a Question</div>",
                unsafe_allow_html=True,
            )
            with st.container(key="topicrow"):
                topic_filter = st.selectbox("Topic", ["All topics", *TOPICS])

            with st.container(key="diffrow"):
                pill = st.pills(
                    "Difficulty",
                    list(DIFFICULTY_PILLS),
                    default=list(DIFFICULTY_PILLS)[0],
                    label_visibility="collapsed",
                )
            difficulty_filter = DIFFICULTY_PILLS.get(pill, "All")

            needle = st.session_state.get("search", "").strip().lower()
            shown = [
                q
                for q in questions
                if (topic_filter in ("All topics", q["topic"]))
                and (difficulty_filter in ("All", q["difficulty"]))
                and (not needle or needle in q["question"].lower() or needle in q["topic"].lower())
            ]

            solved_here = sum(1 for q in shown if q["id"] in solved_ids)
            pct = (100.0 * solved_here / len(shown)) if shown else 0.0
            st.markdown(
                f'<div class="sc-progrow"><span class="sc-proglabel">'
                f"{solved_here} of {len(shown)} questions solved</span>"
                f'<span class="sc-progpct">Progress {pct:.0f}%</span></div>'
                f'<div class="sc-track"><div style="width:{pct:.1f}%"></div></div>',
                unsafe_allow_html=True,
            )

            if not shown:
                st.info("No questions match that filter. Try another topic, difficulty or search.")
                return
            shown_ids = [q["id"] for q in shown]
            requested = st.session_state.get("pending_qid")
            question_id = requested if requested in shown_ids else st.session_state.get("active_qid")
            if question_id not in shown_ids:
                question_id = shown_ids[0]

            with st.container(key="navgrid"):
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

    with right:
        tip = TIP_BY_TOPIC.get(topic_filter, DEFAULT_TIP)
        with st.container(key="tips_card"):
            st.markdown(
                f'<div class="sc-cardhead"><span class="sc-icon">{_ICON_BOLT}</span>Quick Tips</div>'
                f'<div class="sc-tip-body">{html.escape(tip)}</div>'
                '<span class="sc-tip-view">View More &nbsp;→</span>'
                '<div class="sc-tip-code">&lt;/&gt;</div>',
                unsafe_allow_html=True,
            )

    # ----- your task banner ------------------------------------------------
    st.markdown(_task_banner(question), unsafe_allow_html=True)

    # When a different question is picked, forget the old attempt and its hints.
    if st.session_state.get("active_qid") != question_id:
        st.session_state["active_qid"] = question_id
        st.session_state["hints_used"] = 0
        st.session_state["hint"] = ""
        st.session_state["grading"] = None
        st.session_state["celebrate"] = False

    # ----- editor | question card -----------------------------------------
    editor_col, side_col = st.columns([2.55, 1], gap="large")

    with editor_col:
        st.markdown(
            '<div class="sc-edhead"><span>Your Query</span><span class="sc-expand">⤢</span></div>',
            unsafe_allow_html=True,
        )
        sql_text = st.text_area(
            "Your query",
            key=f"sql_{question_id}",
            height=180,
            placeholder="SELECT . . .",
            label_visibility="collapsed",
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

        if check_clicked:
            if not sql_text.strip():
                st.warning("Type a query first.")
            else:
                grading = grade_query(question, sql_text)
                st.session_state["grading"] = grading
                st.session_state["celebrate"] = grading.is_correct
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

    with side_col:
        solved = question_id in solved_ids
        with st.container(key="qcard"):
            st.markdown(
                '<div class="sc-label"><span>Question '
                f'{position} of {len(shown)}</span>'
                f'<span class="sc-icon">{_ICON_CHECK if solved else _ICON_SPARKLE}</span></div>'
                f'<div class="sc-value">{"Solved" if solved else "Open"}</div>'
                f'<div class="sc-sub">{html.escape(str(question["topic"]))} · '
                f'{html.escape(str(question["difficulty"]))}</div>',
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

    # ----- result ----------------------------------------------------------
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
                st.dataframe(_rows_for_table(grading.student_result), width="stretch")
            if not grading.is_correct and grading.expected_result is not None:
                with cmp_col:
                    st.caption(f"Expected output · {grading.expected_result.row_count} row(s)")
                    st.dataframe(_rows_for_table(grading.expected_result), width="stretch")


# ---------------------------------------------------------------------------
# Page 2: generate new questions with the local model
# ---------------------------------------------------------------------------
def generate_page(schema: str) -> None:
    hero(
        'Forge a new <span class="grad">challenge</span><span class="cursor">|</span>',
        "The local model drafts a question; its SQL is verified with the same safe "
        "runner before you save it.",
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
            chart=_donut(accept_rate, 72, "gen"),
        ),
        unsafe_allow_html=True,
    )

    section("Forge one")
    topic = st.selectbox("Topic", TOPICS, key="gen_topic")
    difficulty = st.selectbox("Difficulty", DIFFICULTIES, index=1, key="gen_difficulty")

    if st.button("✨ Generate a candidate"):
        try:
            candidate = generate_candidate(schema=schema, topic=topic, difficulty=difficulty)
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

    hero(
        'Your learning <span class="grad">curve</span><span class="cursor">|</span>',
        "Every attempt is stored locally. Watch the numbers climb.",
    )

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
    chronological = list(reversed(recent))
    rolling = _rolling_accuracy([r["was_correct"] for r in chronological])
    topic_attempts = [row["attempts"] for row in topic_rows] or [0]
    flags = [r["was_correct"] for r in chronological]
    delta = _accuracy(flags[-5:]) - _accuracy(flags[-10:-5])

    first, second, third = st.columns(3, gap="large")
    first.markdown(
        stat_card(
            "Accuracy",
            f"{accuracy:.0f}%" if attempts else "-",
            sub=f"{correct} of {attempts} correct",
            icon=_ICON_TARGET,
            trend=f'<div class="sc-trendup">↑ {delta:+.0f}% vs previous 5</div>',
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
            chart=_donut(no_hint_solves, 72, "pnh"),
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

    # ----- sidebar ---------------------------------------------------------
    st.sidebar.markdown(
        '<div class="sc-brand"><span class="sc-logo">◈</span>'
        '<span><span class="sc-brand-name">SQL</span><br>'
        '<span class="sc-brand-sub">Practice Coach</span></span></div>',
        unsafe_allow_html=True,
    )

    page_labels = {
        "Practice": "🏠  Home",
        "Generate": "✨  Generate",
        "Progress": "📈  Analytics",
    }
    page = st.sidebar.radio(
        "Navigate",
        list(page_labels),
        format_func=page_labels.get,
        label_visibility="collapsed",
    )

    total_questions = len(load_questions())
    solved_count = len(get_solved_question_ids())
    keep_pct = (100.0 * solved_count / total_questions) if total_questions else 0.0
    st.sidebar.markdown(
        '<div class="sc-keep">'
        '<div class="sc-keep-head">🏆 Keep Going!</div>'
        '<div class="sc-keep-sub">You\'re doing great!</div>'
        f'<div class="sc-keep-track"><div class="sc-keep-fill" style="width:{keep_pct:.0f}%"></div></div>'
        f'<div class="sc-keep-pct">{keep_pct:.0f}%</div></div>',
        unsafe_allow_html=True,
    )
    st.sidebar.markdown(
        '<div class="sc-theme"><span>☀</span><span class="on">☾</span></div>',
        unsafe_allow_html=True,
    )

    ready, message = check_available(OLLAMA_MODEL)
    dot_class = "sc-dot" if ready else "sc-dot off"
    badge_text = "AI hints online" if ready else "AI hints offline"
    st.sidebar.markdown(
        f'<div class="sc-badge"><span class="{dot_class}"></span>{badge_text}</div>',
        unsafe_allow_html=True,
    )

    database_browser(table_summary())

    # ----- top bar ---------------------------------------------------------
    search_col, profile_col = st.columns([3.4, 1])
    search_col.text_input(
        "search",
        key="search",
        placeholder="🔍  Search topics, questions...",
        label_visibility="collapsed",
    )
    profile_col.markdown(
        '<div class="sc-topright"><span class="sc-bell">🔔</span>'
        '<span class="sc-avatar">D</span></div>',
        unsafe_allow_html=True,
    )

    # ----- page ------------------------------------------------------------
    questions = load_questions()
    if page == "Practice":
        practice_page(questions, schema)
    elif page == "Generate":
        generate_page(schema)
    else:
        progress_page()


main()
