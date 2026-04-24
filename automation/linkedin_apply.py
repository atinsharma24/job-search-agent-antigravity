"""
LinkedIn Easy Apply wrapper — calls existing playwright_linkedin_easy_apply.py as subprocess.
"""

import json
import logging
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

VAULT_ROOT    = Path(__file__).resolve().parents[1]
APPLY_SCRIPT  = VAULT_ROOT / "scripts" / "playwright_linkedin_easy_apply.py"

EXIT_SUCCESS          = 0
EXIT_GENERIC_FAILURE  = 1
EXIT_CAPTCHA          = 10
EXIT_EXTERNAL_REDIRECT = 11
EXIT_LOGIN_REQUIRED   = 12


def apply(application_url: str, resume_pdf_path: str, dry_run: bool = False) -> dict:
    """
    Attempt LinkedIn Easy Apply.

    Returns:
        {
            "success":    bool,
            "exit_code":  int,
            "status":     "applied" | "captcha" | "login_required" | "external" | "failed",
            "message":    str,
        }
    """
    cmd = [
        sys.executable,
        str(APPLY_SCRIPT),
        "--application-url", application_url,
        "--resume-path", resume_pdf_path,
    ]
    if dry_run:
        cmd.append("--dry-run")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
            cwd=str(VAULT_ROOT / "scripts"),
        )
    except subprocess.TimeoutExpired:
        return _result(False, EXIT_GENERIC_FAILURE, "timeout", "Playwright timed out after 5 minutes")
    except Exception as exc:
        return _result(False, EXIT_GENERIC_FAILURE, "failed", f"subprocess error: {exc}")

    code = result.returncode
    raw = (result.stdout or result.stderr or "").strip()

    if code == EXIT_SUCCESS:
        return _result(True, code, "applied", "Application submitted successfully")
    elif code == EXIT_CAPTCHA:
        return _result(False, code, "captcha", "CAPTCHA detected — manual intervention required")
    elif code == EXIT_LOGIN_REQUIRED:
        return _result(False, code, "login_required", "LinkedIn session expired — please log in")
    elif code == EXIT_EXTERNAL_REDIRECT:
        return _result(False, code, "external", "Job redirects to external application portal")
    else:
        msg = raw[:200] if raw else "Unknown failure"
        return _result(False, code, "failed", msg)


def _result(success: bool, code: int, status: str, message: str) -> dict:
    return {
        "success":   success,
        "exit_code": code,
        "status":    status,
        "message":   message,
    }
