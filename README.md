# 🤖 Autonomous Job Application System

> Built for **Atin Sharma** — Full-Stack Product Engineer | AI Systems | 2026

Finds relevant engineering jobs daily, scores them against your profile, tailors your resume, and auto-applies — pausing only when human intervention is needed.

---

## ⚡ Quick Start

```bash
# 1. Clone into place (already done)
cd /Users/atinsharma/job_search_vault_antigravity

# 2. Install dependencies
pip install -r requirements.txt
playwright install chromium

# 3. Configure environment
cp .env.example .env
# Edit .env — add GROQ_API_KEY if you have one (optional but recommended)

# 4. Safe first run — discover jobs, no applications
python app/main.py --scout --dry-run

# 5. Review results in dashboard
python app/main.py --dashboard
# Open http://localhost:8080

# 6. Start the full agent (approval mode = asks before applying)
python app/main.py
```

---

## 🎛️ CLI Reference

| Command | What it does |
|---|---|
| `python app/main.py` | Start scheduler + dashboard (daemon mode) |
| `python app/main.py --scout` | Discover + score jobs once, then exit |
| `python app/main.py --apply` | Apply to queued jobs once, then exit |
| `python app/main.py --retry` | Retry blocked/failed jobs once, then exit |
| `python app/main.py --full` | Scout + apply immediately, then exit |
| `python app/main.py --dashboard` | Dashboard only (no scheduler) |
| `python app/main.py --dry-run` | Any mode — no real submissions |
| `python app/main.py --scout --dry-run` | Safest: discover only, no browser interaction |

---

## 🔧 Pipeline Modes (`PIPELINE_MODE` in `.env`)

| Mode | Behaviour |
|---|---|
| `scout_only` | Discover + score only. Never applies. |
| `approval` | *(Default)* Queues jobs ≥ 72%. You approve each via dashboard. |
| `auto` | Fully autonomous — applies to all ≥ 72% scored jobs. |
| `conservative` | Auto but Tier 1 roles only (AI/Backend/Founding Engineer). |

---

## 📊 Scoring Engine (100 pts)

| Dimension | Max pts | What it checks |
|---|---|---|
| Title Match | 25 | Tier 1/2/3 role keywords |
| Skills Overlap | 30 | Your stack vs JD keywords |
| AI/Product Fit | 15 | LLM/RAG/founding signals |
| Location Fit | 15 | Remote > Bangalore > others |
| Seniority Guard | 15 | Penalises 5yr+ / senior-only |

**≥ 72% → queued for apply | 50–71% → shortlisted | < 50% → skipped**

---

## 📡 Job Sources

| Source | Method | Login needed |
|---|---|---|
| **RemoteOK** | JSON API | ❌ No |
| **YC Work at a Startup** | HTTP scrape | ❌ No |
| **LinkedIn** | Playwright | ✅ One-time manual login |
| **Wellfound** | Playwright | ✅ One-time manual login |

---

## 🔐 First Login (One Time)

LinkedIn and Wellfound use a **persistent browser profile** so you only log in once:

```bash
# This opens a visible Chromium window — log in manually, then Ctrl+C
LINKEDIN_PLAYWRIGHT_HEADLESS=0 python app/main.py --scout
```

After logging in, the session is saved to `active_application_context/playwright/`.

---

## 🔔 Notifications

**macOS Desktop** — works out of the box (via `osascript`).

**Telegram** — optional:
1. Message `@BotFather` on Telegram → create a bot → get token
2. Message `@userinfobot` → get your chat ID
3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`

Alerts fire for: CAPTCHA detected, 90%+ match found, every 10 applications, login required.

---

## 📂 Architecture

```
job_search_vault_antigravity/
├── app/
│   ├── main.py          ← entry point
│   ├── config.py        ← all env vars + paths
│   ├── pipeline.py      ← scout + apply orchestration
│   └── scheduler.py     ← APScheduler (8AM/1PM/8PM IST)
├── connectors/          ← job discovery (RemoteOK, YC, LinkedIn, Wellfound)
├── intelligence/        ← match scoring + resume tailoring + LLM client
├── automation/          ← Playwright apply wrappers
├── dashboard/           ← FastAPI web UI (localhost:8080)
├── data/                ← SQLite database
├── notifications/       ← Desktop + Telegram alerts
├── scripts/             ← Existing Playwright scripts (untouched)
├── core_vault/          ← Atin's profile JSON (source of truth)
└── resumes_and_docs/    ← Resume templates + LatestResume.pdf
```

---

## 📅 Scheduler (Daemon Mode)

| Time (IST) | Job |
|---|---|
| 8:00 AM | Scout — discover + score all portals |
| 1:00 PM | Apply — submit queued applications |
| 8:00 PM | Retry — re-try CAPTCHA/blocked jobs |

---

## 🗃️ Database

SQLite at `data/jobs.db`. Statuses:

| Status | Meaning |
|---|---|
| `discovered` | Found, not yet scored |
| `shortlisted` | Score 50–71%, needs review |
| `queued` | Score ≥ 72%, ready to apply |
| `applying` | Currently being processed |
| `applied` | Successfully submitted |
| `blocked` | CAPTCHA or login wall |
| `manual_required` | External ATS (Greenhouse/Lever) |
| `failed` | Application failed |
| `interview` | Interview detected (set manually) |

---

## 📝 Existing Files (Preserved)

All files in `scripts/`, `core_vault/`, `resumes_and_docs/`, `active_application_context/` are **untouched**. The new Python system calls the existing scripts as subprocesses.

---

*Developed by Antigravity Agent for Atin Sharma — April 2026*
