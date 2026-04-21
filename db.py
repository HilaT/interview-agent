import sqlite3
import os

DB_PATH = os.environ.get("INTERVIEW_DB", "interview_agent.db")


def get_conn() -> sqlite3.Connection:
    """Return a connection with Row factory enabled.

    sqlite3.Row lets you access columns by name (row["company"]) instead of
    index (row[0]), which makes downstream code self-documenting and resilient
    to column-order changes.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # Enforce foreign-key constraints — SQLite disables them by default.
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create all tables if they don't exist yet (idempotent)."""
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS interviews (
                id              INTEGER PRIMARY KEY,
                company         TEXT    NOT NULL,
                round           TEXT    NOT NULL,
                date            TEXT    NOT NULL,
                expected_topics TEXT,
                status          TEXT    DEFAULT 'upcoming',
                outcome         TEXT,
                notes           TEXT
            );

            CREATE TABLE IF NOT EXISTS interview_topics (
                id           INTEGER PRIMARY KEY,
                interview_id INTEGER REFERENCES interviews(id),
                topic_name   TEXT,
                performance  TEXT,
                notes        TEXT
            );

            CREATE TABLE IF NOT EXISTS topics (
                id             INTEGER PRIMARY KEY,
                name           TEXT    UNIQUE NOT NULL,
                category       TEXT,
                confidence     INTEGER DEFAULT 3,
                last_practiced TEXT,
                notes          TEXT
            );

            CREATE TABLE IF NOT EXISTS practice_log (
                id          INTEGER PRIMARY KEY,
                topic_name  TEXT,
                date        TEXT,
                outcome     TEXT,
                problem_ref TEXT,
                notes       TEXT
            );
        """)
    print(f"Database initialised at: {DB_PATH}")


if __name__ == "__main__":
    init_db()
