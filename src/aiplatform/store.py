"""Job history in SQLite (part of Python, no server to run).

Each job is stored as one JSON document with a few indexed columns, so the history
survives restarts and the API and the web app can share it.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from aiplatform.models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    tool TEXT NOT NULL,
    state TEXT NOT NULL,
    created REAL NOT NULL,
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_created ON jobs (created DESC);
"""


class JobStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)
            # anything still queued or running belongs to a process that has stopped
            for (body,) in self._db.execute(
                    "SELECT body FROM jobs WHERE state IN ('queued', 'running')").fetchall():
                job = Job.model_validate_json(body)
                job.state, job.error = "failed", "interrupted: the platform was restarted"
                job.finished = job.finished or time.time()
                self._write(job)
            self._db.commit()

    def _write(self, job: Job) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO jobs (id, tool, state, created, body) VALUES (?,?,?,?,?)",
            (job.id, job.tool, job.state, job.created, job.model_dump_json()))

    def save(self, job: Job) -> None:
        with self._lock:
            self._write(job)
            self._db.commit()

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return Job.model_validate_json(row[0]) if row else None

    def list(self, *, tool: str | None = None, limit: int = 50) -> list[Job]:
        query = "SELECT body FROM jobs" + (" WHERE tool = ?" if tool else "") + \
            " ORDER BY created DESC LIMIT ?"
        params = (tool, limit) if tool else (limit,)
        with self._lock:
            rows = self._db.execute(query, params).fetchall()
        return [Job.model_validate_json(r[0]) for r in rows]

    def delete(self, job_id: str) -> bool:
        with self._lock:
            deleted = self._db.execute("DELETE FROM jobs WHERE id = ?", (job_id,)).rowcount
            self._db.commit()
        return bool(deleted)

    def stats(self) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute("SELECT state, COUNT(*) FROM jobs GROUP BY state").fetchall()
        return {state: count for state, count in rows}
