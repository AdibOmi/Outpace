"""In-process scheduler (APScheduler): sends due follow-ups and checks the
inbox for replies. Runs inside the API process, so deploy a single always-on
instance with one worker (see README → Deployment)."""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

import inbox
import jobs
import settings

log = logging.getLogger("outpace.scheduler")

_scheduler: BackgroundScheduler | None = None
_last_runs: dict = {}


def _followups_tick():
    try:
        _last_runs["followups"] = jobs.run_due_followups_everywhere()
    except Exception:
        log.exception("Follow-up tick failed")


def _inbox_tick():
    try:
        _last_runs["inbox"] = inbox.check_inbox()
    except Exception:
        log.exception("Inbox tick failed")


def start() -> None:
    global _scheduler
    if not settings.SCHEDULER_ENABLED or _scheduler:
        return
    _scheduler = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1})
    _scheduler.add_job(_followups_tick, "interval", minutes=settings.FOLLOWUP_CHECK_MINUTES, id="followups")
    if inbox.is_configured():
        _scheduler.add_job(_inbox_tick, "interval", minutes=settings.INBOX_CHECK_MINUTES, id="inbox")
    _scheduler.start()
    log.info("Scheduler started")


def shutdown() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def status() -> dict:
    jobs_info = {}
    if _scheduler:
        for job in _scheduler.get_jobs():
            jobs_info[job.id] = job.next_run_time.isoformat() if job.next_run_time else None
    return {
        "enabled": bool(_scheduler),
        "followupMinutes": settings.FOLLOWUP_CHECK_MINUTES,
        "inboxMinutes": settings.INBOX_CHECK_MINUTES,
        "nextRuns": jobs_info,
    }
