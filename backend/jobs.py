"""Background jobs: running a campaign and sending follow-ups.

Jobs run in worker threads so a campaign keeps going after the browser tab
closes. A campaign has at most one job at a time (its job_* columns). The
loop checks `job_state == "stopping"` between accounts so Stop takes effect
once the current account finishes.

DB sessions are kept short: slow LLM and SMTP calls happen outside them.
"""
import logging
import random
import smtplib
import threading
from datetime import datetime, timedelta

from sqlalchemy import select, update

import agent
import llm
from db import session_scope, utcnow
from email_sender import EmailNotConfigured, send_email
from models import Account, Activity, Campaign, Message

log = logging.getLogger("outpace.jobs")

SIMULATED_REPLY_CHANCE_PER_DAY = 0.12
IN_FLIGHT = ("researching", "drafting")


class JobBusy(Exception):
    pass


# ── Small helpers ────────────────────────────────────────────────────────────

def add_activity(campaign_id: str, message: str, level: str = "", kind: str = "run") -> None:
    with session_scope() as db:
        db.add(Activity(campaign_id=campaign_id, kind=kind, level=level, message=message))


def next_follow_up_at(from_dt: datetime, step_index: int, steps: list[int]) -> datetime | None:
    """When follow-up #step_index+1 is due, counting from `from_dt`. None if the cadence is done."""
    if step_index >= len(steps):
        return None
    return from_dt + timedelta(days=steps[step_index])


def is_due(account: Account, steps: list[int], now: datetime | None = None) -> bool:
    now = now or utcnow()
    return (
        account.status == "sent"
        and account.cadence_state == "active"
        and account.next_follow_up_at is not None
        and account.cadence_step < len(steps)
        and account.next_follow_up_at <= now
    )


def _account_dict(account: Account) -> dict:
    return account.to_dict()


def _memory(db, campaign_id: str) -> str:
    rows = db.execute(
        select(Message, Account)
        .join(Account, Account.id == Message.account_id)
        .where(Message.campaign_id == campaign_id, Message.rating.is_not(None))
        .order_by(Message.sent_at)
    ).all()
    return agent.feedback_memory(
        [
            {
                "company": a.company,
                "rating": m.rating,
                "notes": m.notes,
                "angle": (a.research or {}).get("angle"),
                "subject": m.subject,
                "body": m.body,
            }
            for m, a in rows
        ]
    )


def deliver(config: dict, to: str, subject: str, body: str, in_reply_to=None, references=None) -> dict:
    """Sends per the campaign's delivery mode. Returns {delivery, deliveredTo, messageId}.
    Raises RuntimeError with a readable message on failure."""
    mode = config.get("deliveryMode") or "simulate"
    if mode == "simulate":
        return {"delivery": "simulated", "deliveredTo": to, "messageId": None}

    recipient = (config.get("testRecipient") or "").strip() if mode == "test" else (to or "").strip()
    if not recipient:
        raise RuntimeError(
            "Test mode is on but no test inbox is set in Playbook setup"
            if mode == "test"
            else "Account has no email address"
        )
    if mode == "test":
        subject = f"[TEST → {to or 'no address'}] {subject}"

    sender_name = (config.get("senderName") or "").split(",")[0].strip() or None
    try:
        message_id = send_email(recipient, subject, body, sender_name, in_reply_to, references)
    except EmailNotConfigured as e:
        raise RuntimeError(f"Email sending is not set up: {e}") from e
    except (smtplib.SMTPException, OSError) as e:
        raise RuntimeError(f"SMTP error: {e}") from e
    return {"delivery": mode, "deliveredTo": recipient, "messageId": message_id}


# ── Job lifecycle ────────────────────────────────────────────────────────────

