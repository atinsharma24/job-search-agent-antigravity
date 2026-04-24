"""
LinkedIn connector — delegates to the existing scripts/job_discovery_feeder.py
via subprocess so the Playwright scraping logic stays 100% intact.
"""

import json
import logging
import subprocess
import sys
from pathlib import Path

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)

VAULT_ROOT     = Path(__file__).resolve().parents[1]
FEEDER_SCRIPT  = VAULT_ROOT / "scripts" / "job_discovery_feeder.py"


class LinkedInConnector(BaseConnector):
    name = "linkedin"

    def fetch_jobs(self, limit: int = 10) -> list[dict]:
        cmd = [
            sys.executable,
            str(FEEDER_SCRIPT),
            "--limit", str(limit),
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=180,
                cwd=str(VAULT_ROOT / "scripts"),
            )
        except subprocess.TimeoutExpired:
            logger.warning("[linkedin] discovery feeder timed out")
            return []
        except Exception as exc:
            logger.warning("[linkedin] failed to launch feeder: %s", exc)
            return []

        if result.returncode != 0:
            logger.warning("[linkedin] feeder exited %d: %s", result.returncode, result.stderr[:500])

        raw_output = result.stdout.strip()
        if not raw_output:
            return []

        try:
            jobs = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            logger.warning("[linkedin] JSON parse failed: %s | output: %s", exc, raw_output[:200])
            return []

        normalized: list[dict] = []
        for job in jobs:
            if not isinstance(job, dict):
                continue
            url = job.get("application_url", "")
            if not url:
                continue
            normalized.append({
                "source":      self.name,
                "company":     job.get("company", ""),
                "title":       job.get("job_title", ""),
                "location":    "India",
                "remote_type": "",
                "salary":      "",
                "url":         url,
                "description": "",
                "skills":      job.get("required_stack", []),
                "posted_at":   None,
            })

        logger.info("[linkedin] Fetched %d jobs", len(normalized))
        return normalized
