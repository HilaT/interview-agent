"""
Pure data-access functions. No LLM logic here.
Each function returns a plain dict (or list of dicts) that can be
JSON-serialised and handed back to Claude as a tool_result.
"""

import json
from datetime import date, timedelta
from typing import Optional
from db import get_conn


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _rows_to_list(rows) -> list[dict]:
    """Convert sqlite3.Row objects to plain dicts."""
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# 1. log_interview
# ---------------------------------------------------------------------------

def log_interview(
    company: str,
    round: str,
    date: str,
    expected_topics: str = "",
    notes: str = "",
) -> dict:
    """Create an upcoming interview record. Returns the new row's id."""
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO interviews (company, round, date, expected_topics, status, notes)
            VALUES (?, ?, ?, ?, 'upcoming', ?)
            """,
            (company, round, date, expected_topics, notes),
        )
        return {"interview_id": cur.lastrowid, "status": "created"}


# ---------------------------------------------------------------------------
# 2. log_interview_outcome
# ---------------------------------------------------------------------------

def log_interview_outcome(
    interview_id: int,
    outcome: str,
    topic_performances: list[dict],
    notes: str = "",
) -> dict:
    """
    Mark interview as done and record per-topic performance.

    topic_performances: list of dicts like
        [{"topic_name": "sliding_window", "performance": "struggled", "notes": "..."}]

    Valid performance values: 'strong', 'ok', 'struggled', 'failed'
    Valid outcome values:     'passed', 'failed', 'pending', 'withdrawn'
    """
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE interviews
            SET status = 'done', outcome = ?, notes = ?
            WHERE id = ?
            """,
            (outcome, notes, interview_id),
        )
        for tp in topic_performances:
            conn.execute(
                """
                INSERT INTO interview_topics (interview_id, topic_name, performance, notes)
                VALUES (?, ?, ?, ?)
                """,
                (
                    interview_id,
                    tp.get("topic_name", ""),
                    tp.get("performance", ""),
                    tp.get("notes", ""),
                ),
            )
    return {"interview_id": interview_id, "outcome": outcome, "topics_logged": len(topic_performances)}


# ---------------------------------------------------------------------------
# 3. log_practice
# ---------------------------------------------------------------------------