def start_job(campaign_id: str, kind: str, account_ids: list[str] | None = None, background: bool = True) -> None:
    """Claims the campaign's job slot and starts the job. Raises JobBusy."""
    with session_scope() as db:
        claimed = db.execute(
            update(Campaign)
            .where(Campaign.id == campaign_id, Campaign.job_state == "idle")
            .values(job_kind=kind, job_state="running", job_total=0, job_done=0, job_started_at=utcnow())
        ).rowcount
    if not claimed:
        raise JobBusy("Another job is already running for this campaign")

    target = {"run": _run_campaign, "followups": _run_followups}[kind]

    def runner():
        try:
            target(campaign_id, account_ids)
        except Exception as e:  # never leave a campaign stuck "running"
            log.exception("Job %s failed for campaign %s", kind, campaign_id)
            add_activity(campaign_id, f"Job failed: {e}", "err", kind)
        finally:
            with session_scope() as db:
                db.execute(
                    update(Campaign).where(Campaign.id == campaign_id).values(job_state="idle", job_kind=None)
                )

    if background:
        threading.Thread(target=runner, name=f"outpace-{kind}-{campaign_id[:8]}", daemon=True).start()
    else:
        runner()


def request_stop(campaign_id: str) -> None:
    with session_scope() as db:
        db.execute(
            update(Campaign)
            .where(Campaign.id == campaign_id, Campaign.job_state == "running")
            .values(job_state="stopping")
        )


def _should_stop(campaign_id: str) -> bool:
    with session_scope() as db:
        campaign = db.get(Campaign, campaign_id)
        return campaign is None or campaign.job_state == "stopping"


def _bump_progress(campaign_id: str) -> None:
    with session_scope() as db:
        db.execute(update(Campaign).where(Campaign.id == campaign_id).values(job_done=Campaign.job_done + 1))


def recover_after_restart() -> None:
    """On startup: no job survives a restart, and half-processed accounts go back to pending."""
    with session_scope() as db:
        db.execute(update(Campaign).where(Campaign.job_state != "idle").values(job_state="idle", job_kind=None))
        db.execute(update(Account).where(Account.status.in_(IN_FLIGHT)).values(status="pending"))


# ── Campaign run: research → draft → (polish) → send → schedule ─────────────

def _run_campaign(campaign_id: str, _account_ids=None) -> None:
    with session_scope() as db:
        campaign = db.get(Campaign, campaign_id)
        pending = [a.id for a in campaign.accounts if a.status == "pending"]
        campaign.job_total = len(pending)

    if not pending:
        add_activity(campaign_id, "No pending accounts to process.", "err")
        return

    add_activity(campaign_id, f"Starting campaign — {len(pending)} pending account{'s' if len(pending) != 1 else ''}", "info")
    if not llm.is_configured():
        add_activity(campaign_id, "No AI key configured — using demo research and emails.", "info")

    for account_id in pending:
        if _should_stop(campaign_id):
            add_activity(campaign_id, "Campaign stopped by user.", "err")
            return
        process_account(campaign_id, account_id)
        _bump_progress(campaign_id)

    add_activity(campaign_id, "Campaign complete.", "ok")


def _set_status(account_id: str, status: str) -> None:
    with session_scope() as db:
        db.execute(update(Account).where(Account.id == account_id).values(status=status))


