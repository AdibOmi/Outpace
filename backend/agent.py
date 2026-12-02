"""The SDR agent's jobs: research an account, draft the first email, draft a
follow-up, and (optionally) polish a draft with a second model.

Each job builds its prompts from the campaign playbook (`config`) and the
feedback memory, calls the LLM, and parses a JSON reply. With no AI key
configured it returns clearly-labelled demo output so the whole pipeline can
still be exercised end to end.
"""
import json
import re

import llm

RATING_APPROVED = "✓ Approved"
RATING_REVISION = "~ Needs Revision"
RATING_REJECT = "✗ Reject"

DEMO_NOTE = "[Demo mode — generated without a live API key]"


# ── JSON parsing ─────────────────────────────────────────────────────────────

def parse_json(raw) -> dict:
    """Parses a JSON object, tolerating markdown fences and prose around it."""
    if isinstance(raw, dict):
        return raw
    text = re.sub(r"```(?:json)?", "", str(raw or ""), flags=re.I).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def _or(value, fallback="Not provided") -> str:
    value = (value or "").strip() if isinstance(value, str) else value
    return value or fallback


# ── Feedback memory (the learning loop) ─────────────────────────────────────

def feedback_memory(examples: list[dict]) -> str:
    """`examples`: reviewed messages, oldest first, each with company, rating,
    notes, angle, subject, body. The last 10 are used."""
    reviewed = [e for e in examples if e.get("rating")][-10:]
    if not reviewed:
        return (
            "There are no reviewed outreach examples yet.\n\n"
            "Follow the campaign playbook, templates, and outreach guidelines."
        )

    blocks = []
    for i, e in enumerate(reviewed, 1):
        blocks.append(
            f"Example {i}\n\n"
            f"Company:\n{e.get('company')}\n\n"
            f"Review:\n{e['rating']}\n\n"
            f"Reviewer notes:\n{_or(e.get('notes'), 'No additional notes')}\n\n"
            f"Research angle:\n{_or(e.get('angle'), 'Not available')}\n\n"
            f"Email subject:\n{_or(e.get('subject'), 'Not available')}\n\n"
            f"Email body:\n{_or(e.get('body'), 'Not available')}"
        )

    return (
        "PREVIOUS REVIEWED OUTREACH EXAMPLES\n\n"
        + "\n\n------------------------------\n\n".join(blocks)
        + """

Use these examples as feedback memory.

Learning rules:
- Approved emails show patterns that should generally be repeated.
- Needs Revision feedback shows what should be improved.
- Rejected emails show patterns that should be avoided.
- Prioritize the reviewer's written notes.
- Learn tone, structure, CTA style, length, and personalization preferences.
- Never copy company-specific facts from a previous account.
- Adapt the learned patterns to the current account.
- Never mention these previous reviews in the generated email."""
    )


# ── Prompts ──────────────────────────────────────────────────────────────────

def _research_system(config: dict) -> str:
    return f"""You are a world-class B2B sales researcher.

Produce a concise, actionable research brief connecting the account's
business context to the seller's service.

Use web search to find recent, specific facts about the account (news,
funding, hiring, product launches, leadership changes) and base the brief on
what you find rather than on generic assumptions.

Service context:
{_or(config.get('serviceDescription'))}

Ideal customer profile:
{_or(config.get('icp'))}

Research guidelines:
{_or(config.get('researchGuide'))}

Your final answer must be only valid JSON (no prose before or after) with
this structure:

{{
  "pain_points": ["..."],
  "opportunity": "1–2 sentences describing the specific opportunity",
  "angle": "The strongest outreach hook",
  "tone_notes": "Tone and style recommendations for this contact"
}}"""


def _account_block(account: dict) -> str:
    return f"""Account:
{account['company']}

Contact:
{_or(account.get('contact'))}

Title:
{_or(account.get('title'))}

Industry:
{_or(account.get('industry'))}

Notes:
{_or(account.get('notes'))}

Email:
{_or(account.get('email'))}"""


