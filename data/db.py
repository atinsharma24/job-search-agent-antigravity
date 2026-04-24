"""
SQLite database layer for the autonomous job application system.

Tables:
  jobs         — normalized job listings with match scores and status
  applications — application audit log (links to jobs)
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

VAULT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = VAULT_ROOT / "data" / "jobs.db"

# ── Status constants ─────────────────────────────────────────────────────────

class JobStatus:
    DISCOVERED       = "discovered"
    SHORTLISTED      = "shortlisted"
    QUEUED           = "queued"          # scored ≥ threshold, awaiting apply
    APPLYING         = "applying"        # currently being processed
    APPLIED          = "applied"
    DUPLICATE        = "duplicate"
    BLOCKED          = "blocked"         # CAPTCHA / login wall
    FAILED           = "failed"
    MANUAL_REQUIRED  = "manual_required" # Greenhouse/Lever/Workday etc.
    SKIPPED          = "skipped"         # user manually skipped
    INTERVIEW        = "interview"


# ── Schema ───────────────────────────────────────────────────────────────────

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id             TEXT PRIMARY KEY,
    source         TEXT NOT NULL,
    company        TEXT NOT NULL,
    title          TEXT NOT NULL,
    location       TEXT,
    remote_type    TEXT,
    salary         TEXT,
    url            TEXT UNIQUE,
    description    TEXT,
    skills         TEXT,        -- JSON array
    match_score    REAL DEFAULT 0.0,
    match_breakdown TEXT,       -- JSON object
    status         TEXT DEFAULT 'discovered',
    posted_at      TEXT,
    discovered_at  TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          TEXT NOT NULL REFERENCES jobs(id),
    applied_at      TEXT NOT NULL,
    resume_used     TEXT,
    resume_category TEXT,
    portal_exit_code INTEGER,
    notes           TEXT,
    status          TEXT DEFAULT 'applied'
);

CREATE INDEX IF NOT EXISTS idx_jobs_status    ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_score     ON jobs(match_score DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_source    ON jobs(source);
CREATE INDEX IF NOT EXISTS idx_apps_job_id    ON applications(job_id);
"""


# ── Connection ────────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    """Create tables if they don't exist."""
    with _connect() as conn:
        conn.executescript(SCHEMA_SQL)


# ── Job helpers ───────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.utcnow().isoformat()


def _job_id(source: str, url: str) -> str:
    """Stable ID from source + URL."""
    import hashlib
    raw = f"{source}::{url}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def upsert_job(job: dict) -> str:
    """
    Insert or ignore a job. Returns the job_id.
    Existing jobs are NOT overwritten — discovery is append-only for status.
    """
    url = job.get("url") or job.get("application_url", "")
    source = job.get("source", "unknown")
    job_id = _job_id(source, url)
    now = _now()

    skills_json = json.dumps(job.get("skills", []))
    breakdown_json = json.dumps(job.get("match_breakdown", {}))

    sql = """
    INSERT INTO jobs (
        id, source, company, title, location, remote_type, salary,
        url, description, skills, match_score, match_breakdown,
        status, posted_at, discovered_at, updated_at
    ) VALUES (
        ?, ?, ?, ?, ?, ?, ?,
        ?, ?, ?, ?, ?,
        ?, ?, ?, ?
    )
    ON CONFLICT(id) DO NOTHING
    """
    with _connect() as conn:
        conn.execute(sql, (
            job_id,
            source,
            job.get("company", ""),
            job.get("title") or job.get("job_title", ""),
            job.get("location", ""),
            job.get("remote_type", ""),
            job.get("salary", ""),
            url,
            job.get("description", ""),
            skills_json,
            job.get("match_score", 0.0),
            breakdown_json,
            job.get("status", JobStatus.DISCOVERED),
            job.get("posted_at"),
            now,
            now,
        ))
    return job_id


