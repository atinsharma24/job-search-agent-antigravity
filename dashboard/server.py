"""
FastAPI dashboard server — local web UI for the job application system.
Runs on localhost:8080 by default.
"""

import json
import threading
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

import data.db as db
from app.config import DASHBOARD_HOST, DASHBOARD_PORT
from data.db import JobStatus, init_db

TEMPLATES_DIR = Path(__file__).parent / "templates"

app = FastAPI(title="Job Search Agent", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# ── Jinja2 helpers ────────────────────────────────────────────────────────────

def _score_display(score: float) -> str:
    pct = round((score or 0) * 100)
    cls = "score-high" if pct >= 72 else ("score-med" if pct >= 50 else "score-low")
    color = "#00d4aa" if pct >= 72 else ("#ffd700" if pct >= 50 else "#ff6b6b")
    return (
        f'<div class="score-wrap">'
        f'<div class="score-bar"><div class="score-fill {cls}" style="width:{pct}%"></div></div>'
        f'<span class="score-label" style="color:{color}">{pct}%</span>'
        f'</div>'
    )

def _status_badge(status: str) -> str:
    icons = {
        "applied": "✅", "queued": "⏳", "shortlisted": "📋",
        "blocked": "🔒", "manual_required": "📝", "failed": "❌",
        "discovered": "🔍", "interview": "🎉", "skipped": "⏭",
    }
    icon = icons.get(status or "", "•")
    return f'<span class="badge badge-{status or "discovered"}">{icon} {status or "unknown"}</span>'

templates.env.globals["score_display"] = _score_display
templates.env.globals["status_badge"]  = _status_badge


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    stats  = db.get_stats()
    recent = db.get_recent_jobs(limit=20)
    queue  = db.get_all_jobs_for_approval(limit=10)
    apps   = db.get_application_history(limit=10)
    return templates.TemplateResponse("index.html", {
        "request": request,
        "stats":   stats,
        "recent":  recent,
        "queue":   queue,
        "apps":    apps,
    })


# ── API ───────────────────────────────────────────────────────────────────────

@app.get("/api/stats")
async def api_stats():
    return JSONResponse(db.get_stats())


@app.get("/api/jobs")
async def api_jobs(limit: int = 50):
    return JSONResponse(db.get_recent_jobs(limit=limit))


@app.get("/api/applications")
async def api_applications(limit: int = 50):
    return JSONResponse(db.get_application_history(limit=limit))


@app.get("/api/queue")
async def api_queue():
    return JSONResponse(db.get_all_jobs_for_approval())


@app.post("/api/approve/{job_id}")
async def api_approve(job_id: str, background_tasks: BackgroundTasks):
    """Approve a queued job for immediate application."""
    def _apply_now(jid: str) -> None:
        import data.db as _db
        from automation.orchestrator import apply_to_job
        from intelligence.tailor import tailor_resume
        jobs = _db.get_recent_jobs(limit=500)
        job = next((j for j in jobs if j["id"] == jid), None)
        if job:
            tailor = tailor_resume(job)
            job["resume_category"] = tailor["resume_category"]
            apply_to_job(job, tailor["resume_pdf_path"])

    background_tasks.add_task(_apply_now, job_id)
    return JSONResponse({"ok": True, "message": f"Applying to job {job_id} in background"})


@app.post("/api/skip/{job_id}")
async def api_skip(job_id: str):
    """Skip a queued job."""
    db.update_job_status(job_id, JobStatus.SKIPPED)
    return JSONResponse({"ok": True})


@app.post("/api/scout")
async def api_scout(background_tasks: BackgroundTasks):
    """Trigger a manual scout run."""
    def _run():
        from app.pipeline import run_scout
        run_scout()
    background_tasks.add_task(_run)
    return JSONResponse({"ok": True, "message": "Scout run started in background"})


@app.post("/api/apply")
async def api_apply(background_tasks: BackgroundTasks):
    """Trigger a manual apply run."""
    def _run():
        from app.pipeline import run_apply
        run_apply()
    background_tasks.add_task(_run)
    return JSONResponse({"ok": True, "message": "Apply run started in background"})


# ── Runner ────────────────────────────────────────────────────────────────────

def start_dashboard(host: str = DASHBOARD_HOST, port: int = DASHBOARD_PORT) -> None:
    """Start the dashboard in a daemon thread."""
    import uvicorn

    init_db()

    def _run():
        uvicorn.run(app, host=host, port=port, log_level="warning")

    thread = threading.Thread(target=_run, daemon=True, name="dashboard")
    thread.start()
    print(f"[dashboard] 🌐 Running at http://{host}:{port}")
