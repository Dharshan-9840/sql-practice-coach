# SQL Practice Coach — project write-up

## The problem

When you learn SQL alone, the feedback loop is broken. You write a query, but
nothing tells you if it is *correct* — only whether it runs. Existing practice
sites check your answer, but they are black boxes: you cannot see how they grade,
and the good ones cost money.

I wanted a practice tool that (a) runs offline, (b) costs nothing, (c) I can read
end-to-end so I can defend every line in a viva, and (d) still uses AI for the one
thing AI is genuinely useful for here — giving a nudge without giving away the
answer.

## What I built

A local tool with five moving parts, each built and tested as its own stage.

1. **A small college database** (SQLite): departments, students, courses,
   enrollments. Normalized to 3NF with foreign keys and a
   `UNIQUE(student_id, course_id, semester)` constraint. Two deliberate data traps
   make real-world SQL mistakes visible: one student has no enrollments (so a plain
   `JOIN` silently drops them) and two enrollments have a `NULL` grade (so
   `AVG`/`COUNT` behave in a way that surprises beginners).

2. **A safe SQL runner and result checker.** The interesting design decision was to
   grade the **result**, not the query text. Two correct queries can look nothing
   alike. So the checker compares rows as a multiset (order only matters when a
   question says it does), rounds floats before comparing, and requires matching
   column *counts* but not names — your aliases are your business.

   Safety is layered: a parser guard strips comments and rejects anything that is
   not a single `SELECT`/`WITH`, and the connection is opened **read-only** with a
   `file:///…?mode=ro` URI. Even if the guard were fooled, the engine refuses to
   write. That is the difference between promising safety and enforcing it.

3. **AI hints that never leak the answer.** Hints come from a local Ollama model.
   Before a hint is shown it is normalized and checked against the reference SQL; if
   it contains the answer the app re-asks (up to 3 times), then falls back to a
   generic hint. The model layer is designed to fail loudly with a clear
   `LLMUnavailable` exception, so the whole app still works with the model off.

4. **A question generator with a verification gate.** The model proposes a question
   and a reference query. The app does not trust it — it runs that query through the
   same safe runner and keeps the question only if it returns at least one row.
   Rejects are counted and logged, which gave me real data on how reliable the model
   is.

5. **A Streamlit interface + progress tracker.** Practice / Generate / My progress.
   Progress lives in a *separate* SQLite file from the college data, so the
   read-only guarantee on the practice data is untouched.

## How I knew it worked

- **74 automated tests**, all passing, covering the checker (including attempts to
  smuggle a second statement through a comment), the question bank, the hint guard,
  the generator, and progress tracking.
- **No model needed for tests.** The AI calls are injected as a function argument
  (`chat_fn=…`), so the AI paths are tested deterministically and offline. That
  design choice is the single biggest thing that made this project testable.
- **An end-to-end check of the real UI** through Streamlit's `AppTest`: empty query
  → warning; wrong query → specific error ("expected 2 columns, got 7"); correct
  query → success + result preview; hint with Ollama off → a friendly "cannot reach
  the model" message; then the progress counters updated. All as expected.
- **Every hand-written question self-verified** by running its own reference SQL.

## What I learned

- **Result comparison beats text matching.** Any real grader has to accept
  equivalent-but-different SQL.
- **Enforce, don't promise.** A read-only file handle is worth more than a hundred
  string checks.
- **Treat model output as untrusted input.** Screening hints and executing generated
  SQL turned "hope the AI behaves" into a real guarantee.
- **Design for the failure mode.** Making "no model" a normal, handled state is what
  keeps the tool usable and the tests fast.
- **Testability is an architecture decision, not a test decision.**

## Known limits

- The hand-written bank is small; the generator expands it but needs a local model.
- Hint quality tracks the model. The app guarantees a hint does not contain the
  reference SQL — it cannot guarantee the hint is *good*.
- Verification proves a generated question runs and returns rows; it cannot judge
  whether the question is pedagogically worth asking. A human still curates.
- No vector database / semantic search. I deliberately left that out until I have
  actually learned embeddings, rather than bolting on something I cannot explain.
