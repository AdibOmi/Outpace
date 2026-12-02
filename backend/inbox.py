"""Reply and bounce detection by reading the outreach inbox over IMAP.

A reply is matched to the account whose sent Message-ID appears in the
incoming mail's In-Reply-To / References headers, or, failing that, whose
address the mail is from. A bounce is a mailer-daemon message whose body
quotes one of our Message-IDs. Either one stops that account's cadence.
"""
import email
import imaplib
import logging
import re
from datetime import timedelta, timezone
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from sqlalchemy import select

import settings
from db import session_scope, utcnow
from models import Account, Activity, Message

log = logging.getLogger("outpace.inbox")

MSGID_RE = re.compile(r"<[^<>\s]+@[^<>\s]+>")
BOUNCE_SENDERS = ("mailer-daemon", "postmaster")
STOPPABLE_STATES = ("active", "completed")

_last_check: dict = {"at": None, "error": None, "replies": 0, "bounces": 0}


def is_configured() -> bool:
    return bool(settings.IMAP_USER and settings.IMAP_PASSWORD)


def status() -> dict:
    return {
        "configured": is_configured(),
        "user": settings.IMAP_USER,
        "lastCheck": _last_check["at"],
        "lastError": _last_check["error"],
    }


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def message_ids_in(text: str | None) -> list[str]:
    return MSGID_RE.findall(text or "")


def _plain_text(msg: email.message.Message) -> str:
    parts = msg.walk() if msg.is_multipart() else [msg]
    chunks = []
    for part in parts:
        ctype = part.get_content_type()
        if ctype in ("text/plain", "message/delivery-status", "text/rfc822-headers") or ctype == "message/rfc822":
            payload = part.get_payload(decode=True)
            if payload:
                chunks.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
            elif ctype == "message/rfc822" and isinstance(part.get_payload(), list):
                for inner in part.get_payload():
                    chunks.append(str(inner))
    return "\n".join(chunks)


def reply_snippet(msg: email.message.Message, limit: int = 280) -> str:
    """The first lines of the reply, without the quoted original."""
    text = _plain_text(msg)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(">") or re.match(r"^On .+wrote:$", stripped):
            break
        if stripped:
            lines.append(stripped)
    return " ".join(lines)[:limit]


def classify(msg: email.message.Message, known_ids: set[str], known_senders: dict[str, str]):
    """Returns ("reply"|"bounce", our_message_id_or_None, sender) or None.

    `known_ids`: Message-IDs we sent. `known_senders`: prospect address → our
    latest Message-ID to them (for replies that lost their threading headers).
    """
    sender = parseaddr(msg.get("From", ""))[1].lower()

    if any(s in sender for s in BOUNCE_SENDERS):
        for mid in message_ids_in(_plain_text(msg)):
            if mid in known_ids:
                return "bounce", mid, sender
        return None

    for mid in message_ids_in(f"{msg.get('In-Reply-To', '')} {msg.get('References', '')}"):
        if mid in known_ids:
            return "reply", mid, sender

    if sender in known_senders:
        return "reply", known_senders[sender], sender
    return None


