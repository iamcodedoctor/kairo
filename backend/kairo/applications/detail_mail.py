"""Bounded deterministic commitment grammar for the synthetic mailbox."""

import re
from dataclasses import replace

from kairo.intelligence.ollama import fields, review_reason
from kairo.mailbox.parsing import normalize

from .rules import extract_normalized
from .schedules import calendar_entries

# One attributable request per line, with explicit continuity metadata.
TASK = re.compile(
    r"(?P<verb>Please|Please again|Revised deadline to) (?P<what>confirm availability|submit [\w -]{1,80}|complete [\w -]{1,80}|reply) \[(?P<key>[\w-]{1,60})\](?: by (?P<start>[^ ;]{1,40})(?: (?P<zone>[\w/+_-]{1,64}))?)?(?P<continuing> even after closure)?\."
)
CONFIRM = re.compile(r"I confirm my availability \[(?P<key>[\w-]{1,60})\]\.")
SLOTS = re.compile(r"Proposed times \[(?P<key>[\w-]{1,60})\]: (?P<slots>[^;]{1,300})")
TERMS = re.compile(
    r"(?P<label>Expectation|Budget|Offer|Counteroffer|Agreed terms|Amended offer) (?P<component>base|bonus|equity|variable|CTC): (?P<currency>[A-Z]{3}) (?P<low>\d{1,15}(?:\.\d\d?)?)(?:-(?P<high>\d{1,15}(?:\.\d\d?)?))?(?: per (?P<period>year|month|hour))?(?:; (?P<conditions>[^\n]{1,300}))?"
)
PREFIX = (
    "Please ",
    "Revised deadline to ",
    "I confirm my availability [",
    "Proposed times [",
    "Expectation ",
    "Budget ",
    "Offer ",
    "Counteroffer ",
    "Agreed terms ",
    "Amended offer ",
)


def parse_line(text, sent, author):
    if not sent and (m := TASK.fullmatch(text)):
        return {
            "kind": "task",
            "key": m["key"],
            "title": m["what"],
            "requester": author[:160],
            "status": "Outstanding",
            "start": m["start"] or "",
            "zone": m["zone"] or "",
            "deliverable": "confirmation"
            if m["what"] == "confirm availability"
            else "other",
            "renew": m["verb"] == "Please again",
            "continuing": bool(m["continuing"]),
        }
    if sent and (m := CONFIRM.fullmatch(text)):
        return {
            "kind": "task",
            "key": m["key"],
            "title": "Confirm availability",
            "status": "Completed",
            "fulfills": True,
        }
    if not sent and (m := SLOTS.fullmatch(text)):
        slots = m["slots"].split(" or ")
        if 2 <= len(slots) <= 6:
            return {
                "kind": "appointment",
                "key": m["key"],
                "title": "Interview options",
                "status": "Tentative",
                "alternatives": slots,
            }
    if (m := TERMS.fullmatch(text)) and sent == (
        m["label"] in {"Expectation", "Counteroffer"}
    ):
        from decimal import Decimal

        if m["high"] and Decimal(m["high"]) < Decimal(m["low"]):
            raise ValueError
        label = m["label"].removeprefix("Amended ").capitalize()
        return {
            "kind": "terms",
            "title": label,
            "key": label + "-" + m["component"],
            "status": label,
            "amend": m["label"] == "Amended offer",
            "requester": author[:160],
            **{
                key: m[key] or ""
                for key in (
                    "currency",
                    "low",
                    "high",
                    "period",
                    "component",
                    "conditions",
                )
            },
        }
    return None


def read(raw, sent):
    mail = normalize(raw)
    if (
        mail.forwarded
        or mail.bulk_promotion
        or review_reason(fields(mail, sent)) in {"instructions", "forward"}
    ):
        return [], []
    if mail.unsupported_attachment:
        if not sent and re.search(
            r"\boffer\b", mail.subject + " " + mail.authored, re.IGNORECASE
        ):
            return [
                {
                    "stage": "Review",
                    "reason": "Offer attachment unsupported. Check the original message.",
                    "excerpt": mail.authored[:300],
                }
            ], []
        return [], []
    details = []
    primary = []
    try:
        if mail.calendar and not sent:
            details = calendar_entries(mail.calendar)
        for line in mail.authored.splitlines():
            if len(details) >= 20:
                raise ValueError
            value = (
                parse_line(line, sent, mail.author) if line.startswith(PREFIX) else None
            )
            if value:
                details.append({**value, "wording": line})
                primary.append(" " * len(line))
            else:
                primary.append(line)
    except ValueError:
        return [
            {
                "stage": "Review",
                "reason": "Unsupported or conflicting schedule or terms",
                "excerpt": mail.authored[:300],
            }
        ], []
    # Mask recognized details in place to preserve offsets in the authored source.
    facts = extract_normalized(
        replace(mail, authored="\n".join(primary).rstrip()), sent
    )
    if (
        sent
        and details
        and not facts
        and not any(line.strip() for line in primary)
        and all(d.get("fulfills") for d in details)
    ):
        facts = [
            {
                "stage": "Details",
                "intent": "fulfillment",
                "excerpt": mail.authored[:500],
            }
        ]
    if (
        details
        and not facts
        and not sent
        and not mail.authored.strip()
        and mail.calendar
    ):
        facts = [
            {"stage": "Details", "intent": "calendar", "excerpt": "Calendar update"}
        ]
    if details and len(facts) != 1:
        return [
            {
                "stage": "Review",
                "reason": "Unclear commitment association",
                "excerpt": mail.authored[:300],
            }
        ], []
    if facts and sent and mail.authored.startswith("I accept the offer for the "):
        details.append(
            {
                "kind": "terms",
                "key": "acceptance",
                "title": "Offer accepted",
                "status": "Accepted",
                "requester": mail.author[:160],
            }
        )
    if (
        facts
        and not sent
        and facts[0]["stage"] == "Offer Received"
        and not any(d["kind"] == "terms" for d in details)
    ):
        details.append(
            {
                "kind": "terms",
                "key": "receipt",
                "title": "Offer received",
                "status": "Offer",
            }
        )
    if facts and details:
        facts[0]["excerpt"] = mail.authored[:2000]
    return facts, details
