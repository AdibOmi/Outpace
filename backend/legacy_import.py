"""Imports campaigns that the old frontend kept in the browser's localStorage."""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from db import utcnow
from models import Account, Campaign, Message

ACCOUNT_STATUSES = {"pending", "sent", "error"}
CADENCE_STATES = {"active", "replied", "won", "lost", "completed"}


def _dt(value) -> datetime | None:
    if not value:
        return None
    """ISO string → naive UTC datetime (the format the database stores)."""
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _s(value) -> str:
    return str(value or "").strip()


def import_campaigns(db: Session, campaigns: list[dict], next_number) -> int:
    imported = 0
    for raw in campaigns:
        if not isinstance(raw, dict):
            continue
        campaign_id = _s(raw.get("id"))
        if campaign_id and db.get(Campaign, campaign_id):
            continue  # already imported

        number = next_number(db)
        campaign = Campaign(
            number=number,
            name=_s(raw.get("name")) or f"Campaign {number}",
            config=raw.get("config") if isinstance(raw.get("config"), dict) else {},
            created_at=_dt(raw.get("createdAt")) or utcnow(),
        )
        if campaign_id and len(campaign_id) <= 36:
            campaign.id = campaign_id
        db.add(campaign)
        db.flush()

        results = {r.get("id"): r for r in raw.get("results") or [] if isinstance(r, dict)}
        feedback = raw.get("feedback") if isinstance(raw.get("feedback"), dict) else {}
        followups = [f for f in raw.get("followUps") or [] if isinstance(f, dict)]

        for position, a in enumerate(raw.get("accounts") or []):
            if not isinstance(a, dict) or not _s(a.get("company")):
                continue
            old_id = a.get("id")
            result = results.get(old_id) or {}
            status = a.get("status") if a.get("status") in ACCOUNT_STATUSES else "pending"
            account = Account(
                campaign_id=campaign.id,
                position=position,
                company=_s(a.get("company")),
                contact=_s(a.get("contact")),
                title=_s(a.get("title")),
                email=_s(a.get("email")),
                industry=_s(a.get("industry")),
                notes=_s(a.get("notes")),
                source="import",
                status=status,
                error_message=result.get("errorMessage"),
                research=result.get("research") if isinstance(result.get("research"), dict) else None,
                cadence_step=int(a.get("cadenceStep") or 0),
                cadence_state=a.get("cadenceState") if a.get("cadenceState") in CADENCE_STATES else None,
                next_follow_up_at=_dt(a.get("nextFollowUpAt")),
            )
            db.add(account)
            db.flush()

            email = result.get("generatedEmail") if isinstance(result.get("generatedEmail"), dict) else None
            if status == "sent" and email:
                review = feedback.get(old_id) if isinstance(feedback.get(old_id), dict) else {}
                db.add(
                    Message(
                        account_id=account.id,
                        campaign_id=campaign.id,
                        step=0,
                        subject=_s(email.get("subject")),
                        body=_s(email.get("body")),
                        sent_at=_dt(result.get("sentAt")) or utcnow(),
                        delivery=_s(result.get("delivery")) or "simulated",
                        delivered_to=result.get("deliveredTo"),
                        message_id=result.get("messageId"),
                        rating=review.get("rating"),
                        notes=review.get("notes"),
                    )
                )
            for f in followups:
                if f.get("accountId") != old_id:
                    continue
                db.add(
                    Message(
                        account_id=account.id,
                        campaign_id=campaign.id,
                        step=int(f.get("step") or 1),
                        subject=_s(f.get("subject")),
                        body=_s(f.get("body")),
                        sent_at=_dt(f.get("sentAt")) or utcnow(),
                        delivery=_s(f.get("delivery")) or "simulated",
                        delivered_to=f.get("deliveredTo"),
                        message_id=f.get("messageId"),
                    )
                )
        imported += 1
    return imported
