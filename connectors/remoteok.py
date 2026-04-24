"""
RemoteOK connector — uses the public JSON API (no auth needed).
Endpoint: https://remoteok.com/api
"""

import logging
import time
from typing import Optional

import requests

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)

API_URL = "https://remoteok.com/api"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; job-search-agent/1.0)",
}

# Tags that map to our target role keywords
TARGET_TAGS = {
    "javascript", "typescript", "python", "react", "nextjs", "next.js",
    "nodejs", "node.js", "nodejs", "backend", "fullstack", "full-stack",
    "ai", "machine-learning", "llm", "engineer", "developer",
    "fastapi", "django", "java", "spring",
}


def _is_relevant(job: dict) -> bool:
    """Quick relevance filter on tag set."""
    tags = {t.lower() for t in (job.get("tags") or [])}
    return bool(tags & TARGET_TAGS)


def _safe_salary(job: dict) -> str:
    lo = job.get("salary_min")
    hi = job.get("salary_max")
    if lo and hi:
        return f"${lo:,}–${hi:,}"
    if lo:
        return f"${lo:,}+"
    return ""


def _extract_skills(job: dict) -> list[str]:
    return [t.lower() for t in (job.get("tags") or []) if t]


def _posted_at(job: dict) -> Optional[str]:
    raw = job.get("date")
    if not raw:
        return None
    # API returns ISO 8601 — truncate to date
    return str(raw)[:10]


class RemoteOKConnector(BaseConnector):
    name = "remoteok"

    def fetch_jobs(self, limit: int = 10) -> list[dict]:
        try:
            resp = requests.get(API_URL, headers=HEADERS, timeout=20)
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("[remoteok] API request failed: %s", exc)
            return []

        try:
            data = resp.json()
        except Exception as exc:
            logger.warning("[remoteok] JSON parse failed: %s", exc)
            return []

        # First entry is metadata, skip it
        listings = [item for item in data if isinstance(item, dict) and item.get("id")]

        results: list[dict] = []
        for raw in listings:
            if len(results) >= limit:
                break

            if not _is_relevant(raw):
                continue

            company = raw.get("company", "").strip()
            title   = raw.get("position", "").strip()
            url     = raw.get("url", "").strip()

            if not company or not title or not url:
                continue

            results.append({
                "source":      self.name,
                "company":     company,
                "title":       title,
                "location":    raw.get("location", "Worldwide"),
                "remote_type": "remote",
                "salary":      _safe_salary(raw),
                "url":         url,
                "description": raw.get("description", ""),
                "skills":      _extract_skills(raw),
                "posted_at":   _posted_at(raw),
            })
            time.sleep(0.05)  # polite crawl

        logger.info("[remoteok] Fetched %d relevant jobs", len(results))
        return results
