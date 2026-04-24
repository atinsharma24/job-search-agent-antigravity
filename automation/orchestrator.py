"""
Application orchestrator — routes jobs to the right apply script,
handles exit codes, updates DB, and fires notifications.
"""

import logging
import time
from pathlib import Path
from typing import Optional

import data.db as db
from app.config import DRY_RUN, PIPELINE_MODE
from data.db import JobStatus
from notifications.alerts import notify

logger = logging.getLogger(__name__)

WELLFOUND_DOMAINS = ("wellfound.com", "angel.co")
LINKEDIN_DOMAINS  = ("linkedin.com",)


def _classify_portal(url: str) -> str:
    """Returns 'linkedin' | 'wellfound' | 'external'."""
    u = url.lower()
    if any(d in u for d in LINKEDIN_DOMAINS):
        return "linkedin"
    if any(d in u for d in WELLFOUND_DOMAINS):
        return "wellfound"
    return "external"


def apply_to_job(job: dict, resume_pdf_path: str, dry_run: bool = False) -> dict:
    """
    Apply to a single job.

    Returns:
        {
            "job_id":    str,
            "success":   bool,
            "status":    str,       # new DB status
            "message":   str,
        }
    """
    job_id  = job.get("id", "")
    title   = job.get("title", "")
    company = job.get("company", "")
    url     = job.get("url", "")
    portal  = _classify_portal(url)

    logger.info("[orchestrator] Applying → %s @ %s (%s) via %s", title, company, job_id, portal)

    # Mark as applying
    db.update_job_status(job_id, JobStatus.APPLYING)

    result: dict
    if portal == "linkedin":
        from automation import linkedin_apply
        result = linkedin_apply.apply(url, resume_pdf_path, dry_run=dry_run)
    elif portal == "wellfound":
        from automation import wellfound_apply
        result = wellfound_apply.apply(url, resume_pdf_path, dry_run=dry_run)
    else:
        # External ATS (Greenhouse, Lever, Workday, etc.)
        logger.info("[orchestrator] External portal — marking manual_required: %s", url)
        db.update_job_status(job_id, JobStatus.MANUAL_REQUIRED)
        notify("manual", title=title, company=company, url=url)
        return {
            "job_id":  job_id,
            "success": False,
            "status":  JobStatus.MANUAL_REQUIRED,
            "message": f"External portal ({url}) — apply manually",
        }

    exit_code = result.get("exit_code", 1)
    status_str = result.get("status", "failed")

    # Map result to DB status
    if result["success"]:
        new_status = JobStatus.APPLIED
        db.mark_applied(
            job_id=job_id,
            resume_path=resume_pdf_path,
            resume_category=job.get("resume_category", ""),
            exit_code=exit_code,
            notes=f"{'dry-run' if dry_run else 'auto-applied'} via {portal}",
        )
        notify("applied", title=title, company=company, url=url)
        logger.info("[orchestrator] ✅ Applied: %s @ %s", title, company)

    elif status_str == "captcha":
        new_status = JobStatus.BLOCKED
        db.update_job_status(job_id, JobStatus.BLOCKED)
        notify("captcha", title=title, company=company, url=url)
        logger.warning("[orchestrator] 🔒 CAPTCHA: %s @ %s", title, company)

    elif status_str == "login_required":
        new_status = JobStatus.BLOCKED
        db.update_job_status(job_id, JobStatus.BLOCKED)
        notify("login", title=title, company=company, url=url)
        logger.warning("[orchestrator] 🔑 Login required: %s", portal)

    elif status_str == "external":
        new_status = JobStatus.MANUAL_REQUIRED
        db.update_job_status(job_id, JobStatus.MANUAL_REQUIRED)
        notify("manual", title=title, company=company, url=url)
        logger.info("[orchestrator] ↗️  External redirect: %s @ %s", title, company)

    else:
        new_status = JobStatus.FAILED
        db.update_job_status(job_id, JobStatus.FAILED)
        logger.warning("[orchestrator] ❌ Failed: %s @ %s — %s", title, company, result.get("message"))

    return {
        "job_id":  job_id,
        "success": result["success"],
        "status":  new_status,
        "message": result.get("message", ""),
    }


def run_apply_queue(
    min_score: float = 0.72,
    limit: int = 20,
    dry_run: bool = False,
    delay_between_seconds: float = 8.0,
) -> list[dict]:
    """
    Process all queued jobs above threshold.
    Returns list of apply results.
    """
    from intelligence.tailor import tailor_resume

    queue = db.get_pending_queue(min_score=min_score, limit=limit)
    logger.info("[orchestrator] Apply queue: %d jobs to process", len(queue))

    results = []
    applied_count = 0

    for job in queue:
        # Tailor resume for this specific job
        tailor_result = tailor_resume(job)
        resume_pdf = tailor_result["resume_pdf_path"]
        job["resume_category"] = tailor_result["resume_category"]

        result = apply_to_job(job, resume_pdf, dry_run=dry_run)
        results.append(result)

        if result["success"]:
            applied_count += 1
            if applied_count % 10 == 0:
                notify("batch", count=applied_count)

        # Polite delay between applications
        if not dry_run:
            time.sleep(delay_between_seconds)

    logger.info(
        "[orchestrator] Apply run complete — %d/%d succeeded",
        applied_count, len(queue)
    )
    return results
