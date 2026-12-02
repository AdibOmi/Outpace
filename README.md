# Outpace — Agentic SDR

**An autonomous outbound sales team, built to run on any salesperson's own proven playbook.**

## Overview

Outpace is an agentic AI system that turns a solo salesperson's proven outbound methodology into a virtual SDR team. Account executives without a dedicated SDR team tend to hit the same ceiling: their research process, email template, and outreach cadence work — they just can't run that process for more hours than exist in a day.

Outpace closes that gap. A sales rep provides their existing playbook — a target account profile, a research guideline, an email template, and an outreach/cadence strategy — and Outpace's agents learn to execute that specific person's methodology autonomously, at a scale one person alone couldn't reach.

## Demo / Screenshots

**Setup**
![Setup](./screenshots/setup.png)
![Setup](./screenshots/Setup-2.png)

**Accounts**
![Accounts](./screenshots/Accounts.png)
![Accounts](./screenshots/Accounts-2.png)

**Run**
![Run](./screenshots/Run.png)
![Run](./screenshots/Run-2.png)
![Run](./screenshots/Run-3.png)

**Feedback**
![Feedback](./screenshots/Feedback.png)
![Feedback](./screenshots/Feedback-2.png)

## Roadmap: Three Development Phases

**Phase 1 — Guided Execution ✅ done**
Agents are given the rep's research guide and outreach guide. They research target accounts, connect each account's needs to what the rep is selling, draft outbound emails following the rep's tested template, and send them.

**Phase 2 — Feedback-Driven Iteration ✅ done**
Rep feedback (ratings + notes) shapes every new draft, new accounts added at any time are researched and contacted automatically, and outreach runs on a multi-touch follow-up cadence that a server-side scheduler sends on its own and stops as soon as a prospect replies.

**Phase 3 — Full Autonomous Campaign 🚧 started**
- ✅ **AI prospecting** — the agent searches the web for real companies that match the ICP (and a public contact where available), and the rep picks which to add.
- ✅ **Multi-model routing** — research, writing and an optional polishing pass can each use a different model (e.g. Claude for research, Gemini for polishing).
- ⏳ **Contact-data providers** — Apollo's people search requires a paid plan, so it's the next integration once paid keys are in place. LinkedIn Sales Navigator has no public API (partner program only), so it can't be integrated directly.

## Current Status

Phases 1 and 2 are complete and the app is deployable (Docker, Postgres, login). Everything runs on free tiers: Gemini's free API key for AI and web search, Gmail or SendGrid's free plan (100 emails/day) for sending.

## Key Features

- Research grounded in the rep's own research guide, using live web search
- Emails that follow the rep's template and voice, not a generic AI pitch
- A real feedback loop: the last 10 reviews feed every new draft
- Follow-up cadence (e.g. +3, +7, +14 days) sent automatically by the server, threaded under the first email
- **Reply and bounce detection**: the inbox is checked over IMAP, and a reply or bounce stops that prospect's follow-ups
- Campaigns keep running when the browser is closed: the pipeline is a background job on the server
- AI prospecting to find new accounts that match the ICP
- Three delivery modes: simulate, test inbox, and live
- CSV import/export, multiple campaigns, password login
- The playbook is configurable, so the same pipeline can run any rep's methodology

## Tech Stack

- **Backend:** Python 3.12+, FastAPI, SQLAlchemy
- **Database:** PostgreSQL in production; SQLite (zero setup) locally
- **Frontend:** React 19 (Vite), served by FastAPI in production
- **LLM providers:** Google Gemini (free tier) or Anthropic Claude, with per-role routing
- **Research and prospecting:** the provider's native web search (Gemini Google Search grounding / Claude web search tool)
- **Email sending:** Gmail SMTP, or SendGrid's SMTP relay (switch with `EMAIL_PROVIDER`)
- **Reply detection:** IMAP polling of the outreach inbox; SendGrid Event Webhook for bounces
- **Scheduling:** APScheduler, running in-process (follow-ups every 15 min, inbox every 10 min)
- **Auth:** single-user password with a signed, HTTP-only session cookie
- **Deployment:** one Docker image plus Postgres (docker-compose / Render blueprint)

## Architecture

```
  React dashboard ──REST (/api, session cookie)──▶ FastAPI
                                                     │
            ┌──────────────────────┬─────────────────┼──────────────────┐
            ▼                      ▼                 ▼                  ▼
   Campaign job (thread)   APScheduler        Prospecting         SendGrid webhook
   research → draft →      • due follow-ups   (AI web search)     (bounces)
   polish → send →         • inbox check (IMAP)
   schedule follow-up            │
            │                    ▼
            └────────▶ PostgreSQL: campaigns · accounts · messages (+ ratings) · activity
                             │
                             ▼
                 Gmail SMTP / SendGrid ──▶ prospect inbox ──reply──▶ IMAP ──▶ cadence stops
```

