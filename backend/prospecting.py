"""Phase 3 — prospecting: find new target accounts that match the playbook's ICP.

Uses the configured AI provider's web search (free with a Gemini key) to find
real companies and, where published publicly, a relevant contact. Emails are
never guessed: a candidate with no public address comes back with an empty
email for the rep to fill in.
"""
import json

import agent
import llm

MAX_PROSPECTS = 15

SYSTEM = """You are an expert B2B prospector working for a salesperson.

Find REAL companies that match the ideal customer profile below and would
benefit from the seller's service. Use web search. Prefer companies with a
recent trigger (funding, hiring, expansion, new product, leadership change).

Seller's service:
{service}

Ideal customer profile:
{icp}

Research guidelines (use them to judge fit):
{guide}

For each company, try to identify one relevant decision maker (name + title)
from public sources such as the company's team page or press releases.

STRICT RULES:
- Only include companies you have evidence actually exist.
- Never invent or guess an email address. Include an email ONLY if it is
  published publicly; otherwise use an empty string.
- Do not include any company from the exclusion list.

Your final answer must be only valid JSON (no prose before or after):

{{
  "prospects": [
    {{
      "company": "...",
      "website": "https://...",
      "industry": "...",
      "contact": "Full name or empty string",
      "title": "Job title or empty string",
      "email": "public email or empty string",
      "why_fit": "One sentence on why they match the ICP, citing the trigger",
      "source": "URL where you found the key fact"
    }}
  ]
}}"""


def find_prospects(config: dict, count: int, extra: str, exclude: list[str]) -> tuple[list[dict], str | None]:
    """Returns (candidates, note). `note` explains demo mode or a parsing fallback."""
    count = max(1, min(int(count or 5), MAX_PROSPECTS))

    if not llm.is_configured("research"):
        return _demo(count), "Demo mode — no AI key configured, so these prospects are fictional."

    user = f"Find {count} prospects."
    if extra.strip():
        user += f"\n\nAdditional criteria from the salesperson:\n{extra.strip()}"
    if exclude:
        user += "\n\nExclusion list (already in the campaign):\n" + "\n".join(f"- {c}" for c in exclude[:200])

    raw = llm.generate(
        SYSTEM.format(
            service=agent._or(config.get("serviceDescription")),
            icp=agent._or(config.get("icp")),
            guide=agent._or(config.get("researchGuide")),
        ),
        user,
        web_search=True,
        role="research",
    )
    try:
        data = agent.parse_json(raw)
    except (ValueError, json.JSONDecodeError):
        return [], "The AI's answer could not be read as a prospect list. Try again."

    excluded = {c.strip().lower() for c in exclude}
    seen, prospects = set(), []
    for p in data.get("prospects") or []:
        if not isinstance(p, dict):
            continue
        company = str(p.get("company") or "").strip()
        key = company.lower()
        if not company or key in excluded or key in seen:
            continue
        seen.add(key)
        email = str(p.get("email") or "").strip()
        prospects.append(
            {
                "company": company,
                "website": str(p.get("website") or "").strip(),
                "industry": str(p.get("industry") or "").strip(),
                "contact": str(p.get("contact") or "").strip(),
                "title": str(p.get("title") or "").strip(),
                "email": email if "@" in email else "",
                "whyFit": str(p.get("why_fit") or "").strip(),
                "source": str(p.get("source") or "").strip(),
            }
        )
    return prospects[:count], None


def _demo(count: int) -> list[dict]:
    samples = [
        ("Northwind Analytics", "Data & Analytics", "Priya Shah", "VP Sales"),
        ("Brightlane Logistics", "Logistics", "Marcus Lee", "Head of Revenue"),
        ("Cedarpoint Health", "Healthtech", "Elena Ruiz", "COO"),
        ("Quillstack", "B2B SaaS", "Tom Becker", "Founder & CEO"),
        ("Harborview Fintech", "Fintech", "Aisha Karim", "Director of Growth"),
    ]
    out = []
    for i in range(count):
        company, industry, contact, title = samples[i % len(samples)]
        suffix = f" {i // len(samples) + 1}" if i >= len(samples) else ""
        slug = (company + suffix).lower().replace(" ", "")
        out.append(
            {
                "company": company + suffix,
                "website": f"https://{slug}.example.com",
                "industry": industry,
                "contact": contact,
                "title": title,
                "email": f"{contact.split()[0].lower()}@{slug}.example.com",
                "whyFit": "[Demo] Recently raised a round and is hiring its first sales team.",
                "source": "",
            }
        )
    return out
