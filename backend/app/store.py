"""SQLite job index. Files live per-job under <data_dir>/jobs/<job-id>/.

Only a SHA-256 hash of the browser session token is stored, never the token.
Internal columns (paths, input text) are never serialised to the API.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

JOB_ID_RE_LENGTH = 36  # uuid4 string form


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def hash_session(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_valid_job_id(value: str) -> bool:
    """Strict uuid check — also the path-traversal guard for job ids."""
    if not isinstance(value, str) or len(value) != JOB_ID_RE_LENGTH:
        return False
    try:
        return str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError):
        return False


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    session_hash TEXT NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    language TEXT NOT NULL,
    duration_seconds REAL,
    text_preview TEXT,
    transcript TEXT,
    segments_json TEXT NOT NULL DEFAULT '[]',
    download_name TEXT,
    error TEXT,
    -- internal only, never exposed via the API:
    input_text TEXT,
    timestamps INTEGER NOT NULL DEFAULT 0,
    input_name TEXT,
    output_name TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_session_created
    ON jobs (session_hash, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status_created
    ON jobs (status, created_at ASC);
"""


class JobStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.jobs_dir = self.data_dir / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            str(self.data_dir / "voxshot.db"), check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    # -- paths -------------------------------------------------------------
    def job_dir(self, job_id: str) -> Path:
        if not is_valid_job_id(job_id):
            raise ValueError("invalid job id")
        return self.jobs_dir / job_id

    # -- CRUD --------------------------------------------------------------
    def create_job(
        self,
        *,
        session_hash: str,
        job_type: str,
        language: str,
        text_preview: str | None = None,
        input_text: str | None = None,
        timestamps: bool = False,
        duration_seconds: float | None = None,
        input_name: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        job_id = job_id or str(uuid.uuid4())
        now = iso_z(utc_now())
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO jobs (id, session_hash, type, status, created_at,
                    updated_at, language, duration_seconds, text_preview,
                    transcript, segments_json, download_name, error,
                    input_text, timestamps, input_name, output_name)
                VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?, NULL, '[]', NULL,
                        NULL, ?, ?, ?, NULL)
                """,
                (
                    job_id,
                    session_hash,
                    job_type,
                    now,
                    now,
                    language,
                    duration_seconds,
                    text_preview,
                    input_text,
                    1 if timestamps else 0,
                    input_name,
                ),
            )
            self._conn.commit()
        job = self.get_job(job_id)
        assert job is not None
        return job

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        if not is_valid_job_id(job_id):
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_job_for_session(self, job_id: str, session_hash: str) -> dict[str, Any] | None:
        job = self.get_job(job_id)
        if job is None or job["session_hash"] != session_hash:
            return None
        return job

    def list_jobs(self, session_hash: str, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 100))
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE session_hash = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (session_hash, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        if not fields:
            return self.get_job(job_id)
        allowed = {
            "status", "language", "duration_seconds", "text_preview",
            "transcript", "segments_json", "download_name", "error",
            "input_name", "output_name",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_job(job_id)
        updates["updated_at"] = iso_z(utc_now())
        assignments = ", ".join(f"{k} = ?" for k in updates)
        with self._lock:
            self._conn.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ?",
                (*updates.values(), job_id),
            )
            self._conn.commit()
        return self.get_job(job_id)

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def jobs_with_status(self, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        placeholders = ", ".join("?" for _ in statuses)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM jobs WHERE status IN ({placeholders}) "
                "ORDER BY created_at ASC, rowid ASC",
                statuses,
            ).fetchall()
        return [dict(r) for r in rows]

    def expired_jobs(self, cutoff_iso: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE created_at < ? AND status != 'running' "
                "ORDER BY created_at ASC",
                (cutoff_iso,),
            ).fetchall()
        return [dict(r) for r in rows]

    def count_queued(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM jobs WHERE status IN ('queued', 'running')"
            ).fetchone()
        return int(row["n"]) if row else 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def job_to_public(job: dict[str, Any]) -> dict[str, Any]:
    """Serialise a job row to the public camelCase API contract."""
    try:
        segments = json.loads(job.get("segments_json") or "[]")
        if not isinstance(segments, list):
            segments = []
    except (json.JSONDecodeError, TypeError):
        segments = []

    file_url = None
    if (
        job.get("type") == "speech"
        and job.get("status") == "completed"
        and job.get("output_name")
    ):
        file_url = f"/api/jobs/{job['id']}/file"

    duration = job.get("duration_seconds")
    return {
        "id": job["id"],
        "type": job["type"],
        "status": job["status"],
        "createdAt": job["created_at"],
        "updatedAt": job["updated_at"],
        "language": job["language"],
        "durationSeconds": round(float(duration), 3) if duration is not None else None,
        "textPreview": job.get("text_preview"),
        "transcript": job.get("transcript"),
        "segments": segments,
        "fileUrl": file_url,
        "downloadName": job.get("download_name"),
        "error": job.get("error"),
    }
