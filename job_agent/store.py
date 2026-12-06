"""SQLite history of seen postings, so daily runs can flag what's new."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    uid         TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    company     TEXT,
    title       TEXT,
    location    TEXT,
    url         TEXT,
    match_pct   INTEGER,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);
"""


class JobStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript(SCHEMA)

    def mark_and_save(self, jobs: list[Job]) -> int:
        """Set job.is_new for each job and upsert it. Returns the number of new jobs."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        new_count = 0
        with closing(sqlite3.connect(self.path)) as conn, conn:
            for job in jobs:
                row = conn.execute("SELECT 1 FROM jobs WHERE uid = ?", (job.uid,)).fetchone()
                job.is_new = row is None
                new_count += job.is_new
                conn.execute(
                    """
                    INSERT INTO jobs (uid, source, company, title, location, url, match_pct, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(uid) DO UPDATE SET
                        location = excluded.location,
                        match_pct = excluded.match_pct,
                        last_seen = excluded.last_seen
                    """,
                    (job.uid, job.source, job.company, job.title, job.location, job.url, job.match_pct, now, now),
                )
        return new_count

    def count(self) -> int:
        with closing(sqlite3.connect(self.path)) as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