def _email_system(config: dict, memory: str) -> str:
    sender = _or(config.get("senderName"), "the sender")
    templates = config.get("templates")
    templates_block = f"\nBest-performing templates for reference:\n\n{templates}\n" if templates else ""
    return f"""You are a top-performing B2B sales copywriter.

Write cold emails that:
- Feel genuinely personalized
- Are concise
- Avoid generic claims
- Connect the research to the seller's service
- End with a clear, low-friction CTA

Seller's service:
{_or(config.get('serviceDescription'))}

Sender:
{sender}

Outreach guidelines:
{_or(config.get('outreachGuide'))}
{templates_block}
{memory}

Return only valid JSON with this structure:

{{
  "subject": "...",
  "body": "Complete email body without the subject line"
}}

Sign the email as:
{sender}"""


def _followup_system(config: dict, memory: str, step: int, total: int) -> str:
    sender = _or(config.get("senderName"), "the sender")
    final = step >= total
    rule = (
        'This is the FINAL touch in the cadence. Write a polite "closing the loop" breakup email '
        "that gives the prospect an easy, low-pressure out, while leaving the door open."
        if final
        else 'Add one new angle, proof point, or question that moves the conversation forward — do not just "bump" the thread.'
    )
    return f"""You are a top-performing B2B sales copywriter writing a FOLLOW-UP email.
This is follow-up #{step} of {total} in an outbound cadence.

Rules:
- Do not repeat the original pitch verbatim — build on it.
- Reference that this is a follow-up without sounding apologetic or needy.
- Keep it noticeably shorter than a first-touch email.
- {rule}

Seller's service:
{_or(config.get('serviceDescription'))}

Sender:
{sender}

Outreach guidelines:
{_or(config.get('outreachGuide'))}

{memory}

Return only valid JSON with this structure:

{{
  "subject": "...",
  "body": "Complete email body without the subject line"
}}

Sign the email as:
{sender}"""


POLISH_SYSTEM = """You are an expert editor of B2B cold emails.

Polish the email below: tighten wording, fix grammar, and make it read
naturally and human. Keep the same facts, structure, call to action,
signature and roughly the same length. Do not add new claims. Respect the
outreach guidelines.

Outreach guidelines:
{guide}

Return only valid JSON with this structure:

{{
  "subject": "...",
  "body": "..."
}}"""


# ── Jobs ─────────────────────────────────────────────────────────────────────
# Each returns (result_dict, notes) where notes are log lines worth showing.

def research(config: dict, account: dict) -> tuple[dict, list[str]]:
    if not llm.is_configured("research"):
        return _demo_research(account), ["Demo mode — no AI key configured"]

    raw = llm.generate(_research_system(config), _account_block(account), web_search=True, role="research")
    try:
        brief = parse_json(raw)
        return {
            "pain_points": [str(p) for p in brief.get("pain_points") or []],
            "opportunity": str(brief.get("opportunity") or ""),
            "angle": str(brief.get("angle") or ""),
            "tone_notes": str(brief.get("tone_notes") or ""),
        }, []
    except (ValueError, json.JSONDecodeError):
        return (
            {"pain_points": [], "opportunity": "", "angle": str(raw or "")[:200], "tone_notes": ""},
            ["Research response was not valid JSON. A fallback was used."],
        )


def draft_email(config: dict, account: dict, brief: dict, memory: str) -> tuple[dict, list[str]]:
    if not llm.is_configured("writing"):
        return _demo_email(config, account, brief), []

    user = f"""Current contact:
{_or(account.get('contact'))}

Job title:
{_or(account.get('title'))}

Company:
{account['company']}

Industry:
{_or(account.get('industry'))}

Email:
{_or(account.get('email'))}

Research brief:
{json.dumps(brief, indent=2)}"""

    raw = llm.generate(_email_system(config, memory), user, role="writing")
    return _email_from(raw, "Following up")


