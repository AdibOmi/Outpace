"""Tables: campaigns → accounts → messages (each outreach touch), plus an
activity log per campaign and a tiny key/value table for app-wide counters."""
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base, iso, utcnow

DEFAULT_CADENCE_STEPS = [3, 7, 14]


def new_id() -> str:
    return str(uuid.uuid4())


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    number: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    # The background job currently working on this campaign, if any.
    job_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)  # "run" | "followups"
    job_state: Mapped[str] = mapped_column(String(20), default="idle")  # idle | running | stopping
    job_total: Mapped[int] = mapped_column(Integer, default=0)
    job_done: Mapped[int] = mapped_column(Integer, default=0)
    job_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    accounts: Mapped[list["Account"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan", order_by="Account.position"
    )

    @property
    def cadence_steps(self) -> list[int]:
        steps = (self.config or {}).get("cadenceSteps") or []
        steps = [int(s) for s in steps if isinstance(s, (int, float, str)) and str(s).isdigit() and int(s) > 0]
        return steps or DEFAULT_CADENCE_STEPS

    def summary(self) -> dict:
        return {
            "id": self.id,
            "number": self.number,
            "name": self.name,
            "accountCount": len(self.accounts),
            "createdAt": iso(self.created_at),
            "updatedAt": iso(self.updated_at),
        }

    def job(self) -> dict:
        return {
            "kind": self.job_kind,
            "state": self.job_state,
            "total": self.job_total,
            "done": self.job_done,
            "startedAt": iso(self.job_started_at),
        }


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    company: Mapped[str] = mapped_column(String(300))
    contact: Mapped[str] = mapped_column(String(300), default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    email: Mapped[str] = mapped_column(String(320), default="")
    industry: Mapped[str] = mapped_column(String(300), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | csv | prospecting | import

    # pending → researching → drafting → sent | error
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    research: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Follow-up cadence. cadence_state: active | replied | won | lost | completed | bounced
    cadence_step: Mapped[int] = mapped_column(Integer, default=0)
    cadence_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reply_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    campaign: Mapped[Campaign] = relationship(back_populates="accounts")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="account", cascade="all, delete-orphan", order_by="Message.step"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "company": self.company,
            "contact": self.contact,
            "title": self.title,
            "email": self.email,
            "industry": self.industry,
            "notes": self.notes,
            "source": self.source,
            "status": self.status,
            "errorMessage": self.error_message,
            "research": self.research,
            "cadenceStep": self.cadence_step,
            "cadenceState": self.cadence_state,
            "nextFollowUpAt": iso(self.next_follow_up_at),
            "repliedAt": iso(self.replied_at),
            "replySnippet": self.reply_snippet,
        }


class Message(Base):
    """One outreach touch: step 0 is the initial email, 1..n are follow-ups."""

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[str] = mapped_column(String(36), index=True)
    step: Mapped[int] = mapped_column(Integer, default=0)
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    delivery: Mapped[str] = mapped_column(String(20), default="simulated")  # simulated | test | live
    delivered_to: Mapped[str | None] = mapped_column(String(320), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(500), nullable=True, index=True)

    # Rep feedback — the learning loop.
    rating: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    account: Mapped[Account] = relationship(back_populates="messages")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "accountId": self.account_id,
            "step": self.step,
            "subject": self.subject,
            "body": self.body,
            "sentAt": iso(self.sent_at),
            "delivery": self.delivery,
            "deliveredTo": self.delivered_to,
            "messageId": self.message_id,
            "rating": self.rating,
            "notes": self.notes,
        }


class Activity(Base):
    """The agent's log, shown live on the Run and Follow-ups pages."""

    __tablename__ = "activity"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="run")  # run | followups | inbox | system
    level: Mapped[str] = mapped_column(String(10), default="")  # "" | info | ok | err
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "type": self.level,
            "msg": self.message,
            "time": iso(self.created_at),
        }


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