def process_account(campaign_id: str, account_id: str) -> None:
    with session_scope() as db:
        campaign = db.get(Campaign, campaign_id)
        account = db.get(Account, account_id)
        if not account or account.status != "pending":
            return
        config = dict(campaign.config or {})
        steps = campaign.cadence_steps
        acc = _account_dict(account)
        memory = _memory(db, campaign_id)
    name = acc["company"]

    def note(lines):
        for line in lines:
            add_activity(campaign_id, f"[{name}] {line}", "info")

    brief = email = None
    try:
        _set_status(account_id, "researching")
        add_activity(campaign_id, f"[{name}] Researching account...")
        brief, notes = agent.research(config, acc)
        note(notes)
        angle = brief.get("angle") or "No angle returned"
        add_activity(campaign_id, f'[{name}] Research complete — angle: "{angle[:60]}{"..." if len(angle) > 60 else ""}"', "ok")

        _set_status(account_id, "drafting")
        add_activity(campaign_id, f"[{name}] Drafting personalised email...")
        email, notes = agent.draft_email(config, acc, brief, memory)
        note(notes)
        email, notes = agent.polish(config, email)
        note(notes)
        add_activity(campaign_id, f'[{name}] Email drafted — subject: "{email["subject"]}"', "ok")

        add_activity(campaign_id, f"[{name}] Sending to {acc['email']}...")
        delivery = deliver(config, acc["email"], email["subject"], email["body"])
        sent_at = utcnow()

        with session_scope() as db:
            account = db.get(Account, account_id)
            account.research = brief
            account.status = "sent"
            account.error_message = None
            account.cadence_step = 0
            account.cadence_state = "active"
            account.next_follow_up_at = next_follow_up_at(sent_at, 0, steps)
            # A retry replaces the earlier initial email rather than duplicating it.
            for old in [m for m in account.messages if m.step == 0]:
                db.delete(old)
            db.add(
                Message(
                    account_id=account_id,
                    campaign_id=campaign_id,
                    step=0,
                    subject=email["subject"],
                    body=email["body"],
                    sent_at=sent_at,
                    delivery=delivery["delivery"],
                    delivered_to=delivery["deliveredTo"],
                    message_id=delivery["messageId"],
                )
            )
        add_activity(
            campaign_id,
            f"[{name}] ✓ Sent (simulated — no email left the app)"
            if delivery["delivery"] == "simulated"
            else f"[{name}] ✓ Sent to {delivery['deliveredTo']}",
            "ok",
        )
    except (llm.LLMError, RuntimeError) as e:
        message = e.detail if isinstance(e, llm.LLMError) else str(e)
        with session_scope() as db:
            account = db.get(Account, account_id)
            account.status = "error"
            account.error_message = message
            if brief:
                account.research = brief
            # Keep the unsent draft visible so the rep can see what was written.
            if email:
                account.research = {**(account.research or {}), "unsent_draft": email}
        add_activity(campaign_id, f"[{name}] ✗ Error: {message}", "err")


# ── Follow-ups ───────────────────────────────────────────────────────────────

def _run_followups(campaign_id: str, account_ids: list[str] | None = None) -> None:
    with session_scope() as db:
        campaign = db.get(Campaign, campaign_id)
        steps = campaign.cadence_steps
        due = [
            a.id
            for a in campaign.accounts
            if (a.id in account_ids if account_ids else is_due(a, steps))
        ]
        campaign.job_total = len(due)

    if not due:
        add_activity(campaign_id, "No follow-ups due right now.", "info", "followups")
        return

    add_activity(campaign_id, f"Starting cadence run — {len(due)} follow-up{'s' if len(due) != 1 else ''} due", "info", "followups")
    for account_id in due:
        if _should_stop(campaign_id):
            add_activity(campaign_id, "Cadence run stopped by user.", "err", "followups")
            return
        send_followup(campaign_id, account_id)
        _bump_progress(campaign_id)
    add_activity(campaign_id, "Cadence run complete.", "ok", "followups")


