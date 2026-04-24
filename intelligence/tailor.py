"""
Resume tailoring engine.

Selects the best resume category for the job, injects JD-specific keywords,
generates a staged PDF, and returns the path for use in form upload.

Delegates to the existing scripts/apply_io_handler.py to stay DRY.
"""

import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from intelligence.llm_client import extract_keywords_from_jd

logger = logging.getLogger(__name__)

VAULT_ROOT        = Path(__file__).resolve().parents[1]
IO_HANDLER        = VAULT_ROOT / "scripts" / "apply_io_handler.py"
CATEGORIES_DIR    = VAULT_ROOT / "resumes_and_docs" / "categories" / "md"
STAGED_RESUME_PDF = VAULT_ROOT / "active_application_context" / "staged_application_resume.pdf"
LATEST_RESUME_PDF = VAULT_ROOT / "resumes_and_docs" / "LatestResume.pdf"

# Map role patterns → resume category filenames (without .md)
CATEGORY_MAP = [
    (["ai", "llm", "rag", "vector", "nlp", "machine learning", "generative"],   "Backend_AI_Specialist"),
    (["full stack", "fullstack", "mern", "product engineer", "founding"],         "AI_Integrated_FullStack"),
    (["frontend", "react", "next.js", "ui engineer"],                            "AI_Integrated_FullStack"),
    (["cloud", "devops", "platform", "infrastructure", "aws", "kubernetes"],      "Cloud_Native_FullStack"),
    (["prompt", "gen ai", "genai", "content", "nlg"],                            "GenAI_Prompt_Engineer"),
    (["backend", "node", "python", "django", "fastapi", "express", "java"],      "Backend_AI_Specialist"),
]
DEFAULT_CATEGORY = "AI_Integrated_FullStack"


def _pick_category(title: str, description: str) -> str:
    """Pick the best matching resume category for this job."""
    combined = (f"{title} {description}").lower()
    for keywords, category in CATEGORY_MAP:
        if any(kw in combined for kw in keywords):
            # Verify the file actually exists
            if (CATEGORIES_DIR / f"{category}.md").exists():
                return category
    # Fall through to default
    if (CATEGORIES_DIR / f"{DEFAULT_CATEGORY}.md").exists():
        return DEFAULT_CATEGORY
    # If nothing exists, return first available
    available = sorted(CATEGORIES_DIR.glob("*.md"))
    return available[0].stem if available else DEFAULT_CATEGORY


def tailor_resume(job: dict) -> dict:
    """
    Tailor resume for the given job.

    Returns:
        {
            "success":          bool,
            "resume_category":  str,
            "resume_pdf_path":  str,     # path to the PDF to upload
            "keywords":         list[str],
            "error":            str | None,
        }
    """
    title       = job.get("title") or job.get("job_title", "Unknown Role")
    company     = job.get("company", "Unknown Company")
    description = job.get("description", "")
    url         = job.get("url", job.get("application_url", ""))
    skills      = job.get("skills", [])

    # 1. Pick resume category
    category = _pick_category(title, description)
    logger.info("[tailor] Picked category '%s' for: %s @ %s", category, title, company)

    # 2. Extract keywords (LLM if available, else from skills list)
    if description:
        keywords = extract_keywords_from_jd(description, title)
    else:
        keywords = [s.lower() for s in skills if s]

    # Cap keywords to 8 most relevant
    keywords = keywords[:8]

    # 3. Build payload for apply_io_handler.py
    payload = {
        "resume_category":  category,
        "changed_keywords": keywords,
        "company":          company,
        "job_title":        title,
        "application_url":  url,
    }

    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as tmp:
            json.dump(payload, tmp)
            tmp_path = tmp.name

        result = subprocess.run(
            [sys.executable, str(IO_HANDLER), "--payload-file", tmp_path],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(VAULT_ROOT / "scripts"),
        )

        Path(tmp_path).unlink(missing_ok=True)

        if result.returncode == 0:
            out = json.loads(result.stdout.strip())
            pdf_path = out.get("staged_resume_pdf_path", str(STAGED_RESUME_PDF))
            logger.info("[tailor] Staged resume PDF: %s", pdf_path)
            return {
                "success":         True,
                "resume_category": category,
                "resume_pdf_path": pdf_path,
                "keywords":        keywords,
                "error":           None,
            }
        else:
            err = result.stderr.strip()[:300]
            logger.warning("[tailor] IO handler failed: %s", err)
            # Fallback to latest resume
            return _fallback(category, keywords, f"io_handler error: {err}")

    except Exception as exc:
        logger.warning("[tailor] Exception during tailoring: %s", exc)
        return _fallback(category, keywords, str(exc))


def _fallback(category: str, keywords: list[str], error: str) -> dict:
    """Use the base LatestResume.pdf if tailoring fails."""
    fallback_pdf = str(LATEST_RESUME_PDF) if LATEST_RESUME_PDF.exists() else str(STAGED_RESUME_PDF)
    logger.warning("[tailor] Using fallback resume: %s", fallback_pdf)
    return {
        "success":         False,
        "resume_category": category,
        "resume_pdf_path": fallback_pdf,
        "keywords":        keywords,
        "error":           error,
    }


def get_resume_pdf_path() -> str:
    """Returns the staged PDF path if it exists, else LatestResume.pdf."""
    if STAGED_RESUME_PDF.exists():
        return str(STAGED_RESUME_PDF)
    if LATEST_RESUME_PDF.exists():
        return str(LATEST_RESUME_PDF)
    raise FileNotFoundError("No resume PDF found. Expected at resumes_and_docs/LatestResume.pdf")
