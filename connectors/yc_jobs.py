"""
YC Work at a Startup connector.
Scrapes https://www.workatastartup.com/jobs via requests + BeautifulSoup.
Filters to engineering roles matching our profile.
"""

import logging
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.workatastartup.com"
SEARCH_URL = (
    "https://www.workatastartup.com/jobs"
    "?demographic=any&hasEquity=any&hasSalary=any&industryTag=any"
    "&jobType=fulltime&remote=only&role=eng&sortBy=created_desc"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

TARGET_KEYWORDS = {
    "engineer", "developer", "backend", "full stack", "fullstack",
    "python", "node", "react", "typescript", "javascript", "ai", "ml",
    "software", "platform", "founding",
}

REJECT_KEYWORDS = {
    "senior", "lead", "principal", "staff", "director", "vp",
    "manager", "head of", "data scientist",
}


def _is_relevant(title: str) -> bool:
    t = title.lower()
    if any(rk in t for rk in REJECT_KEYWORDS):
        return False
    return any(kw in t for kw in TARGET_KEYWORDS)


class YCJobsConnector(BaseConnector):
    name = "yc_jobs"

    def fetch_jobs(self, limit: int = 10) -> list[dict]:
        try:
            resp = requests.get(SEARCH_URL, headers=HEADERS, timeout=25)
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("[yc_jobs] Request failed: %s", exc)
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        results: list[dict] = []

        # YC renders job cards with data attributes or structured divs
        job_cards = soup.select("div.job, div[data-job-id], article.job-card, .job-listing")

        # Fallback: find all links to /jobs/ paths
        if not job_cards:
            job_links = soup.select("a[href*='/jobs/']")
            job_cards = [link.find_parent(["div", "li", "article"]) for link in job_links if link.find_parent(["div", "li", "article"])]
            job_cards = list({id(c): c for c in job_cards if c}.values())  # dedupe

        for card in job_cards:
            if len(results) >= limit:
                break

            # Extract title
            title_el = (
                card.select_one("h2, h3, .job-title, [class*='title']")
                or card.select_one("a[href*='/jobs/']")
            )
            title = title_el.get_text(strip=True) if title_el else ""

            if not title or not _is_relevant(title):
                continue

            # Extract company
            company_el = card.select_one(
                ".company-name, [class*='company'], a[href*='/company/']"
            )
            company = company_el.get_text(strip=True) if company_el else ""

            # Extract URL
            link_el = card.select_one("a[href*='/jobs/']")
            if link_el:
                href = link_el.get("href", "")
                url = href if href.startswith("http") else f"{BASE_URL}{href}"
            else:
                continue

            if not company or not url:
                continue

            # Extract location / remote hint
            loc_el = card.select_one("[class*='location'], [class*='remote']")
            location = loc_el.get_text(strip=True) if loc_el else "Remote"
            remote_type = "remote" if "remote" in location.lower() else "onsite"

            # Extract salary
            salary_el = card.select_one("[class*='salary'], [class*='comp']")
            salary = salary_el.get_text(strip=True) if salary_el else ""

            # Extract tags/skills
            tag_els = card.select("[class*='tag'], [class*='skill'], [class*='tech']")
            skills = [t.get_text(strip=True).lower() for t in tag_els if t.get_text(strip=True)]

            results.append({
                "source":      self.name,
                "company":     company,
                "title":       title,
                "location":    location,
                "remote_type": remote_type,
                "salary":      salary,
                "url":         url,
                "description": card.get_text(separator=" ", strip=True)[:1000],
                "skills":      skills,
                "posted_at":   None,
            })
            time.sleep(0.1)

        logger.info("[yc_jobs] Fetched %d relevant jobs", len(results))
        return results
