"""
End-to-end pipeline — runs a full scout or apply cycle.

Scout cycle:
  1. Run all connectors → collect raw jobs
  2. Deduplicate against DB
  3. Score with matcher
  4. Store in DB with correct status (queued/shortlisted/rejected)
  5. Fire high-match notifications

Apply cycle (called separately):
  1. Load pending queue from DB
  2. Tailor resume per job
  3. Apply via orchestrator
  4. Update DB + notify

Modes (from PIPELINE_MODE):
  scout_only   — step 1-5 only, never apply
  approval     — scout + queue, wait for /api/approve/{job_id} via dashboard
  auto         — scout + apply immediately
  conservative — auto but Tier 1 only
"""

import logging
import time
from datetime import datetime
from typing import Optional

import data.db as db
from app.config import APPLY_THRESHOLD, DISCOVERY_LIMIT, DRY_RUN, PIPELINE_MODE
from automation.orchestrator import run_apply_queue
from connectors.linkedin import LinkedInConnector
from connectors.remoteok import RemoteOKConnector
from connectors.wellfound import WellfoundConnector
from connectors.yc_jobs import YCJobsConnector
from data.db import JobStatus, init_db
from intelligence.matcher import determine_status, score_job
from notifications.alerts import notify

logger = logging.getLogger(__name__)

# All connectors in priority order
ALL_CONNECTORS = [
    RemoteOKConnector(),   # fast, no login needed
    YCJobsConnector(),     # fast, no login needed
    LinkedInConnector(),   # needs login; uses persistent profile
    WellfoundConnector(),  # needs login; shares feeder with LinkedIn
]


# ── Scout cycle ────────────────────────────────────────────────────────────────

def run_scout(dry_run: bool = False, limit_per_connector: int = DISCOVERY_LIMIT) -> dict:
    """
    Discover jobs from all connectors, score them, store in DB.
    Returns summary stats dict.
    """
    init_db()
    started = datetime.utcnow()
    logger.info("=" * 60)
    logger.info("[pipeline] Scout run started at %s", started.isoformat())

    total_raw      = 0
    total_new      = 0
    total_queued   = 0
    total_shortlist = 0
    high_matches: list[dict] = []

    for connector in ALL_CONNECTORS:
        logger.info("[pipeline] Running connector: %s", connector.name)
        try:
            jobs = connector.fetch_jobs(limit=limit_per_connector)
        except Exception as exc:
            logger.warning("[pipeline] Connector %s failed: %s", connector.name, exc)
            jobs = []

        total_raw += len(jobs)

        for raw_job in jobs:
            url = raw_job.get("url", "")
            if not url:
                continue

            # Skip duplicates already applied to
            if db.is_duplicate(url):
                continue

            # Score the job
            score, breakdown = score_job(raw_job)
            status = determine_status(score, threshold=APPLY_THRESHOLD)

            # Skip hard rejects
            if status == "rejected" and score < 0.30:
                continue

            # Enrich job dict
            raw_job["match_score"]    = score
            raw_job["match_breakdown"] = breakdown
            raw_job["status"]         = status if status != "rejected" else JobStatus.DISCOVERED

            # Store in DB
            job_id = db.upsert_job(raw_job)
            if job_id:
                total_new += 1
                if status == JobStatus.QUEUED:
                    total_queued += 1
                    # Update score in DB (upsert_job uses ON CONFLICT DO NOTHING for dupes)
                    db.update_job_score(job_id, score, breakdown, JobStatus.QUEUED)
                elif status == JobStatus.SHORTLISTED:
                    total_shortlist += 1
                    db.update_job_score(job_id, score, breakdown, JobStatus.SHORTLISTED)

                # High-match alert
                if score >= 0.90:
                    high_matches.append({**raw_job, "id": job_id, "score": score})

        time.sleep(1.0)  # brief pause between connectors

    # Fire high-match notifications
    for job in high_matches:
        notify(
            "match",
            title=job.get("title", ""),
            company=job.get("company", ""),
            url=job.get("url", ""),
            score=job.get("score", 0),
        )

    notify("scout_done")
    elapsed = (datetime.utcnow() - started).total_seconds()

    summary = {
        "started_at":        started.isoformat(),
        "elapsed_seconds":   round(elapsed, 1),
        "total_raw":         total_raw,
        "total_new":         total_new,
        "total_queued":      total_queued,
        "total_shortlisted": total_shortlist,
        "high_matches":      len(high_matches),
        "mode":              PIPELINE_MODE,
    }
    logger.info("[pipeline] Scout complete: %s", summary)
    return summary


# ── Apply cycle ────────────────────────────────────────────────────────────────

def run_apply(dry_run: bool = False) -> dict:
    """
    Process the apply queue.
    In 'approval' mode, only processes jobs approved via dashboard.
    """
    init_db()
    mode = PIPELINE_MODE
    dry = dry_run or DRY_RUN

    if mode == "scout_only":
        logger.info("[pipeline] Mode=scout_only — skipping apply cycle")
        return {"skipped": True, "reason": "scout_only mode"}

    logger.info("[pipeline] Apply cycle started (mode=%s, dry_run=%s)", mode, dry)
    results = run_apply_queue(
        min_score=APPLY_THRESHOLD,
        limit=20,
        dry_run=dry,
        delay_between_seconds=8.0 if not dry else 0.5,
    )

    applied = sum(1 for r in results if r["success"])
    notify("apply_done", count=applied)

    return {
        "total_processed": len(results),
        "applied":         applied,
        "dry_run":         dry,
        "results":         results,
    }


# ── Retry cycle ────────────────────────────────────────────────────────────────

def run_retry(dry_run: bool = False) -> dict:
    """
    Re-queue blocked/failed jobs for another attempt.
    Only retries jobs blocked by CAPTCHA/login (not hard failures).
    """
    init_db()
    rows = db.get_blocked_jobs(min_score=APPLY_THRESHOLD, limit=10)

    if not rows:
        logger.info("[pipeline] Retry queue empty")
        return {"retried": 0}

    for row in rows:
        db.update_job_status(row["id"], JobStatus.QUEUED)

    logger.info("[pipeline] Re-queued %d jobs for retry", len(rows))
    return run_apply(dry_run=dry_run)


# ── Full pipeline (scout + apply) ──────────────────────────────────────────────

def run_full(dry_run: bool = False) -> dict:
    """Scout then immediately apply (for 'auto' mode)."""
    scout_summary = run_scout(dry_run=dry_run)
    apply_summary = run_apply(dry_run=dry_run)
    return {"scout": scout_summary, "apply": apply_summary}
