"""
Notification system — desktop (macOS) + Telegram.

Usage:
    notify("captcha", title="Software Engineer", company="Acme", url="...")
    notify("applied", title="SWE", company="Acme")
    notify("match", title="AI Engineer", company="Groq", score=0.94, url="...")
    notify("batch", count=10)
    notify("manual", title="SWE", company="Acme", url="...")
    notify("login", title="SWE", company="LinkedIn")
"""

import logging
import os
import subprocess
from typing import Optional

logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID", "")


# ── macOS desktop notification ────────────────────────────────────────────────

def _desktop_notify(title: str, body: str, subtitle: str = "Job Agent") -> None:
    """Fire a macOS notification via osascript. Silent if unavailable."""
    try:
        script = (
            f'display notification "{body}" '
            f'with title "{title}" '
            f'subtitle "{subtitle}"'
        )
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            timeout=5,
        )
    except Exception:
        pass  # Non-macOS or osascript unavailable — silently skip


# ── Telegram ──────────────────────────────────────────────────────────────────

def _telegram_send(message: str) -> None:
    """Send a Telegram message via Bot API. Silent if not configured."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        import requests
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id":    TELEGRAM_CHAT_ID,
            "text":       message,
            "parse_mode": "Markdown",
        }
        requests.post(url, json=payload, timeout=10)
    except Exception as exc:
        logger.debug("[notify/telegram] send failed: %s", exc)


# ── Public API ────────────────────────────────────────────────────────────────

def notify(
    event: str,
    title: str = "",
    company: str = "",
    url: str = "",
    score: Optional[float] = None,
    count: Optional[int] = None,
) -> None:
    """
    Fire notification for a given event type.

    Events:
        applied       — application submitted
        captcha       — CAPTCHA wall hit
        login         — session expired / login required
        manual        — external portal, apply manually
        match         — high-score (≥90%) job discovered
        batch         — every 10 applications completed
        scout_done    — scout run finished
        apply_done    — apply run finished
    """
    if event == "applied":
        desk_title = "✅ Applied!"
        desk_body  = f"{title} at {company}"
        tg_msg     = f"✅ *Applied:* {title} @ {company}\n[View]({url})"

    elif event == "captcha":
        desk_title = "🔒 CAPTCHA — Action Required"
        desk_body  = f"{title} at {company}"
        tg_msg     = (
            f"🔒 *CAPTCHA detected!*\n"
            f"Role: {title} @ {company}\n"
            f"[Open job]({url})\n"
            f"Solve manually then re-queue."
        )

    elif event == "login":
        desk_title = "🔑 Login Required"
        desk_body  = f"Session expired for {company}"
        tg_msg     = (
            f"🔑 *Login required:* {company} portal session expired.\n"
            f"Please log in to the portal."
        )

    elif event == "manual":
        desk_title = "📋 Manual Apply Needed"
        desk_body  = f"{title} at {company}"
        tg_msg     = (
            f"📋 *Manual apply required:*\n"
            f"{title} @ {company}\n"
            f"[Apply here]({url})"
        )

    elif event == "match":
        pct = f"{score*100:.0f}%" if score else "90%+"
        desk_title = f"🎯 {pct} Match Found!"
        desk_body  = f"{title} at {company}"
        tg_msg     = (
            f"🎯 *High match role found: {pct}*\n"
            f"{title} @ {company}\n"
            f"[View job]({url})"
        )

    elif event == "batch":
        desk_title = "🚀 Milestone"
        desk_body  = f"{count} applications submitted!"
        tg_msg     = f"🚀 *{count} applications submitted!* Keep going."

    elif event == "scout_done":
        desk_title = "🔍 Scout Run Complete"
        desk_body  = f"Jobs discovered and scored. Check dashboard."
        tg_msg     = "🔍 *Scout run complete.* Open dashboard to review."

    elif event == "apply_done":
        desk_title = "🏁 Apply Run Complete"
        desk_body  = f"{count or 0} applications this run."
        tg_msg     = f"🏁 *Apply run complete.* {count or 0} submitted this session."

    else:
        desk_title = "Job Agent"
        desk_body  = event
        tg_msg     = f"[job-agent] {event}"

    _desktop_notify(desk_title, desk_body)
    _telegram_send(tg_msg)
    logger.info("[notify] %s — %s", event, desk_body)