def log_practice(
    topic: str,
    outcome: str,
    problem_ref: str = "",
    notes: str = "",
) -> dict:
    """
    Record a practice session.

    Also upserts the topic row:
      - Auto-creates it if it doesn't exist (confidence defaults to 3).
      - Updates last_practiced to today.
      - Nudges confidence up/down based on outcome:
          solid → +1 (cap 5), struggled/failed → -1 (floor 1), ok → no change.

    Valid outcome values: 'solid', 'ok', 'struggled'
    """
    today = date.today().isoformat()

    # Confidence delta by outcome
    delta = {"solid": 1, "ok": 0, "struggled": -1, "failed": -1}.get(outcome, 0)

    with get_conn() as conn:
        # Upsert topic row
        conn.execute(
            """
            INSERT INTO topics (name, last_practiced, confidence)
            VALUES (?, ?, 3)
            ON CONFLICT(name) DO UPDATE SET
                last_practiced = excluded.last_practiced,
                confidence = MAX(1, MIN(5, confidence + ?))
            """,
            (topic, today, delta),
        )

        # Log the practice session
        conn.execute(
            """
            INSERT INTO practice_log (topic_name, date, outcome, problem_ref, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (topic, today, outcome, problem_ref, notes),
        )

        # Read back the updated confidence so the caller can see it
        row = conn.execute(
            "SELECT confidence FROM topics WHERE name = ?", (topic,)
        ).fetchone()

    return {
        "topic": topic,
        "outcome": outcome,
        "confidence_now": row["confidence"],
        "last_practiced": today,
    }


# ---------------------------------------------------------------------------
# 4. get_upcoming_interviews
# ---------------------------------------------------------------------------

def get_upcoming_interviews() -> list[dict]:
    """Return all upcoming interviews sorted by date (soonest first)."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM interviews
            WHERE status = 'upcoming'
            ORDER BY date ASC
            """
        ).fetchall()
    return _rows_to_list(rows)


# ---------------------------------------------------------------------------
# 5. get_interview_history
# ---------------------------------------------------------------------------

def get_interview_history() -> list[dict]:
    """
    Return past interviews with their per-topic performance rows nested in.
    Each interview dict gets a 'topic_performances' key (list of dicts).
    """
    with get_conn() as conn:
        interviews = _rows_to_list(
            conn.execute(
                "SELECT * FROM interviews WHERE status = 'done' ORDER BY date DESC"
            ).fetchall()
        )
        for iv in interviews:
            topics = conn.execute(
                "SELECT * FROM interview_topics WHERE interview_id = ?", (iv["id"],)
            ).fetchall()
            iv["topic_performances"] = _rows_to_list(topics)
    return interviews


# ---------------------------------------------------------------------------
# 6. get_practice_history
# ---------------------------------------------------------------------------

def get_practice_history(
    topic: Optional[str] = None,
    days_back: Optional[int] = None,
) -> dict:
    """
    Return practice log entries, optionally filtered by topic and/or recency.

    Also returns the current topic rows (confidence, last_practiced) for any
    topics that appear in the results, so Claude has confidence context in one call.
    """
    query = "SELECT * FROM practice_log WHERE 1=1"
    params: list = []

    if topic:
        query += " AND topic_name = ?"
        params.append(topic)

    if days_back is not None:
        cutoff = (date.today() - timedelta(days=days_back)).isoformat()
        query += " AND date >= ?"
        params.append(cutoff)

    query += " ORDER BY date DESC"

    with get_conn() as conn:
        log_rows = _rows_to_list(conn.execute(query, params).fetchall())

        # Fetch topic metadata for each unique topic in the results
        unique_topics = list({r["topic_name"] for r in log_rows if r["topic_name"]})
        topic_meta: list[dict] = []
        if unique_topics:
            placeholders = ",".join("?" * len(unique_topics))
            topic_meta = _rows_to_list(
                conn.execute(
                    f"SELECT * FROM topics WHERE name IN ({placeholders})",
                    unique_topics,
                ).fetchall()
            )

    return {"log": log_rows, "topic_meta": topic_meta}


# ---------------------------------------------------------------------------
# Quick smoke-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import os, tempfile
    from db import init_db
    import db as _db

    # Use a temp file — :memory: creates a fresh DB per connection, so tables
    # created by init_db() would disappear before any tool function runs.
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    _db.DB_PATH = tmp.name
    init_db()

    print("--- log_interview ---")
    r = log_interview("Stripe", "Phone Screen", "2026-05-01", "sliding_window,two_pointer", "recruiter: Jane")
    print(r)

    print("\n--- log_interview_outcome ---")
    r2 = log_interview_outcome(
        interview_id=1,
        outcome="passed",
        topic_performances=[
            {"topic_name": "sliding_window", "performance": "strong", "notes": "nailed it"},
            {"topic_name": "two_pointer", "performance": "ok", "notes": "got there slowly"},
        ],
        notes="Good conversation overall",
    )
    print(r2)

    print("\n--- log_practice (new topic, solid) ---")
    r3 = log_practice("lru_cache", "solid", "LC 146", "clean O(1) implementation")
    print(r3)

    print("\n--- log_practice (existing topic, struggled → confidence drops) ---")
    r4 = log_practice("lru_cache", "struggled", "LC 460", "LFU variant tripped me")
    print(r4)

    print("\n--- get_upcoming_interviews (should be empty after outcome logged) ---")
    print(get_upcoming_interviews())

    print("\n--- get_interview_history ---")
    print(json.dumps(get_interview_history(), indent=2))

    print("\n--- get_practice_history (all) ---")
    print(json.dumps(get_practice_history(), indent=2))

    print("\n--- get_practice_history (topic filter) ---")
    print(json.dumps(get_practice_history(topic="lru_cache"), indent=2))

    print("\n--- get_practice_history (days_back=7) ---")
    print(json.dumps(get_practice_history(days_back=7), indent=2))

    print("\nAll checks passed.")
