from datetime import timedelta

import auth
import jobs
import settings
from db import session_scope, utcnow
from models import Account, Message


def detail(client, cid):
    return client.get(f"/api/campaigns/{cid}").json()


def make_all_due():
    with session_scope() as db:
        for a in db.query(Account).all():
            if a.next_follow_up_at:
                a.next_follow_up_at = utcnow() - timedelta(minutes=1)


def test_campaign_numbers_are_never_reused(client):
    a = client.post("/api/campaigns", json={}).json()
    b = client.post("/api/campaigns", json={}).json()
    client.delete(f"/api/campaigns/{b['id']}")
    c = client.post("/api/campaigns", json={}).json()
    assert (a["name"], c["name"]) == ("Campaign 1", "Campaign 3")


def test_csv_import_handles_quotes_dedupes_and_rejects_bad_rows(client, campaign):
    accounts = detail(client, campaign["id"])["accounts"]
    assert [a["company"] for a in accounts] == ["Acme, Inc", "Beta"]
    again = client.post(
        f"/api/campaigns/{campaign['id']}/accounts/import-csv",
        json={"csv": "email,company\nJANE@acme.com,Acme\nnot-an-email,Nope\nnew@x.io,Xco"},
    ).json()
    assert again == {"added": 1, "duplicates": 1, "invalid": 1}


def test_run_researches_drafts_sends_and_schedules(client, campaign):
    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    d = detail(client, cid)
    assert d["job"]["state"] == "idle"
    assert {a["status"] for a in d["accounts"]} == {"sent"}
    assert all(a["cadenceState"] == "active" and a["nextFollowUpAt"] for a in d["accounts"])
    assert len(d["messages"]) == 2 and all(m["delivery"] == "simulated" for m in d["messages"])
    assert "Alex Kim" in d["messages"][0]["body"]
    assert any("Campaign complete" in a["msg"] for a in d["activity"])
    assert client.post(f"/api/campaigns/{cid}/run").status_code == 400  # nothing pending


def test_followups_run_when_due_then_complete_cadence(client, campaign):
    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    client.post(f"/api/campaigns/{cid}/followups/run")
    assert len(detail(client, cid)["messages"]) == 2  # nothing due yet

    for _ in range(2):  # cadence [3, 7] → two follow-ups
        make_all_due()
        client.post(f"/api/campaigns/{cid}/followups/run")

    d = detail(client, cid)
    assert sorted(m["step"] for m in d["messages"]) == [0, 0, 1, 1, 2, 2]
    assert {a["cadenceState"] for a in d["accounts"]} == {"completed"}
    assert all(a["nextFollowUpAt"] is None for a in d["accounts"])


def test_scheduler_tick_sends_due_followups_and_respects_opt_out(client, campaign):
    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    make_all_due()

    client.patch(f"/api/campaigns/{cid}", json={"config": {**campaign["config"], "autoFollowUps": False}})
    assert jobs.run_due_followups_everywhere() == 0

    client.patch(f"/api/campaigns/{cid}", json={"config": campaign["config"]})
    assert jobs.run_due_followups_everywhere() == 1
    assert sum(m["step"] == 1 for m in detail(client, cid)["messages"]) == 2


def test_marking_replied_stops_followups_and_reactivate_reschedules(client, campaign):
    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    acc = detail(client, cid)["accounts"][0]
    r = client.patch(f"/api/accounts/{acc['id']}", json={"cadenceState": "replied"}).json()
    assert r["cadenceState"] == "replied" and r["nextFollowUpAt"] is None
    r = client.patch(f"/api/accounts/{acc['id']}", json={"cadenceState": "active"}).json()
    assert r["cadenceState"] == "active" and r["nextFollowUpAt"]


def test_send_now_sends_one_followup(client, campaign):
    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    acc = detail(client, cid)["accounts"][0]
    client.post(f"/api/accounts/{acc['id']}/follow-up")
    msgs = [m for m in detail(client, cid)["messages"] if m["accountId"] == acc["id"]]
    assert [m["step"] for m in msgs] == [0, 1]


def test_send_failure_marks_error_and_retry_requeues(client, campaign):
    cid = campaign["id"]
    # Test mode with no test inbox → every send fails.
    client.patch(f"/api/campaigns/{cid}", json={"config": {**campaign["config"], "deliveryMode": "test"}})
    client.post(f"/api/campaigns/{cid}/run")
    d = detail(client, cid)
    assert {a["status"] for a in d["accounts"]} == {"error"}
    assert "test inbox" in d["accounts"][0]["errorMessage"]
    assert d["accounts"][0]["research"]["unsent_draft"]["subject"]
    assert client.post(f"/api/campaigns/{cid}/retry-failed").json() == {"requeued": 2}