def check_inbox() -> dict:
    """Scans recent mail and stops cadences that got a reply or bounced."""
    if not is_configured():
        return {"checked": False, "reason": "IMAP not configured"}

    with session_scope() as db:
        rows = db.execute(
            select(Message.message_id, Message.delivery, Message.delivered_to, Account.email, Account.cadence_state)
            .join(Account, Account.id == Message.account_id)
            .where(Message.message_id.is_not(None))
        ).all()

    known_ids = {r.message_id for r in rows}
    if not known_ids:
        _last_check.update(at=utcnow().isoformat() + "Z", error=None)
        return {"checked": True, "replies": 0, "bounces": 0}

    # Only live sends reached the prospect's real address, so only those can
    # be matched by sender. Test sends must match by thread headers.
    known_senders = {
        r.email.lower(): r.message_id for r in rows if r.delivery == "live" and r.email
    }

    since = (utcnow() - timedelta(days=settings.INBOX_LOOKBACK_DAYS)).strftime("%d-%b-%Y")
    replies = bounces = 0
    try:
        imap = imaplib.IMAP4_SSL(settings.IMAP_HOST, settings.IMAP_PORT)
        try:
            imap.login(settings.IMAP_USER, settings.IMAP_PASSWORD)
            imap.select("INBOX", readonly=True)
            _, data = imap.search(None, f"(SINCE {since})")
            nums = (data[0] or b"").split()
            for num, header_msg in _fetch_headers(imap, nums):
                sender = parseaddr(header_msg.get("From", ""))[1].lower()
                threaded = any(
                    mid in known_ids
                    for mid in message_ids_in(f"{header_msg.get('In-Reply-To', '')} {header_msg.get('References', '')}")
                )
                if not (threaded or sender in known_senders or any(b in sender for b in BOUNCE_SENDERS)):
                    continue
                _, fetched = imap.fetch(num, "(BODY.PEEK[])")
                raw = next((part[1] for part in fetched if isinstance(part, tuple)), None)
                if not raw:
                    continue
                msg = email.message_from_bytes(raw)
                match = classify(msg, known_ids, known_senders)
                if match and _apply(match, msg):
                    if match[0] == "reply":
                        replies += 1
                    else:
                        bounces += 1
        finally:
            try:
                imap.logout()
            except Exception:
                pass
    except (imaplib.IMAP4.error, OSError) as e:
        _last_check.update(at=utcnow().isoformat() + "Z", error=str(e))
        log.warning("Inbox check failed: %s", e)
        return {"checked": False, "reason": str(e)}

    _last_check.update(at=utcnow().isoformat() + "Z", error=None, replies=replies, bounces=bounces)
    return {"checked": True, "replies": replies, "bounces": bounces}


HEADER_FIELDS = "(BODY.PEEK[HEADER.FIELDS (FROM IN-REPLY-TO REFERENCES)])"


def _fetch_headers(imap, nums, batch: int = 200):
    """Yields (num, headers-only Message) in batches — cheap even for big inboxes."""
    for i in range(0, len(nums), batch):
        chunk = nums[i : i + batch]
        _, fetched = imap.fetch(b",".join(chunk), HEADER_FIELDS)
        for part in fetched:
            if isinstance(part, tuple):
                num = part[0].split()[0]
                yield num, email.message_from_bytes(part[1])


def _received_at(msg: email.message.Message):
    try:
        dt = parsedate_to_datetime(msg.get("Date"))
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except (TypeError, ValueError):
        return None


def _apply(match, msg: email.message.Message) -> bool:
    """Stops the matched account's cadence. Returns True if anything changed."""
    kind, message_id, sender = match
    with session_scope() as db:
        sent = db.scalar(select(Message).where(Message.message_id == message_id))
        if not sent:
            return False
        account = db.get(Account, sent.account_id)
        if not account or account.cadence_state not in STOPPABLE_STATES:
            return False
        received = _received_at(msg)
        if received and received < sent.sent_at - timedelta(minutes=5):
            return False  # older than our email, so it can't be a reply to it

        account.next_follow_up_at = None
        if kind == "reply":
            account.cadence_state = "replied"
            account.replied_at = utcnow()
            account.reply_snippet = reply_snippet(msg) or _decode(msg.get("Subject"))
            text = f"[{account.company}] ✉ Reply received from {sender} — follow-ups stopped"
        else:
            account.cadence_state = "bounced"
            text = f"[{account.company}] ✗ Email bounced — follow-ups stopped"
        db.add(Activity(campaign_id=account.campaign_id, kind="inbox", level="ok" if kind == "reply" else "err", message=text))
        return True


def mark_bounced_by_message_id(message_id: str, reason: str = "") -> bool:
    """Used by the SendGrid event webhook."""
    with session_scope() as db:
        sent = db.scalar(select(Message).where(Message.message_id == message_id))
        if not sent:
            return False
        account = db.get(Account, sent.account_id)
        if not account or account.cadence_state not in STOPPABLE_STATES:
            return False
        account.cadence_state = "bounced"
        account.next_follow_up_at = None
        db.add(
            Activity(
                campaign_id=account.campaign_id,
                kind="inbox",
                level="err",
                message=f"[{account.company}] ✗ Email bounced{f' ({reason})' if reason else ''} — follow-ups stopped",
            )
        )
        return True
