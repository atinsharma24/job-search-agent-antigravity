"""
LLM provider abstraction — tries Groq first, falls back to OpenAI, then Gemini.
All methods return plain strings or None if no LLM is configured.
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


def _groq_client():
    key = os.getenv("GROQ_API_KEY", "")
    if not key:
        return None
    try:
        from groq import Groq
        return Groq(api_key=key)
    except Exception:
        return None


def _openai_client():
    key = os.getenv("OPENAI_API_KEY", "")
    if not key:
        return None
    try:
        from openai import OpenAI
        return OpenAI(api_key=key)
    except Exception:
        return None


def _gemini_available() -> bool:
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        return False
    try:
        import google.generativeai  # noqa: F401
        return True
    except Exception:
        return False


def _call_groq(prompt: str, model: str = "llama3-8b-8192") -> Optional[str]:
    client = _groq_client()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=512,
        )
        return resp.choices[0].message.content.strip()
    except Exception as exc:
        logger.debug("[llm/groq] call failed: %s", exc)
        return None


def _call_openai(prompt: str, model: str = "gpt-4o-mini") -> Optional[str]:
    client = _openai_client()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=512,
        )
        return resp.choices[0].message.content.strip()
    except Exception as exc:
        logger.debug("[llm/openai] call failed: %s", exc)
        return None


def _call_gemini(prompt: str, model: str = "gemini-1.5-flash") -> Optional[str]:
    key = os.getenv("GEMINI_API_KEY", "")
    if not key:
        return None
    try:
        import google.generativeai as genai
        genai.configure(api_key=key)
        m = genai.GenerativeModel(model)
        resp = m.generate_content(prompt)
        return resp.text.strip()
    except Exception as exc:
        logger.debug("[llm/gemini] call failed: %s", exc)
        return None


def llm_call(prompt: str) -> Optional[str]:
    """Try Groq → OpenAI → Gemini. Returns None if all fail."""
    result = _call_groq(prompt)
    if result:
        return result
    result = _call_openai(prompt)
    if result:
        return result
    result = _call_gemini(prompt)
    return result


def extract_keywords_from_jd(job_description: str, title: str) -> list[str]:
    """
    Use LLM to extract tech keywords from a JD.
    Falls back to simple regex extraction if no LLM is available.
    """
    if not job_description.strip():
        return []

    prompt = f"""Extract the most important technical keywords from this job description.
Return ONLY a comma-separated list of keywords (technologies, frameworks, skills).
No explanation. No bullets. Just keywords separated by commas.

Job Title: {title}
Job Description (first 1500 chars):
{job_description[:1500]}

Keywords:"""

    result = llm_call(prompt)
    if result:
        return [kw.strip().lower() for kw in result.split(",") if kw.strip()]

    # Fallback: simple keyword extraction
    import re
    from app.config import CANDIDATE_SKILLS
    words = re.findall(r"\b[a-zA-Z][a-zA-Z0-9.+#-]{2,}\b", job_description)
    found = []
    for word in words:
        if word.lower() in CANDIDATE_SKILLS:
            if word.lower() not in found:
                found.append(word.lower())
    return found[:15]


def generate_cover_letter(company: str, title: str, description: str) -> Optional[str]:
    """Generate a short, targeted cover letter. Returns None if no LLM."""
    prompt = f"""Write a concise, professional cover letter (max 150 words) for this job.

Candidate: Atin Sharma — Founding Engineer at OpenBiz, B.Tech CS from VIT.
Built WhatsApp AI assistant (VyaparGPT) used by 40+ SMB pilot users.
Reduced PostgreSQL API latency 40%. Immediate joiner. Salary: 15-18 LPA.

Company: {company}
Role: {title}
JD (truncated): {description[:800]}

Write the cover letter body only (no "Dear Hiring Manager" header needed):"""

    return llm_call(prompt)
