"""
Match scoring engine — scores each job against Atin's profile.

Scoring breakdown (100 points total):
  Title Match         — 25 pts  (Tier 1 / Tier 2 / Tier 3 weighting)
  Skills Overlap      — 30 pts  (intersection of JD skills ∩ candidate skills)
  AI / Product Fit    — 15 pts  (LLM/AI/RAG/product signals in JD)
  Location Fit        — 15 pts  (remote > Bangalore > others > rejected locations)
  Seniority Guard     — 15 pts  (penalise senior-only / 5yr+ roles)

Score ≥ 0.72 → queue for auto-apply
Score ≥ 0.50 → shortlist (manual review)
Score < 0.50 → reject (skip)
"""

import logging
import re
from typing import Optional

from app.config import (
    APPLY_THRESHOLD,
    CANDIDATE_SKILLS,
    LOCATION_PRIORITY,
    REJECT_KEYWORDS,
    TIER1_TITLES,
    TIER2_TITLES,
    TIER3_TITLES,
)
from data.db import JobStatus

logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][a-z0-9.+#-]*", _normalize(text)))


def _contains_any(text: str, terms: list[str]) -> bool:
    t = _normalize(text)
    return any(term in t for term in terms)


# ── Sub-scorers ───────────────────────────────────────────────────────────────

def _score_title(title: str) -> tuple[float, str]:
    """Returns (points_0_to_25, reason)."""
    t = _normalize(title)

    if any(kw in t for kw in TIER1_TITLES):
        return 25.0, "Tier 1 title match"
    if any(kw in t for kw in TIER2_TITLES):
        return 18.0, "Tier 2 title match"
    if any(kw in t for kw in TIER3_TITLES):
        return 12.0, "Tier 3 title match (entry level)"

    # Partial keyword credit
    tech_keywords = {
        "engineer", "developer", "full stack", "backend", "frontend",
        "software", "product", "platform", "sde", "swe",
    }
    if any(kw in t for kw in tech_keywords):
        return 8.0, "Generic engineering title"

    return 0.0, "Title does not match target roles"


def _score_skills(job_skills: list[str], description: str, title: str = "") -> tuple[float, str]:
    """Returns (points_0_to_30, reason)."""
    jd_text = _normalize(description + " " + " ".join(job_skills))

    # When description is empty, infer skills from title keywords
    if not jd_text.strip() and title:
        title_lower = _normalize(title)
        inferred: list[str] = []
        title_skill_map = {
            "python": ["python"], "node": ["node.js", "javascript"],
            "react": ["react", "javascript"], "typescript": ["typescript"],
            "full stack": ["javascript", "typescript", "node.js", "react"],
            "fullstack": ["javascript", "typescript", "node.js", "react"],
            "mern": ["mongodb", "express", "react", "node.js"],
            "ai": ["ai", "llm"], "gen ai": ["ai", "llm", "openai"],
            "generative": ["ai", "llm"], "machine learning": ["python", "ai"],
            "backend": ["node.js", "python", "postgresql"],
            "java": ["java"], "spring": ["java"],
            "django": ["python", "django"], "fastapi": ["python", "fastapi"],
            "next": ["next.js", "react", "typescript"],
            "data": ["python", "sql", "postgresql"],
        }
        for kw, skills in title_skill_map.items():
            if kw in title_lower:
                inferred.extend(skills)
        jd_text = _normalize(" ".join(set(inferred)))

    jd_tokens = _tokenize(jd_text)

    # Normalize candidate skills to same tokenized form
    candidate_tokens = set()
    for skill in CANDIDATE_SKILLS:
        candidate_tokens.update(_tokenize(skill))

    overlap = jd_tokens & candidate_tokens
    ratio = len(overlap) / max(len(candidate_tokens), 1)
    points = min(30.0, ratio * 150)   # scale: 20% overlap → 30pts

    reason = f"Skills overlap: {len(overlap)} matched ({', '.join(list(overlap)[:6])})"
    return points, reason


def _score_ai_product_fit(title: str, description: str) -> tuple[float, str]:
    """Returns (points_0_to_15, reason)."""
    combined = _normalize(f"{title} {description}")
    ai_signals = [
        "ai", "llm", "rag", "vector", "embeddings", "openai", "gemini", "groq",
        "langchain", "agent", "nlp", "generative", "gpt", "machine learning",
        "whatsapp", "chatbot", "conversational", "document intelligence",
        "founding", "startup", "product engineer", "zero to one",
    ]
    matched = [s for s in ai_signals if s in combined]
    if len(matched) >= 4:
        return 15.0, f"Strong AI/product signals: {matched[:4]}"
    if len(matched) >= 2:
        return 10.0, f"AI/product signals: {matched[:3]}"
    if len(matched) == 1:
        return 5.0, f"Weak AI signal: {matched[0]}"
    return 0.0, "No AI/product signals"


def _score_location(location: str, description: str, title: str) -> tuple[float, str]:
    """Returns (points_0_to_15, reason)."""
    combined = _normalize(f"{location} {title} {description}")
    loc_lower = _normalize(location)

    # Hard reject — geo-restricted to places that typically don't hire India
    reject_locations = [
        "usa only", "us only", "eu only", "uk only",
        "onsite only new york", "onsite only london",
        "no india", "must be in usa", "must be based in us",
        "united states only", "north america only",
    ]
    if any(r in combined for r in reject_locations):
        return 0.0, "Location explicitly excludes India"

    # US/EU remote (not for India-based candidates)
    us_eu_remote = [
        "remote, united states", "remote, us", "remote us",
        "remote, canada", "remote, uk", "remote, europe",
        "remote (us)", "remote (usa)", "us remote", "usa remote",
    ]
    if any(r in loc_lower for r in us_eu_remote):
        return 2.0, f"Remote but US/EU only: {location}"

    # True global/India-friendly remote
    if "worldwide" in loc_lower or "global" in loc_lower:
        return 15.0, "Worldwide remote"
    if loc_lower.strip() == "remote":
        return 15.0, "Remote role"
    if "remote" in loc_lower and "india" in loc_lower:
        return 15.0, "Remote, India"

    # Indian cities
    if "bangalore" in combined or "bengaluru" in combined:
        return 13.0, "Bangalore (top preference)"
    if any(loc in combined for loc in ["hyderabad", "pune", "gurgaon", "gurugram", "noida", "delhi", "mumbai"]):
        return 11.0, "Preferred Indian city"
    if "india" in combined:
        return 12.0, "India-wide"   # bumped from 8 → 12 (this IS our market)

    # Some remote signal in description even if location is ambiguous
    if "remote" in combined:
        return 10.0, "Remote signal in JD (location ambiguous)"

    return 4.0, "Unknown/international location"


def _score_seniority(title: str, description: str) -> tuple[float, str]:
    """Returns (points_0_to_15, reason). Penalises senior/5yr+ roles."""
    combined = _normalize(f"{title} {description}")

    # Hard penalties
    hard_reject = [
        "5+ years", "6+ years", "7+ years", "8+ years", "10+ years",
        "minimum 5 years", "at least 5 years",
        "senior engineer", "staff engineer", "principal engineer",
        "engineering manager", "tech lead",
    ]
    if any(r in combined for r in hard_reject):
        return 0.0, "Senior-only or 5yr+ experience required"

    # Mild penalty
    mild_penalty = ["3+ years", "3-5 years", "4+ years", "lead engineer"]
    if any(r in combined for r in mild_penalty):
        return 6.0, "3-4yr experience preference (border case)"

    # Positive signals — explicit entry-level markers
    positive = [
        "0-2 years", "entry level", "fresher", "graduate", "junior",
        "new grad", "recent graduate", "0-1 year", "1-2 years",
        "internship", "associate engineer", "immediate joiner",
        "sde 1", "sde-1", "sde1", "l1", "l-1",   # Indian levelling
    ]
    if any(p in combined for p in positive):
        return 15.0, "Entry-level / fresher role"

    return 12.0, "Seniority not specified (applying)"


# ── Reject keywords check ─────────────────────────────────────────────────────

def _is_hard_reject(title: str, description: str) -> Optional[str]:
    """Returns rejection reason string if hard reject, else None."""
    combined = _normalize(f"{title} {description}")
    for kw in REJECT_KEYWORDS:
        if kw in combined:
            return f"Hard reject keyword: '{kw}'"
    return None


# ── Main scorer ───────────────────────────────────────────────────────────────

def score_job(job: dict) -> tuple[float, dict]:
    """
    Score a job against Atin's profile.

    Returns:
        (score_0_to_1, breakdown_dict)
    """
    title       = job.get("title") or job.get("job_title", "")
    description = job.get("description", "")
    location    = job.get("location", "")
    skills      = job.get("skills", [])

    # Hard reject check
    reject_reason = _is_hard_reject(title, description)
    if reject_reason:
        return 0.0, {"rejected": reject_reason}

    t_pts, t_reason    = _score_title(title)
    s_pts, s_reason    = _score_skills(skills, description, title)  # title fallback when desc empty
    ai_pts, ai_reason  = _score_ai_product_fit(title, description)
    l_pts, l_reason    = _score_location(location, description, title)
    sr_pts, sr_reason  = _score_seniority(title, description)

    total = t_pts + s_pts + ai_pts + l_pts + sr_pts     # max 100
    score = round(total / 100.0, 3)

    breakdown = {
        "title":     {"pts": t_pts,  "max": 25, "reason": t_reason},
        "skills":    {"pts": s_pts,  "max": 30, "reason": s_reason},
        "ai_fit":    {"pts": ai_pts, "max": 15, "reason": ai_reason},
        "location":  {"pts": l_pts,  "max": 15, "reason": l_reason},
        "seniority": {"pts": sr_pts, "max": 15, "reason": sr_reason},
        "total_pts": total,
        "score":     score,
    }

    logger.debug(
        "[matcher] %s @ %s → %.0f/100 (%.0f%%)",
        title, job.get("company", "?"), total, score * 100
    )
    return score, breakdown


def determine_status(score: float, threshold: float = APPLY_THRESHOLD) -> str:
    """Map score to job status."""
    if score >= threshold:
        return JobStatus.QUEUED
    if score >= 0.50:
        return JobStatus.SHORTLISTED
    return "rejected"
