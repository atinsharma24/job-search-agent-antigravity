"""
APScheduler — 3 scheduled runs per day (IST):

  08:00 AM → Scout run  (discover + score all portals)
  01:00 PM → Apply run  (apply to queued jobs)
  08:00 PM → Retry run  (retry CAPTCHA / failed jobs)
"""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import (
    SCHED_APPLY_HOUR, SCHED_APPLY_MIN,
    SCHED_RETRY_HOUR, SCHED_RETRY_MIN,
    SCHED_SCOUT_HOUR, SCHED_SCOUT_MIN,
    DRY_RUN, PIPELINE_MODE,
)
from app.pipeline import run_apply, run_retry, run_scout

logger = logging.getLogger(__name__)


def _scout_job() -> None:
    logger.info("[scheduler] Triggering scheduled SCOUT run")
    try:
        summary = run_scout(dry_run=DRY_RUN)
        logger.info("[scheduler] Scout done: %s", summary)
    except Exception as exc:
        logger.error("[scheduler] Scout job crashed: %s", exc, exc_info=True)


def _apply_job() -> None:
    if PIPELINE_MODE == "scout_only":
        logger.info("[scheduler] Mode=scout_only — skipping apply job")
        return
    logger.info("[scheduler] Triggering scheduled APPLY run")
    try:
        summary = run_apply(dry_run=DRY_RUN)
        logger.info("[scheduler] Apply done: %s", summary)
    except Exception as exc:
        logger.error("[scheduler] Apply job crashed: %s", exc, exc_info=True)


def _retry_job() -> None:
    if PIPELINE_MODE == "scout_only":
        return
    logger.info("[scheduler] Triggering scheduled RETRY run")
    try:
        summary = run_retry(dry_run=DRY_RUN)
        logger.info("[scheduler] Retry done: %s", summary)
    except Exception as exc:
        logger.error("[scheduler] Retry job crashed: %s", exc, exc_info=True)


def create_scheduler() -> BackgroundScheduler:
    """Build and return a configured (not yet started) scheduler."""
    scheduler = BackgroundScheduler(timezone="UTC")

    # 8:00 AM IST = 02:30 UTC
    scheduler.add_job(
        _scout_job,
        CronTrigger(hour=SCHED_SCOUT_HOUR, minute=SCHED_SCOUT_MIN, timezone="UTC"),
        id="scout",
        name="Daily Scout (8 AM IST)",
        replace_existing=True,
    )

    # 1:00 PM IST = 07:30 UTC
    scheduler.add_job(
        _apply_job,
        CronTrigger(hour=SCHED_APPLY_HOUR, minute=SCHED_APPLY_MIN, timezone="UTC"),
        id="apply",
        name="Daily Apply Queue (1 PM IST)",
        replace_existing=True,
    )

    # 8:00 PM IST = 14:30 UTC
    scheduler.add_job(
        _retry_job,
        CronTrigger(hour=SCHED_RETRY_HOUR, minute=SCHED_RETRY_MIN, timezone="UTC"),
        id="retry",
        name="Daily Retry Queue (8 PM IST)",
        replace_existing=True,
    )

    return scheduler
