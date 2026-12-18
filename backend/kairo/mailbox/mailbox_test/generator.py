"""Local synthetic data generation. The model never sees real addresses or tokens."""

import json
import re
import secrets
from datetime import UTC, datetime

from kairo.intelligence.ollama import URL, local_client

MODEL = "gpt-oss:20b"
COUNTS = {
    "application": 15,
    "outreach": 10,
    "assessment": 10,
    "interview": 12,
    "rescheduled": 5,
    "cancelled": 3,
    "rejection": 8,
    "offer": 5,
    "follow_up": 5,
    "unrelated": 10,
    "ambiguous": 5,
    "mixed": 5,
    "rejection_after_interview": 7,
}
TOTAL = sum(COUNTS.values())
FIELDS = ("company", "role", "subject", "body")
SCHEMA = {
    "type": "object",
    "properties": {key: {"type": "string"} for key in FIELDS},
    "required": list(FIELDS),
    "additionalProperties": False,
}


def plan():
    sequence = [kind for kind, count in COUNTS.items() for _ in range(count)]
    secrets.SystemRandom().shuffle(sequence)
    return sequence


def generate(kind):
    style = secrets.choice(
        ["formal", "conversational", "terse", "friendly", "automated"]
    )
    industry = secrets.choice(
        [
            "robotics",
            "health tech",
            "payments",
            "logistics",
            "education",
            "retail",
            "energy",
            "gaming",
        ]
    )
    prompt = f"""Write one realistic fictional {style} email in English for a job seeker's inbox.
Scenario: {kind}. Industry: {industry}. Today is {datetime.now(UTC).date()}.
Invent a unique fictional company and a specific job title. Use a natural subject and a 35-100 word plain text body.
For application acknowledge receipt. For mixed give different outcomes for two roles.
For ambiguous be vague about the purpose. For unrelated write an ordinary non-hiring receipt or promotion.
For a scheduled event include time and time zone. No placeholders, URLs, contact details, addresses, HTML or tracking.
Do not mention test data, scenario names or classification. Return JSON only."""
    with local_client() as client:
        response = client.post(
            URL + "/chat",
            json={
                "model": MODEL,
                "stream": False,
                "think": "low",
                "format": SCHEMA,
                "options": {"temperature": 0.9, "num_ctx": 4096, "num_predict": 1200},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=(5, 180),
            allow_redirects=False,
        )
        response.raise_for_status()
        result = response.json()
    if result["done_reason"] != "stop":
        raise ValueError("Incomplete generation")
    mail = json.loads(result["message"]["content"])
    if not isinstance(mail, dict) or set(mail) != set(FIELDS):
        raise ValueError("Unexpected fields")
    for key, value in mail.items():
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > (2000 if key == "body" else 160)
        ):
            raise ValueError("Invalid text")
        if (key != "body" and not value.isprintable()) or re.search(
            r"(?i)@|https?[:/]|www\.|<[^>]+>|\[KAIRO-TEST|[\x00-\x08\x0b-\x1f]", value
        ):
            raise ValueError("Unsafe text")
    return mail