| Module (`backend/`) | Responsibility |
|---|---|
| `main.py` | App wiring, auth routes, status, SendGrid webhook, serves the built frontend |
| `api.py` | REST API for campaigns, accounts, messages, jobs, prospecting, export |
| `jobs.py` | Background campaign and follow-up jobs; delivery modes |
| `agent.py` | Prompts plus research, draft, follow-up and polish (with demo fallback) |
| `llm.py` | Gemini/Claude behind one interface, role routing, rate-limit retries |
| `scheduler.py` | APScheduler ticks |
| `inbox.py` | IMAP reply and bounce matching |
| `prospecting.py` | Phase 3 account discovery |
| `models.py`, `db.py`, `settings.py`, `auth.py` | Data, config, login |

## Run locally

```bash
git clone https://github.com/AdibOmi/Outpace.git
cd Outpace

# Backend
cd backend
python -m venv venv
source venv/bin/activate       # macOS/Linux
venv\Scripts\Activate.ps1      # Windows PowerShell
pip install -r requirements-dev.txt
cp .env.example .env           # every setting is documented in this file
uvicorn main:app --reload      # http://localhost:8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                    # http://localhost:5173 (proxies /api to :8000)
```

Locally no setup beyond that is required: data goes to `backend/outpace.db` (SQLite). With no AI key the agent uses demo output, and with delivery mode **Simulate** nothing is sent. On first launch, campaigns saved in the browser by older versions are imported automatically.

**Tests:** `cd backend && pytest` (the backend suite runs in demo mode with a throwaway DB) · `cd frontend && npm run lint && npm run build`

## Deployment

The whole app is one container: FastAPI serves the API and the built React app. **Run exactly one instance with one worker**, because the scheduler and background jobs live in that process. **Use an always-on plan**: a server that sleeps (free tiers on Render, etc.) can't send follow-ups on time.

**Required in production:** `APP_PASSWORD`, `SESSION_SECRET` (long random string) and `DATABASE_URL` (Postgres). Optional but recommended: `GEMINI_API_KEY`, the email settings, and IMAP for reply detection. See [backend/.env.example](backend/.env.example).

### Any server with Docker (VPS, home server, Railway, Fly…)

```bash
cp backend/.env.example backend/.env   # set APP_PASSWORD, SESSION_SECRET, keys
docker compose up -d --build           # app + Postgres → http://localhost:8000
```

Put it behind HTTPS (Caddy, nginx, or the platform's proxy) and set `COOKIE_SECURE=true`. On Railway or Fly, deploy the `Dockerfile`, attach a Postgres database, and set the same variables.

### Render

`render.yaml` is a Blueprint: **New → Blueprint →** choose the repo. It creates the web service (Docker, Starter plan) and a Postgres database, and generates `SESSION_SECRET`. Fill in `APP_PASSWORD`, `GEMINI_API_KEY` and the SMTP settings when prompted.

### Email setup

- **Gmail:** create an [App Password](https://myaccount.google.com/apppasswords) and set `SMTP_USER` / `SMTP_APP_PASSWORD`. Enable IMAP in Gmail settings for reply detection; the same credentials are reused. Gmail caps sending at roughly 500/day.
- **SendGrid (free, 100/day):** set `SENDGRID_API_KEY` and `EMAIL_FROM` (a verified sender). Replies go to `EMAIL_REPLY_TO`, which should be the IMAP inbox. For bounce tracking, add an Event Webhook pointing at `https://<host>/api/webhooks/sendgrid?token=<SENDGRID_WEBHOOK_TOKEN>`.

## Usage

1. **Brief the agent:** service, ICP, signature, research guide, outreach guide, optional templates, and the delivery mode (*Simulate*, *Test*: everything goes to your test inbox, or *Live*).
2. **Add accounts:** paste CSV, add manually, or **Find prospects with AI**.
3. **Run outreach:** the server researches, drafts and sends to every pending account. You can close the tab, and **Retry failed** requeues errors.
4. **Review drafts:** rate emails (first touches and follow-ups) and leave notes. The last 10 reviews shape future drafts.
5. **Follow-ups:** set the cadence (e.g. `3, 7, 14`). Due follow-ups are sent automatically (toggle per campaign), threaded under the first email, and stop when the prospect replies, bounces, or is marked replied/won/lost. **Simulate days passing** makes follow-ups due for testing.
