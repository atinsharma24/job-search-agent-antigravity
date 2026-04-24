"""
Wellfound connector — re-uses the wellfound portion of job_discovery_feeder.py.
Since the feeder runs both LinkedIn + Wellfound in one pass, we share
the discovery output with the LinkedIn connector via a temp file and
pick the wellfound entries out (identified by URL domain).
For simplicity: we call the feeder with a larger limit and filter by URL.
"""

import json
import logging
import subprocess
import sys
from pathlib import Path

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)

VAULT_ROOT    = Path(__file__).resolve().parents[1]
FEEDER_SCRIPT = VAULT_ROOT / "scripts" / "job_discovery_feeder.py"
WELLFOUND_DOMAINS = ("wellfound.com", "angel.co")


class WellfoundConnector(BaseConnector):
    name = "wellfound"

    def fetch_jobs(self, limit: int = 10) -> list[dict]:
        # Run feeder with a higher limit so wellfound results are included
        cmd = [
            sys.executable,
            str(FEEDER_SCRIPT),
            "--limit", str(limit * 3),   # over-fetch so wellfound gets its share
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
            logger.warning("[wellfound] discovery feeder timed out")
            return []
        except Exception as exc:
            logger.warning("[wellfound] failed to launch feeder: %s", exc)
            return []

        raw_output = result.stdout.strip()
        if not raw_output:
            return []

        try:
            jobs = json.loads(raw_output)
        except json.JSONDecodeError:
            return []

        normalized: list[dict] = []
        for job in jobs:
            if len(normalized) >= limit:
                break
            url = job.get("application_url", "")
            if not any(d in url for d in WELLFOUND_DOMAINS):
                continue
            normalized.append({
                "source":      self.name,
                "company":     job.get("company", ""),
                "title":       job.get("job_title", ""),
                "location":    "",
                "remote_type": "",
                "salary":      "",
                "url":         url,
                "description": "",
                "skills":      job.get("required_stack", []),
                "posted_at":   None,
            })

        logger.info("[wellfound] Fetched %d jobs", len(normalized))
        return normalized
