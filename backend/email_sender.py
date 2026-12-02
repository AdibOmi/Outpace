"""Outbound email over SMTP — Gmail (or any SMTP server) or SendGrid's SMTP relay.

Both paths build the same RFC 5322 message, so our own Message-ID is kept.
That is what makes threading follow-ups and matching replies possible.
"""
import json
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

import settings


class EmailNotConfigured(RuntimeError):
    pass


def _credentials() -> tuple[str, int, str, str]:
    if settings.EMAIL_PROVIDER == "sendgrid":
        if not settings.SENDGRID_API_KEY or not settings.EMAIL_FROM:
            raise EmailNotConfigured("SENDGRID_API_KEY and EMAIL_FROM (a verified sender) must be set")
        return "smtp.sendgrid.net", 465, "apikey", settings.SENDGRID_API_KEY
    if not settings.SMTP_USER or not settings.SMTP_APP_PASSWORD:
        raise EmailNotConfigured("SMTP_USER and SMTP_APP_PASSWORD must be set")
    return settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_USER, settings.SMTP_APP_PASSWORD


def is_configured() -> bool:
    try:
        _credentials()
        return True
    except EmailNotConfigured:
        return False


def status() -> dict:
    return {
        "provider": settings.EMAIL_PROVIDER,
        "configured": is_configured(),
        "from": settings.EMAIL_FROM,
        "replyTo": settings.EMAIL_REPLY_TO,
    }


def build_message(
    to: str,
    subject: str,
    body: str,
    sender_name: str | None = None,
    in_reply_to: str | None = None,
    references: list[str] | None = None,
) -> EmailMessage:
    sender = settings.EMAIL_FROM
    msg = EmailMessage()
    msg["From"] = formataddr((sender_name, sender)) if sender_name else sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    if settings.EMAIL_REPLY_TO and settings.EMAIL_REPLY_TO != sender:
        msg["Reply-To"] = settings.EMAIL_REPLY_TO
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = " ".join(references or [in_reply_to])
    if settings.EMAIL_PROVIDER == "sendgrid":
        # Carried through to SendGrid's event webhook so bounces can be matched.
        msg["X-SMTPAPI"] = json.dumps({"unique_args": {"outpace_message_id": msg["Message-ID"]}})
    msg.set_content(body)
    return msg


def send_email(
    to: str,
    subject: str,
    body: str,
    sender_name: str | None = None,
    in_reply_to: str | None = None,
    references: list[str] | None = None,
) -> str:
    """Sends a plain-text email and returns its Message-ID.

    `in_reply_to` (and `references`) thread a follow-up under earlier emails.
    Raises EmailNotConfigured, smtplib.SMTPException or OSError.
    """
    host, port, user, password = _credentials()
    msg = build_message(to, subject, body, sender_name, in_reply_to, references)

    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as server:
            server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls(context=context)
            server.login(user, password)
            server.send_message(msg)

    return msg["Message-ID"]
