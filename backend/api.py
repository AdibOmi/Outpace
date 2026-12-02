"""REST API for campaigns, accounts, messages, jobs and prospecting.
Every route here requires a signed-in session (see auth.py)."""
import csv
import io
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

import agent
import inbox
import jobs
import legacy_import
import llm
import prospecting
from auth import require_auth
from db import get_db, iso, utcnow
from models import Account, Activity, Campaign, Message, Meta

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ACTIVITY_LIMIT = 300
CADENCE_STATES = {"active", "replied", "won", "lost"}
RATINGS = {agent.RATING_APPROVED, agent.RATING_REVISION, agent.RATING_REJECT}
ACCOUNT_FIELDS = ("company", "contact", "title", "email", "industry", "notes")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _campaign(db: Session, campaign_id: str) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(404, "Campaign not found")
    return campaign


def _account(db: Session, account_id: str) -> Account:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "Account not found")
    return account


def _next_campaign_number(db: Session) -> int:
    """Monotonic: numbers are never reused, even after deletes."""
    row = db.get(Meta, "campaign_counter")
    highest = db.scalar(select(func.max(Campaign.number))) or 0
    number = max(int(row.value) if row else 0, highest) + 1
    if row:
        row.value = str(number)
    else:
        db.add(Meta(key="campaign_counter", value=str(number)))
    return number


def campaign_detail(db: Session, campaign: Campaign) -> dict:
    messages = db.scalars(
        select(Message).where(Message.campaign_id == campaign.id).order_by(Message.sent_at, Message.step)
    ).all()
    activity = db.scalars(
        select(Activity)
        .where(Activity.campaign_id == campaign.id)
        .order_by(Activity.id.desc())
        .limit(ACTIVITY_LIMIT)
    ).all()
    return {
        **campaign.summary(),
        "config": campaign.config or {},
        "cadenceSteps": campaign.cadence_steps,
        "job": campaign.job(),
        "accounts": [a.to_dict() for a in campaign.accounts],
        "messages": [m.to_dict() for m in messages],
        "activity": [a.to_dict() for a in reversed(activity)],
        "serverTime": iso(utcnow()),
    }


def clean_account(raw: dict) -> dict | None:
    """Normalises one incoming account. None if it lacks a company or a valid email."""
    values = {f: str(raw.get(f) or "").strip() for f in ACCOUNT_FIELDS}
    if not values["company"] or not EMAIL_RE.match(values["email"]):
        return None
    return values


def add_accounts(db: Session, campaign: Campaign, rows: list[dict], source: str) -> dict:
    existing = {a.email.strip().lower() for a in campaign.accounts}
    position = max((a.position for a in campaign.accounts), default=-1) + 1
    added = skipped = invalid = 0
    for raw in rows:
        values = clean_account(raw)
        if not values:
            invalid += 1
            continue
        key = values["email"].lower()
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        campaign.accounts.append(Account(**values, source=source, position=position))
        position += 1
        added += 1
    campaign.updated_at = utcnow()
    return {"added": added, "duplicates": skipped, "invalid": invalid}


HEADER_ALIASES = {
    "company": ("company", "company name", "account", "organization", "organisation"),
    "contact": ("contact", "contact name", "name", "full name", "person"),
    "title": ("title", "job title", "role", "position"),
    "email": ("email", "email address", "e-mail", "work email"),
    "industry": ("industry", "sector", "vertical"),
    "notes": ("notes", "note", "context", "comments"),
}


def parse_csv(text: str) -> list[dict]:
    """Reads a CSV with a header row. Columns are matched by header name when
    recognisable, otherwise by position: Company, Contact, Title, Email, Industry, Notes."""
    rows = [r for r in csv.reader(io.StringIO(text.strip())) if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        return []
    header = [h.strip().lower() for h in rows[0]]
    mapping = {}
    for field, aliases in HEADER_ALIASES.items():
        for i, h in enumerate(header):
            if h in aliases:
                mapping[field] = i
                break
    if "company" not in mapping or "email" not in mapping:
        mapping = {f: i for i, f in enumerate(ACCOUNT_FIELDS)}
    return [
        {field: (row[i].strip() if i < len(row) else "") for field, i in mapping.items()}
        for row in rows[1:]
    ]


# ── Campaigns ────────────────────────────────────────────────────────────────

class CampaignCreate(BaseModel):
    name: str | None = None
    config: dict | None = None


class CampaignPatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    config: dict | None = None


@router.get("/campaigns")
def list_campaigns(db: Session = Depends(get_db)):
    campaigns = db.scalars(select(Campaign).order_by(Campaign.number)).all()
    return [c.summary() for c in campaigns]


@router.post("/campaigns")
def create_campaign(body: CampaignCreate, db: Session = Depends(get_db)):
    number = _next_campaign_number(db)
    campaign = Campaign(
        number=number,
        name=(body.name or "").strip() or f"Campaign {number}",
        config=dict(body.config or {}),
    )
    db.add(campaign)
    db.commit()
    return campaign_detail(db, campaign)


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: str, db: Session = Depends(get_db)):
    return campaign_detail(db, _campaign(db, campaign_id))