def update_job_score(job_id: str, score: float, breakdown: dict, status: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE jobs SET match_score=?, match_breakdown=?, status=?, updated_at=? WHERE id=?",
            (score, json.dumps(breakdown), status, _now(), job_id),
        )


def update_job_status(job_id: str, status: str, notes: str = "") -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE jobs SET status=?, updated_at=? WHERE id=?",
            (status, _now(), job_id),
        )


def is_duplicate(url: str) -> bool:
    """Returns True if URL is already in DB with status applied/applying."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT status FROM jobs WHERE url=?", (url,)
        ).fetchone()
    if row is None:
        return False
    return row["status"] in (JobStatus.APPLIED, JobStatus.APPLYING, JobStatus.DUPLICATE)


def get_pending_queue(min_score: float = 0.72, limit: int = 20) -> list[dict]:
    """Return jobs ready to apply (queued, score ≥ threshold)."""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM jobs
            WHERE status = ? AND match_score >= ?
            ORDER BY match_score DESC
            LIMIT ?
            """,
            (JobStatus.QUEUED, min_score, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_shortlisted(limit: int = 50) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status=? ORDER BY match_score DESC LIMIT ?",
            (JobStatus.SHORTLISTED, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_recent_jobs(limit: int = 100) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY discovered_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_jobs_for_approval(limit: int = 50) -> list[dict]:
    """Return queued jobs waiting for manual approval."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status=? ORDER BY match_score DESC LIMIT ?",
            (JobStatus.QUEUED, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def mark_applied(job_id: str, resume_path: str, resume_category: str, exit_code: int, notes: str = "") -> None:
    now = _now()
    with _connect() as conn:
        conn.execute(
            "UPDATE jobs SET status=?, updated_at=? WHERE id=?",
            (JobStatus.APPLIED, now, job_id),
        )
        conn.execute(
            """
            INSERT INTO applications (job_id, applied_at, resume_used, resume_category, portal_exit_code, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (job_id, now, resume_path, resume_category, exit_code, notes),
        )


def get_stats() -> dict:
    with _connect() as conn:
        total       = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        applied     = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='applied'").fetchone()[0]
        queued      = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='queued'").fetchone()[0]
        shortlisted = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='shortlisted'").fetchone()[0]
        failed      = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='failed'").fetchone()[0]
        blocked     = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='blocked'").fetchone()[0]
        manual      = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='manual_required'").fetchone()[0]
        interview   = conn.execute("SELECT COUNT(*) FROM jobs WHERE status='interview'").fetchone()[0]
        today       = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE date(discovered_at)=date('now')"
        ).fetchone()[0]
        apps_today  = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE date(applied_at)=date('now')"
        ).fetchone()[0]
        top_sources = conn.execute(
            "SELECT source, COUNT(*) as cnt FROM jobs GROUP BY source ORDER BY cnt DESC"
        ).fetchall()

    return {
        "total_discovered": total,
        "applied": applied,
        "queued": queued,
        "shortlisted": shortlisted,
        "failed": failed,
        "blocked": blocked,
        "manual_required": manual,
        "interview": interview,
        "discovered_today": today,
        "applied_today": apps_today,
        "by_source": [{"source": r["source"], "count": r["cnt"]} for r in top_sources],
    }


def get_application_history(limit: int = 50) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT a.*, j.company, j.title, j.url, j.match_score, j.source
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            ORDER BY a.applied_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_blocked_jobs(min_score: float = 0.72, limit: int = 10) -> list[dict]:
    """Return blocked/failed jobs eligible for retry."""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM jobs
            WHERE status IN ('blocked', 'failed')
            AND match_score >= ?
            ORDER BY match_score DESC
            LIMIT ?
            """,
            (min_score, limit),
        ).fetchall()
    return [dict(r) for r in rows]


# ── Bootstrap ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    print(f"[db] Initialized at {DB_PATH}")
    print(f"[db] Stats: {get_stats()}")
