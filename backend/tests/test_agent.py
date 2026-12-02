import pytest

import agent
import llm


def test_parse_json_tolerates_fences_and_prose():
    assert agent.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert agent.parse_json('Here you go: {"a": 2} hope it helps') == {"a": 2}
    with pytest.raises(ValueError):
        agent.parse_json("no json here")


def test_feedback_memory_uses_last_ten_reviewed():
    examples = [{"company": f"C{i}", "rating": "✓ Approved", "subject": f"S{i}"} for i in range(12)]
    examples.append({"company": "Unrated", "rating": None})
    memory = agent.feedback_memory(examples)
    assert "C2\n" in memory and "C1\n" not in memory and "Unrated" not in memory


def test_final_followup_is_a_breakup_email():
    email, _ = agent.draft_followup({"senderName": "Al"}, {"company": "Acme", "contact": "Jane"}, {}, [], 3, 3, "")
    assert "close the loop" in email["body"]


def test_llm_retries_rate_limits(monkeypatch):
    calls = []

    def flaky(*args):
        calls.append(1)
        if len(calls) < 3:
            raise llm.LLMError(429, "rate limited")
        return "ok"

    monkeypatch.setattr(llm, "_generate_once", flaky)
    monkeypatch.setattr(llm, "BACKOFF_SECONDS", (0, 0, 0))
    assert llm.generate("s", "u") == "ok" and len(calls) == 3


def test_polish_is_noop_without_polish_provider():
    email = {"subject": "S", "body": "B"}
    assert agent.polish({}, email) == (email, [])
