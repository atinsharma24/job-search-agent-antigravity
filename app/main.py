#!/usr/bin/env python3
"""
Autonomous Job Application System — Entry Point
================================================

Usage:
  python app/main.py                   # Start scheduler + dashboard (normal mode)
  python app/main.py --scout           # One-time scout run then exit
  python app/main.py --apply           # One-time apply run then exit
  python app/main.py --retry           # One-time retry run then exit
  python app/main.py --full            # Scout + apply immediately then exit
  python app/main.py --dashboard       # Dashboard only (no scheduler)
  python app/main.py --dry-run         # Any mode without submitting applications
  python app/main.py --scout --dry-run # Safe test: discover jobs, score, no apply

Env vars (see .env.example):
  PIPELINE_MODE  — scout_only | approval | auto | conservative
  APPLY_THRESHOLD — 0.72 default
  DRY_RUN        — 0|1
  DASHBOARD_PORT — 8080 default
"""

import argparse
import logging
import os
import sys
import time
from pathlib import Path

# Ensure vault root is importable as a package root
VAULT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VAULT_ROOT))

# Load .env first, before any other imports
from dotenv import load_dotenv
load_dotenv(VAULT_ROOT / ".env")

from app.config import (
    DASHBOARD_HOST, DASHBOARD_PORT, DRY_RUN as CONFIG_DRY_RUN,
    PIPELINE_MODE, APPLY_THRESHOLD,
)
from data.db import init_db


# ── Logging ───────────────────────────────────────────────────────────────────

def setup_logging(verbose: bool = False) -> None:
    log_dir = VAULT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)

    level = logging.DEBUG if verbose else logging.INFO
    fmt   = "%(asctime)s  %(levelname)-7s  %(name)s — %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_dir / "agent.log", encoding="utf-8"),
    ]
    logging.basicConfig(level=level, format=fmt, datefmt=datefmt, handlers=handlers)

    # Quiet noisy libs
    for lib in ("httpx", "httpcore", "uvicorn.access", "apscheduler"):
        logging.getLogger(lib).setLevel(logging.WARNING)


logger = logging.getLogger("main")


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Autonomous Job Application System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--scout",     action="store_true", help="One-time scout run")
    mode.add_argument("--apply",     action="store_true", help="One-time apply run")
    mode.add_argument("--retry",     action="store_true", help="One-time retry run")
    mode.add_argument("--full",      action="store_true", help="Scout + apply immediately")
    mode.add_argument("--dashboard", action="store_true", help="Dashboard only")

    p.add_argument("--dry-run",  action="store_true",  help="Score/discover only, no submissions")
    p.add_argument("--verbose",  action="store_true",  help="Debug logging")
    p.add_argument("--no-dashboard", action="store_true", help="Suppress dashboard in daemon mode")
    return p.parse_args()


# ── Banner ────────────────────────────────────────────────────────────────────

def print_banner(dry_run: bool) -> None:
    mode_str = PIPELINE_MODE.upper()
    dry_str  = "  ⚠️  DRY-RUN — no real submissions" if dry_run else ""
    print(f"""
╔══════════════════════════════════════════════════════╗
║   🤖  Autonomous Job Application Agent               ║
║   Candidate : Atin Sharma                            ║
║   Mode      : {mode_str:<38}║
║   Threshold : {APPLY_THRESHOLD*100:.0f}%{dry_str:<33}║
║   Dashboard : http://{DASHBOARD_HOST}:{DASHBOARD_PORT}                     ║
╚══════════════════════════════════════════════════════╝
""")


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> int:
    args   = parse_args()
    dry    = args.dry_run or CONFIG_DRY_RUN

    setup_logging(args.verbose)
    init_db()
    print_banner(dry)

    # ── One-shot modes ───────────────────────────────────────────────────────
    if args.scout:
        from app.pipeline import run_scout
        summary = run_scout(dry_run=dry)
        _print_summary("Scout", summary)
        return 0

    if args.apply:
        from app.pipeline import run_apply
        summary = run_apply(dry_run=dry)
        _print_summary("Apply", summary)
        return 0

    if args.retry:
        from app.pipeline import run_retry
        summary = run_retry(dry_run=dry)
        _print_summary("Retry", summary)
        return 0

    if args.full:
        from app.pipeline import run_full
        summary = run_full(dry_run=dry)
        _print_summary("Full", summary)
        return 0

    # ── Dashboard-only mode ──────────────────────────────────────────────────
    if args.dashboard:
        from dashboard.server import start_dashboard
        start_dashboard(DASHBOARD_HOST, DASHBOARD_PORT)
        logger.info("Dashboard running. Press Ctrl+C to stop.")
        _block_forever()
        return 0

    # ── Daemon mode (default) ─────────────────────────────────────────────────
    # Start dashboard in background thread
    if not args.no_dashboard:
        from dashboard.server import start_dashboard
        start_dashboard(DASHBOARD_HOST, DASHBOARD_PORT)

    # Start APScheduler
    from app.scheduler import create_scheduler
    scheduler = create_scheduler()
    scheduler.start()
    logger.info("[main] Scheduler started with %d jobs", len(scheduler.get_jobs()))
    for job in scheduler.get_jobs():
        logger.info("  → %s | next: %s", job.name, job.next_run_time)

    logger.info("[main] Agent running. Press Ctrl+C to stop.")
    print(f"\n  ✅ Agent is live. Open http://{DASHBOARD_HOST}:{DASHBOARD_PORT} for dashboard.\n")

    try:
        _block_forever()
    except (KeyboardInterrupt, SystemExit):
        logger.info("[main] Shutting down...")
        scheduler.shutdown(wait=False)

    return 0


def _block_forever() -> None:
    while True:
        time.sleep(1)


def _print_summary(label: str, summary: dict) -> None:
    print(f"\n{'─'*50}")
    print(f"  {label} Summary")
    print(f"{'─'*50}")
    for k, v in summary.items():
        if not isinstance(v, (list, dict)):
            print(f"  {k:<22}: {v}")
    print(f"{'─'*50}\n")


if __name__ == "__main__":
    raise SystemExit(main())