def send_followup(campaign_id: str, account_id: str) -> bool:
    """Drafts and sends the next follow-up for one account. Returns True if sent."""
    with session_scope() as db:
        campaign = db.get(Campaign, campaign_id)
        account = db.get(Account, account_id)
        steps = campaign.cadence_steps
        if not account or account.status != "sent" or account.cadence_state != "active" or account.cadence_step >= len(steps):
            return False
        config = dict(campaign.config or {})
        acc = _account_dict(account)
        history = [{"step": m.step, "subject": m.subject, "body": m.body} for m in account.messages]
        thread_ids = [m.message_id for m in account.messages if m.message_id]
        brief = account.research or {}
        memory = _memory(db, campaign_id)
        step = account.cadence_step + 1

    name = acc["company"]
    add_activity(campaign_id, f"[{name}] Drafting follow-up {step}/{len(steps)}...", "", "followups")
    try:
        email, notes = agent.draft_followup(config, acc, brief, history, step, len(steps), memory)
        for line in notes:
            add_activity(campaign_id, f"[{name}] {line}", "info", "followups")
        email, _ = agent.polish(config, email)
        delivery = deliver(
            config,
            acc["email"],
            email["subject"],
            email["body"],
            # Thread under the initial email in the prospect's inbox.
            in_reply_to=thread_ids[0] if thread_ids else None,
            references=thread_ids or None,
        )
    except (llm.LLMError, RuntimeError) as e:
        message = e.detail if isinstance(e, llm.LLMError) else str(e)
        add_activity(campaign_id, f"[{name}] ✗ Follow-up failed: {message}", "err", "followups")
        return False

    sent_at = utcnow()
    with session_scope() as db:
        account = db.get(Account, account_id)
        db.add(
            Message(
                account_id=account_id,
                campaign_id=campaign_id,
                step=step,
                subject=email["subject"],
                body=email["body"],
                sent_at=sent_at,
                delivery=delivery["delivery"],
                delivered_to=delivery["deliveredTo"],
                message_id=delivery["messageId"],
            )
        )
        account.cadence_step = step
        # If a reply arrived while we were drafting, the email still went out
        # (recorded above), but the reply's stopped state wins.
        if account.cadence_state == "active":
            final = step >= len(steps)
            account.cadence_state = "completed" if final else "active"
            account.next_follow_up_at = None if final else next_follow_up_at(sent_at, step, steps)

    add_activity(
        campaign_id,
        f"[{name}] ✓ Follow-up {step} sent (simulated)"
        if delivery["delivery"] == "simulated"
        else f"[{name}] ✓ Follow-up {step} sent to {delivery['deliveredTo']}",
        "ok",
        "followups",
    )
    return True


def run_due_followups_everywhere() -> int:
    """Scheduler tick: start a follow-up job on every campaign with due accounts.
    Campaigns can opt out with config.autoFollowUps = false."""
    started = 0
    now = utcnow()
    with session_scope() as db:
        campaigns = db.scalars(select(Campaign).where(Campaign.job_state == "idle")).all()
        candidates = [
            c.id
            for c in campaigns
            if (c.config or {}).get("autoFollowUps", True) and any(is_due(a, c.cadence_steps, now) for a in c.accounts)
        ]
    for campaign_id in candidates:
        try:
            add_activity(campaign_id, "Scheduler: follow-ups are due — sending automatically.", "info", "followups")
            start_job(campaign_id, "followups", background=False)
            started += 1
        except JobBusy:
            pass
    return started


# ── Testing tool ─────────────────────────────────────────────────────────────

def simulate_days(campaign_id: str, days: int, simulate_replies: bool) -> int:
    """Moves every active account's next follow-up `days` earlier. In simulate
    delivery mode, also rolls random replies so the flow can be demoed."""
    reply_chance = 1 - (1 - SIMULATED_REPLY_CHANCE_PER_DAY) ** days
    replied = 0
    with session_scope() as db:
        campaign = db.get(Campaign, campaign_id)
        for account in campaign.accounts:
            if account.status != "sent" or account.cadence_state != "active":
                continue
            if simulate_replies and random.random() < reply_chance:
                account.cadence_state = "replied"
                account.replied_at = utcnow()
                account.reply_snippet = "(simulated reply)"
                account.next_follow_up_at = None
                replied += 1
            elif account.next_follow_up_at:
                account.next_follow_up_at -= timedelta(days=days)
        db.add(
            Activity(
                campaign_id=campaign_id,
                kind="followups",
                level="info",
                message=f"Simulated {days} day{'s' if days != 1 else ''} passing — "
                f"{replied} simulated repl{'y' if replied == 1 else 'ies'}.",
            )
        )
    return replied