def draft_followup(
    config: dict, account: dict, brief: dict, history: list[dict], step: int, total: int, memory: str
) -> tuple[dict, list[str]]:
    """`history`: earlier touches, each {step, subject, body}; step 0 is the initial email."""
    if not llm.is_configured("writing"):
        return _demo_followup(config, account, step, total), []

    initial = next((h for h in history if h["step"] == 0), None)
    prior = [h for h in history if h["step"] > 0]
    prior_text = (
        "\n\n".join(f"Follow-up {h['step']} — Subject: {h['subject']}\n{h['body']}" for h in prior) or "None"
    )
    user = f"""Account:
{account['company']}

Contact:
{_or(account.get('contact'))}

Title:
{_or(account.get('title'))}

Research brief:
{json.dumps(brief or {}, indent=2)}

Original email sent:
Subject: {initial['subject'] if initial else 'Not available'}
{initial['body'] if initial else 'Not available'}

Previous follow-ups sent so far:
{prior_text}

This will be follow-up #{step} of {total}."""

    raw = llm.generate(_followup_system(config, memory, step, total), user, role="writing")
    return _email_from(raw, f"Following up — {account['company']}")


def polish(config: dict, email: dict) -> tuple[dict, list[str]]:
    """Second-model polishing pass. A no-op unless POLISH_PROVIDER is configured."""
    if not llm.is_configured("polish"):
        return email, []
    try:
        raw = llm.generate(
            POLISH_SYSTEM.format(guide=_or(config.get("outreachGuide"))),
            f"Subject: {email['subject']}\n\n{email['body']}",
            role="polish",
        )
        polished = parse_json(raw)
        if polished.get("subject") and polished.get("body"):
            return {"subject": str(polished["subject"]), "body": str(polished["body"])}, [
                f"Polished with {llm.provider('polish')}"
            ]
    except (llm.LLMError, ValueError, json.JSONDecodeError) as e:
        return email, [f"Polishing skipped: {e}"]
    return email, ["Polishing skipped: unexpected response"]


def _email_from(raw, fallback_subject: str) -> tuple[dict, list[str]]:
    try:
        email = parse_json(raw)
        subject, body = str(email.get("subject") or "").strip(), str(email.get("body") or "").strip()
        if body:
            return {"subject": subject or fallback_subject, "body": body}, []
    except (ValueError, json.JSONDecodeError):
        pass
    return {"subject": fallback_subject, "body": str(raw or "")}, [
        "Email response was not valid JSON. A fallback was used."
    ]


# ── Demo output (no AI key) ─────────────────────────────────────────────────

def _first_name(account: dict) -> str:
    return (account.get("contact") or "there").split(" ")[0] or "there"


def _sender(config: dict) -> str:
    return _or(config.get("senderName"), "The team")


def _demo_research(account: dict) -> dict:
    company = account.get("company") or "the company"
    title = account.get("title") or "the team"
    industry = account.get("industry") or "their industry"
    return {
        "pain_points": [
            f"Manual processes are slowing {company} down as they scale.",
            f"Limited visibility makes it hard for {title} to prioritize what matters.",
        ],
        "opportunity": f"{company} is well positioned to streamline operations and free up time for higher-value work in {industry}.",
        "angle": f"Show {company} how similar teams in {industry} cut manual work while improving results.",
        "tone_notes": f"{DEMO_NOTE} Keep it concise, consultative, and specific to their situation.",
    }


def _demo_email(config: dict, account: dict, brief: dict) -> dict:
    angle = (brief or {}).get("angle") or "streamline how your team works"
    return {
        "subject": f"Quick idea for {account.get('company') or 'your team'}",
        "body": f"Hi {_first_name(account)},\n\n{angle}\n\nWorth a quick chat this week?\n\nBest,\n{_sender(config)}",
    }


def _demo_followup(config: dict, account: dict, step: int, total: int) -> dict:
    company = account.get("company") or "your team"
    if step >= total:
        body = (
            f"Hi {_first_name(account)},\n\nI haven't heard back, so I'll assume the timing isn't right "
            f"and close the loop for now. If streamlining things at {company} becomes a priority, "
            f"I'm one reply away.\n\nBest,\n{_sender(config)}"
        )
    else:
        body = (
            f"Hi {_first_name(account)},\n\nFollowing up on my earlier note — one question: what's the "
            f"biggest bottleneck for {company} this quarter?\n\nBest,\n{_sender(config)}"
        )
    return {"subject": f"Re: Quick idea for {company}", "body": body}