def test_feedback_is_saved_and_fed_into_later_drafts(client, campaign, monkeypatch):
    import agent

    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    msg = detail(client, cid)["messages"][0]
    client.patch(f"/api/messages/{msg['id']}", json={"rating": "~ Needs Revision", "notes": "Subject too long"})
    assert client.patch(f"/api/messages/{msg['id']}", json={"rating": "bogus"}).status_code == 400

    seen = {}
    real = agent.draft_email

    def spy(config, account, brief, memory):
        seen["memory"] = memory
        return real(config, account, brief, memory)

    monkeypatch.setattr(agent, "draft_email", spy)
    client.post(f"/api/campaigns/{cid}/accounts", json={"accounts": [{"company": "Gamma", "email": "g@gamma.io"}]})
    client.post(f"/api/campaigns/{cid}/run")
    assert "Subject too long" in seen["memory"] and "Needs Revision" in seen["memory"]


def test_prospecting_demo_mode_and_requires_icp(client, campaign):
    r = client.post(f"/api/campaigns/{campaign['id']}/prospects", json={"count": 3}).json()
    assert len(r["prospects"]) == 3 and "Demo" in r["note"]
    empty = client.post("/api/campaigns", json={}).json()
    assert client.post(f"/api/campaigns/{empty['id']}/prospects", json={}).status_code == 400


def test_export_csv(client, campaign):
    client.post(f"/api/campaigns/{campaign['id']}/run")
    r = client.get(f"/api/campaigns/{campaign['id']}/export.csv")
    assert r.status_code == 200 and "Acme, Inc" in r.text and r.text.startswith("Company,")


def test_legacy_import(client):
    legacy = {
        "id": "11111111-1111-1111-1111-111111111111",
        "name": "Old campaign",
        "config": {"icp": "x"},
        "accounts": [
            {"id": "a1", "company": "OldCo", "email": "o@old.co", "status": "sent",
             "cadenceStep": 1, "cadenceState": "active", "nextFollowUpAt": "2026-12-01T10:00:00.000Z"},
            {"id": "a2", "company": "Pending Co", "email": "p@p.co", "status": "pending"},
        ],
        "results": [{"id": "a1", "status": "sent", "research": {"angle": "A"},
                     "generatedEmail": {"subject": "S", "body": "B"}, "sentAt": "2026-11-20T10:00:00Z"}],
        "followUps": [{"accountId": "a1", "step": 1, "subject": "F", "body": "FB", "sentAt": "2026-11-23T10:00:00Z"}],
        "feedback": {"a1": {"rating": "✓ Approved", "notes": "good"}},
    }
    assert client.post("/api/import-local", json={"campaigns": [legacy]}).json() == {"imported": 1}
    assert client.post("/api/import-local", json={"campaigns": [legacy]}).json() == {"imported": 0}
    d = detail(client, legacy["id"])
    assert d["name"] == "Old campaign" and len(d["accounts"]) == 2
    assert [m["step"] for m in d["messages"]] == [0, 1]
    assert d["messages"][0]["rating"] == "✓ Approved"
    assert d["accounts"][0]["nextFollowUpAt"] == "2026-12-01T10:00:00Z"


def test_sendgrid_webhook_marks_bounce(client, campaign):
    cid = campaign["id"]
    client.post(f"/api/campaigns/{cid}/run")
    with session_scope() as db:
        m = db.query(Message).first()
        m.message_id = "<abc@outpace>"
        aid = m.account_id
    assert client.post("/api/webhooks/sendgrid?token=wrong", json=[]).status_code == 403
    r = client.post(
        "/api/webhooks/sendgrid?token=hook-secret",
        json=[{"event": "bounce", "outpace_message_id": "<abc@outpace>", "reason": "550 no such user"}],
    )
    assert r.json() == {"stopped": 1}
    acc = next(a for a in detail(client, cid)["accounts"] if a["id"] == aid)
    assert acc["cadenceState"] == "bounced"


def test_auth_required_when_password_set(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_PASSWORD", "s3cret")
    assert client.get("/api/campaigns").status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "s3cret"}).status_code == 200
    assert client.get("/api/campaigns").status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/campaigns").status_code == 401


def test_tokens_expire_and_reject_tampering():
    token = auth.make_token(now=1000)
    assert auth.valid_token(token, now=1001)
    assert not auth.valid_token(token, now=1000 + settings.SESSION_DAYS * 86400 + 1)
    assert not auth.valid_token(token[:-4] + "AAAA", now=1001)
    assert not auth.valid_token("garbage")
