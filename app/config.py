"""
Centralized configuration — all paths, thresholds, and env vars in one place.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ── Paths ────────────────────────────────────────────────────────────────────

VAULT_ROOT = Path(__file__).resolve().parents[1]

# Load .env from vault root (silently if not present)
load_dotenv(VAULT_ROOT / ".env")

CORE_VAULT        = VAULT_ROOT / "core_vault"
SCRIPTS_DIR       = VAULT_ROOT / "scripts"
RESUMES_DIR       = VAULT_ROOT / "resumes_and_docs"
CATEGORIES_DIR    = RESUMES_DIR / "categories" / "md"
TAILORED_DIR      = RESUMES_DIR / "tailored"
ACTIVE_CTX_DIR    = VAULT_ROOT / "active_application_context"
LOGS_DIR          = VAULT_ROOT / "logs"
DATA_DIR          = VAULT_ROOT / "data"
PLAYWRIGHT_DIR    = ACTIVE_CTX_DIR / "playwright"
OUTPUT_DIR        = VAULT_ROOT / "output" / "playwright"

FACT_SHEET_PATH   = CORE_VAULT / "01_atomic_fact_sheet.json"
LOGISTICS_PATH    = CORE_VAULT / "06_logistics_mapping.json"
TRACKER_PATH      = ACTIVE_CTX_DIR / "job_applications_tracker.md"
LATEST_RESUME_PDF = RESUMES_DIR / "LatestResume.pdf"
STAGED_RESUME_MD  = ACTIVE_CTX_DIR / "staged_application_resume.md"
STAGED_RESUME_PDF = ACTIVE_CTX_DIR / "staged_application_resume.pdf"

# ── LLM Config ───────────────────────────────────────────────────────────────

GROQ_API_KEY      = os.getenv("GROQ_API_KEY", "")
OPENAI_API_KEY    = os.getenv("OPENAI_API_KEY", "")
GEMINI_API_KEY    = os.getenv("GEMINI_API_KEY", "")

SCOUT_MODEL       = os.getenv("SCOUT_MODEL", "llama3-8b-8192")
EXEC_MODEL        = os.getenv("EXEC_MODEL", "llama3-70b-8192")

# ── Pipeline Behaviour ────────────────────────────────────────────────────────

# Modes: scout_only | approval | auto | conservative
PIPELINE_MODE     = os.getenv("PIPELINE_MODE", "approval")

# Score threshold (0.0–1.0) to auto-queue a job for application
APPLY_THRESHOLD   = float(os.getenv("APPLY_THRESHOLD", "0.72"))

# True = never actually submit; screenshots only
DRY_RUN           = os.getenv("DRY_RUN", "0").strip().lower() in ("1", "true", "yes")

# Per-connector job discovery limit
DISCOVERY_LIMIT   = int(os.getenv("DISCOVERY_LIMIT", "10"))

# ── Playwright ────────────────────────────────────────────────────────────────

LINKEDIN_HEADLESS   = os.getenv("LINKEDIN_PLAYWRIGHT_HEADLESS", "0").strip().lower() in ("1", "true", "yes")
WELLFOUND_HEADLESS  = os.getenv("WELLFOUND_PLAYWRIGHT_HEADLESS", "0").strip().lower() in ("1", "true", "yes")

LINKEDIN_PROFILE_DIR  = PLAYWRIGHT_DIR / "linkedin-profile"
WELLFOUND_PROFILE_DIR = PLAYWRIGHT_DIR / "wellfound-profile"

# ── Notifications ─────────────────────────────────────────────────────────────

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID", "")

# ── Dashboard ─────────────────────────────────────────────────────────────────

DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "127.0.0.1")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "8080"))

# ── Scheduler times (IST = UTC+5:30) ─────────────────────────────────────────
# APScheduler uses UTC internally; these are the IST hours converted.
# 8 AM IST  = 02:30 UTC
# 1 PM IST  = 07:30 UTC
# 8 PM IST  = 14:30 UTC

SCHED_SCOUT_HOUR, SCHED_SCOUT_MIN    = 2, 30
SCHED_APPLY_HOUR, SCHED_APPLY_MIN    = 7, 30
SCHED_RETRY_HOUR, SCHED_RETRY_MIN    = 14, 30

# ── Job Targeting Rules ───────────────────────────────────────────────────────

TIER1_TITLES = [
    "software engineer", "backend engineer", "full stack engineer",
    "full-stack engineer", "product engineer", "founding engineer",
    "ai engineer", "platform engineer", "ml engineer",
    "machine learning engineer",
]

TIER2_TITLES = [
    "java developer", "spring boot developer", "mern developer",
    "node.js developer", "nodejs developer", "react developer",
    "frontend engineer", "frontend developer",
]

TIER3_TITLES = [
    "sde intern", "software intern", "fresher", "graduate engineer",
    "associate software engineer", "junior software engineer",
    "trainee engineer",
]

REJECT_KEYWORDS = [
    "senior only", "5+ years", "8+ years", "10+ years",
    "bpo", "call center", "customer support", "sales executive",
    "business development", "telecaller",
]

LOCATION_PRIORITY = [
    "remote", "bangalore", "bengaluru",
    "hyderabad", "pune", "gurgaon", "gurugram", "noida",
]

# Our full tech stack (for skills overlap scoring)
CANDIDATE_SKILLS = {
    "javascript", "typescript", "python", "sql", "java",
    "react", "react.js", "next.js", "nextjs", "react native",
    "redux", "redux toolkit", "tailwindcss", "tailwind",
    "node.js", "nodejs", "express", "express.js", "nestjs", "django", "fastapi",
    "postgresql", "postgres", "mongodb", "chromadb", "pgvector", "dynamodb",
    "openai", "gemini", "groq", "rag", "langchain", "vector", "embeddings",
    "llm", "ai", "machine learning", "prompt engineering",
    "docker", "github actions", "aws", "vercel", "ci/cd",
    "mern", "rest", "websocket", "webhook",
    "prisma", "supabase", "razorpay",
}
