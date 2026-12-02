"""Test setup: a throwaway SQLite DB, no AI/email/IMAP credentials (demo mode),
no scheduler, and jobs that run synchronously instead of in threads."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="outpace-test-")
os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{Path(_tmp) / 'test.db'}",
        "SCHEDULER_ENABLED": "false",
        # Empty values beat backend/.env (python-dotenv never overrides set vars).
        "LLM_PROVIDER": "",
        "GEMINI_API_KEY": "",
        "ANTHROPIC_API_KEY": "",
        "RESEARCH_PROVIDER": "",
        "WRITING_PROVIDER": "",
        "POLISH_PROVIDER": "",
        "SMTP_USER": "",
        "SMTP_APP_PASSWORD": "",
        "SENDGRID_API_KEY": "",
        "EMAIL_PROVIDER": "",
        "EMAIL_FROM": "",
        "IMAP_USER": "",
        "IMAP_PASSWORD": "",
        "APP_PASSWORD": "",
        "SENDGRID_WEBHOOK_TOKEN": "hook-secret",
    }
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jobs  # noqa: E402
import main  # noqa: E402
from db import Base, engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


class _SyncThread:
    def __init__(self, target, name=None, daemon=None):
        self.target = target

    def start(self):
        self.target()


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    monkeypatch.setattr(jobs.threading, "Thread", _SyncThread)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


PLAYBOOK = {
    "serviceDescription": "We build outbound pipelines for SaaS teams.",
    "icp": "B2B SaaS, 50-500 employees",
    "researchGuide": "Look for funding and hiring.",
    "outreachGuide": "Short, specific, one CTA.",
    "senderName": "Alex Kim, Founding AE",
    "cadenceSteps": [3, 7],
}

CSV = (
    "Company,Contact Name,Title,Email,Industry,Notes\n"
    '"Acme, Inc",Jane Smith,VP Sales,jane@acme.com,SaaS,Recent funding\n'
    "Beta,Bob Ray,CTO,bob@beta.io,Fintech,\n"
)


@pytest.fixture
def campaign(client):
    c = client.post("/api/campaigns", json={"config": PLAYBOOK}).json()
    client.post(f"/api/campaigns/{c['id']}/accounts/import-csv", json={"csv": CSV})
    return c
