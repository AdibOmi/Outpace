"""Outpace API entry point: `uvicorn main:app`.

In production the same process also serves the built React app
(frontend/dist), so one container is the whole application.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import auth
import email_sender
import inbox
import jobs
import llm
import scheduler
import settings
from api import router as api_router
from db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("outpace")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    jobs.recover_after_restart()
    scheduler.start()
    if not auth.enabled():
        log.warning("APP_PASSWORD is not set — the app is open to anyone who can reach it.")
    yield
    scheduler.shutdown()


app = FastAPI(title="Outpace", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Public routes ────────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/auth/session")
def session(request: Request):
    return {"authenticated": auth.is_authenticated(request), "authRequired": auth.enabled()}


class LoginIn(BaseModel):
    password: str


@app.post("/api/auth/login")
async def login(body: LoginIn, request: Request, response: Response):
    if not auth.check_password(body.password):
        await asyncio.sleep(1)  # slows down password guessing
        raise HTTPException(status_code=401, detail="Wrong password")
    auth.set_cookie(response, request)
    return {"authenticated": True}


@app.post("/api/auth/logout")
def logout(response: Response):
    auth.clear_cookie(response)
    return {"authenticated": False}


@app.post("/api/webhooks/sendgrid")
async def sendgrid_webhook(request: Request, token: str = ""):
    """SendGrid Event Webhook: stops the cadence for bounced or dropped emails.
    Configure the URL as https://<host>/api/webhooks/sendgrid?token=<SENDGRID_WEBHOOK_TOKEN>."""
    if not settings.SENDGRID_WEBHOOK_TOKEN or token != settings.SENDGRID_WEBHOOK_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid webhook token")
    events = await request.json()
    stopped = 0
    for event in events if isinstance(events, list) else []:
        if event.get("event") in ("bounce", "dropped") and event.get("outpace_message_id"):
            if inbox.mark_bounced_by_message_id(event["outpace_message_id"], event.get("reason", "")[:120]):
                stopped += 1
    return {"stopped": stopped}


# ── Protected routes ─────────────────────────────────────────────────────────

@app.get("/api/status", dependencies=[Depends(auth.require_auth)])
def status():
    email = email_sender.status()
    return {
        "ai": llm.status(),
        "email": email["configured"],  # kept for older clients
        "emailFrom": email["from"],
        "emailProvider": email["provider"],
        "inbox": inbox.status(),
        "scheduler": scheduler.status(),
        "authRequired": auth.enabled(),
    }


app.include_router(api_router)


# ── Frontend (production build) ──────────────────────────────────────────────

if settings.FRONTEND_DIST.is_dir():
    index_html = settings.FRONTEND_DIST / "index.html"
    if (settings.FRONTEND_DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=settings.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (settings.FRONTEND_DIST / path).resolve()
        if path and candidate.is_file() and settings.FRONTEND_DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index_html)
else:
    @app.get("/", include_in_schema=False)
    def home():
        return {"status": "Outpace backend running (frontend not built — use `npm run dev` in frontend/)"}