@router.patch("/campaigns/{campaign_id}")
def patch_campaign(campaign_id: str, body: CampaignPatch, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    if body.name is not None and body.name.strip():
        campaign.name = body.name.strip()
    if body.config is not None:
        campaign.config = dict(body.config)
        # Keep scheduled follow-ups consistent with an edited cadence.
        steps = campaign.cadence_steps
        for a in campaign.accounts:
            if a.cadence_state == "active" and a.cadence_step >= len(steps):
                a.cadence_state, a.next_follow_up_at = "completed", None
    campaign.updated_at = utcnow()
    db.commit()
    return {"ok": True, "updatedAt": iso(campaign.updated_at), "cadenceSteps": campaign.cadence_steps}


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    if campaign.job_state != "idle":
        raise HTTPException(409, "Stop the running job before deleting this campaign")
    db.execute(delete(Message).where(Message.campaign_id == campaign_id))
    db.execute(delete(Activity).where(Activity.campaign_id == campaign_id))
    db.delete(campaign)
    db.commit()
    return {"ok": True}


# ── Accounts ─────────────────────────────────────────────────────────────────

class AccountsIn(BaseModel):
    accounts: list[dict]
    source: str = "manual"


class CsvIn(BaseModel):
    csv: str = Field(max_length=5_000_000)


class AccountPatch(BaseModel):
    cadenceState: str | None = None
    company: str | None = None
    contact: str | None = None
    title: str | None = None
    email: str | None = None
    industry: str | None = None
    notes: str | None = None


@router.post("/campaigns/{campaign_id}/accounts")
def post_accounts(campaign_id: str, body: AccountsIn, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    source = body.source if body.source in ("manual", "csv", "prospecting") else "manual"
    result = add_accounts(db, campaign, body.accounts, source)
    db.commit()
    return result


@router.post("/campaigns/{campaign_id}/accounts/import-csv")
def import_csv(campaign_id: str, body: CsvIn, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    rows = parse_csv(body.csv)
    if not rows:
        raise HTTPException(400, "No rows found — include a header row and at least one account")
    result = add_accounts(db, campaign, rows, "csv")
    db.commit()
    return result


@router.delete("/campaigns/{campaign_id}/accounts")
def clear_accounts(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    if campaign.job_state != "idle":
        raise HTTPException(409, "Stop the running job first")
    db.execute(delete(Message).where(Message.campaign_id == campaign_id))
    for account in list(campaign.accounts):
        db.delete(account)
    db.commit()
    return {"ok": True}


@router.delete("/accounts/{account_id}")
def delete_account(account_id: str, db: Session = Depends(get_db)):
    account = _account(db, account_id)
    if account.status in jobs.IN_FLIGHT:
        raise HTTPException(409, "This account is being processed right now")
    db.delete(account)
    db.commit()
    return {"ok": True}


@router.patch("/accounts/{account_id}")
def patch_account(account_id: str, body: AccountPatch, db: Session = Depends(get_db)):
    account = _account(db, account_id)
    steps = account.campaign.cadence_steps

    for field in ACCOUNT_FIELDS:
        value = getattr(body, field)
        if value is None:
            continue
        value = value.strip()
        if field == "email" and not EMAIL_RE.match(value):
            raise HTTPException(400, "Invalid email address")
        if field == "company" and not value:
            raise HTTPException(400, "Company is required")
        setattr(account, field, value)

    if body.cadenceState is not None:
        state = body.cadenceState
        if state not in CADENCE_STATES:
            raise HTTPException(400, f"cadenceState must be one of {sorted(CADENCE_STATES)}")
        if account.status != "sent":
            raise HTTPException(400, "Only sent accounts have a cadence")
        if state == "active":
            has_steps_left = account.cadence_step < len(steps)
            account.cadence_state = "active" if has_steps_left else "completed"
            account.next_follow_up_at = (
                jobs.next_follow_up_at(utcnow(), account.cadence_step, steps) if has_steps_left else None
            )
        else:
            account.cadence_state = state
            account.next_follow_up_at = None
            if state == "replied" and not account.replied_at:
                account.replied_at = utcnow()
    db.commit()
    return account.to_dict()


# ── Jobs ─────────────────────────────────────────────────────────────────────

def _start(campaign_id: str, kind: str, db: Session, account_ids=None):
    _campaign(db, campaign_id)
    try:
        jobs.start_job(campaign_id, kind, account_ids)
    except jobs.JobBusy as e:
        raise HTTPException(409, str(e)) from e
    db.expire_all()
    return campaign_detail(db, _campaign(db, campaign_id))


@router.post("/campaigns/{campaign_id}/run")
def run_campaign(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    if not any(a.status == "pending" for a in campaign.accounts):
        raise HTTPException(400, "No pending accounts to process")
    return _start(campaign_id, "run", db)


@router.post("/campaigns/{campaign_id}/stop")
def stop_job(campaign_id: str, db: Session = Depends(get_db)):
    _campaign(db, campaign_id)
    jobs.request_stop(campaign_id)
    return {"ok": True}


@router.post("/campaigns/{campaign_id}/retry-failed")
def retry_failed(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    if campaign.job_state != "idle":
        raise HTTPException(409, "Wait for the current job to finish")
    count = 0
    for account in campaign.accounts:
        if account.status in ("error", *jobs.IN_FLIGHT):
            account.status, account.error_message = "pending", None
            count += 1
    db.commit()
    return {"requeued": count}


@router.post("/campaigns/{campaign_id}/followups/run")
def run_followups(campaign_id: str, db: Session = Depends(get_db)):
    return _start(campaign_id, "followups", db)


@router.post("/accounts/{account_id}/follow-up")
def follow_up_now(account_id: str, db: Session = Depends(get_db)):
    """Send one account's next follow-up now (runs as a one-account job)."""
    account = _account(db, account_id)
    if account.cadence_state != "active":
        raise HTTPException(400, "This account's cadence is not active")
    return _start(account.campaign_id, "followups", db, account_ids=[account_id])


class SimulateIn(BaseModel):
    days: int = Field(ge=1, le=365)


@router.post("/campaigns/{campaign_id}/simulate-days")
def simulate_days(campaign_id: str, body: SimulateIn, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    # Random replies only make sense when nothing real was sent.
    simulate_replies = (campaign.config or {}).get("deliveryMode", "simulate") == "simulate"
    replied = jobs.simulate_days(campaign_id, body.days, simulate_replies)
    return {"replied": replied}


# ── Feedback ─────────────────────────────────────────────────────────────────

class MessagePatch(BaseModel):
    rating: str | None = None
    notes: str | None = Field(default=None, max_length=5000)


@router.patch("/messages/{message_id}")
def patch_message(message_id: str, body: MessagePatch, db: Session = Depends(get_db)):
    message = db.get(Message, message_id)
    if not message:
        raise HTTPException(404, "Message not found")
    fields = body.model_fields_set
    if "rating" in fields:
        if body.rating is not None and body.rating not in RATINGS:
            raise HTTPException(400, "Unknown rating")
        message.rating = body.rating
    if "notes" in fields:
        message.notes = body.notes
    db.commit()
    return message.to_dict()


# ── Prospecting (Phase 3) ────────────────────────────────────────────────────

class ProspectIn(BaseModel):
    count: int = Field(default=5, ge=1, le=prospecting.MAX_PROSPECTS)
    criteria: str = Field(default="", max_length=2000)


@router.post("/campaigns/{campaign_id}/prospects")
def find_prospects(campaign_id: str, body: ProspectIn, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    config = dict(campaign.config or {})
    if not (config.get("icp") or "").strip():
        raise HTTPException(400, "Fill in your ideal customer profile in Playbook setup first")
    exclude = [a.company for a in campaign.accounts]
    db.close()  # don't hold a connection during the slow AI call
    try:
        prospects, note = prospecting.find_prospects(config, body.count, body.criteria, exclude)
    except llm.LLMError as e:
        raise HTTPException(e.status if 400 <= e.status < 600 else 502, e.detail) from e
    return {"prospects": prospects, "note": note}


# ── Export ───────────────────────────────────────────────────────────────────

@router.get("/campaigns/{campaign_id}/export.csv")
def export_csv(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _campaign(db, campaign_id)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["Company", "Contact", "Title", "Email", "Industry", "Status", "Cadence state", "Touches sent",
         "Last touch", "Next follow-up", "Replied at", "Initial subject", "Angle", "Rating", "Notes"]
    )
    for a in campaign.accounts:
        initial = next((m for m in a.messages if m.step == 0), None)
        last = a.messages[-1] if a.messages else None
        writer.writerow(
            [a.company, a.contact, a.title, a.email, a.industry, a.status, a.cadence_state or "",
             len(a.messages), iso(last.sent_at) if last else "", iso(a.next_follow_up_at) or "",
             iso(a.replied_at) or "", initial.subject if initial else "", (a.research or {}).get("angle", ""),
             initial.rating if initial else "", initial.notes if initial else ""]
        )
    filename = re.sub(r"[^A-Za-z0-9_-]+", "-", campaign.name).strip("-") or "campaign"
    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}-{datetime.now():%Y%m%d}.csv"'},
    )


# ── Inbox, import, reset ─────────────────────────────────────────────────────

@router.post("/inbox/check")
def check_inbox_now():
    return inbox.check_inbox()


class LegacyIn(BaseModel):
    campaigns: list[dict] = []


@router.post("/import-local")
def import_local(body: LegacyIn, db: Session = Depends(get_db)):
    """One-time import of campaigns saved in the browser by the old frontend."""
    imported = legacy_import.import_campaigns(db, body.campaigns, _next_campaign_number)
    db.commit()
    return {"imported": imported}


@router.delete("/data")
def reset_all(db: Session = Depends(get_db)):
    if db.scalar(select(func.count()).select_from(Campaign).where(Campaign.job_state != "idle")):
        raise HTTPException(409, "Stop running jobs first")
    for model in (Message, Activity, Account, Campaign, Meta):
        db.execute(delete(model))
    db.commit()
    return {"ok": True}
