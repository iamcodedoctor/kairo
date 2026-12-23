"""Phase 3 source-grounded facts and pure chronological rules."""

import re
from datetime import datetime

from kairo.intelligence.extraction import multiple_roles
from kairo.intelligence.ollama import fields, review_reason
from kairo.mailbox.parsing import normalize

TERMINAL = {"Rejected", "Hired", "Withdrawn", "Closed"}
OPPORTUNITIES = {"New", "Interested", "In Discussion", "Declined", "Opportunity closed"}
# Only explicit authored assertions are actionable. One assertion per line.
PHRASES = {
    "I accept the offer": ("Details", "sent"),
    "I confirm the requested action": ("Details", "sent"),
    "I propose a counteroffer": ("Negotiation", "sent"),
    "We amended the offer": ("Offer Received", ""),
    "We updated the arrangements": ("Details", ""),
    "I would like to discuss your profile": ("New", ""),
    "I am interested": ("Interested", "sent"),
    "I would like more information": ("In Discussion", "sent"),
    "I decline the opportunity": ("Declined", "sent"),
    "We closed recruitment": ("Opportunity closed", ""),
    "I submitted my application": ("Applied", "sent"),
    "We received your application": ("Acknowledged", ""),
    "Thank you for applying": ("Acknowledged", ""),
    "We received your new application": ("Acknowledged", "new_attempt"),
    "We shortlisted you": ("Shortlisted", ""),
    "Please complete the assessment": ("Assessment", ""),
    "The next phase is an assessment": ("Assessment", "primary"),
    "We invite you to interview": ("Interview", ""),
    "Your selection interview is confirmed": ("Interview", ""),
    "We reopened your application and invite you to interview": ("Interview", "reopen"),
    "We invite you to discuss hiring with HR": ("HR Discussion", ""),
    "We are negotiating employment terms": ("Negotiation", "primary"),
    "We offer you employment": ("Offer Received", ""),
    "We confirm your hiring": ("Hired", ""),
    "We rejected your application": ("Rejected", ""),
    "I withdraw my application": ("Withdrawn", "sent"),
    "We cancelled hiring": ("Closed", ""),
}
FAMILY = {
    "Review": "details",
    "Details": "details",
    "Applied": "candidacy",
    "Acknowledged": "candidacy",
    "Shortlisted": "screening",
    "Assessment": "assessment",
    "Interview": "interview",
    "HR Discussion": "hr",
    "Negotiation": "negotiation",
    "Offer Received": "offer",
    **dict.fromkeys(TERMINAL, "outcome"),
    **dict.fromkeys(OPPORTUNITIES, "outreach"),
}
PHRASE_LOOKUP = {key.casefold(): value for key, value in PHRASES.items()}
ASSERTION = re.compile(
    r"(?P<stage>" + "|".join(map(re.escape, PHRASES)) + r") for the "
    r"(?P<role>[\w +#-]{1,160}?) (?:role|position) at (?P<company>[\w &'-]{1,160}?)\."
    r"(?: +Application ID: *(?P<identifier>[A-Za-z0-9][A-Za-z0-9_-]{0,63})\.?)?"
    r"(?: +Requisition: *(?P<requisition>[A-Za-z0-9_-]{1,64})\.?)?"
    r"(?: +Agency: *(?P<agency>[\w &'-]{1,160})\.)?"
    r"(?: +Recruiter: *(?P<recruiter>[\w.+-]+@[\w.-]+\.[A-Za-z]{2,20})\.?)?"
    r"(?: +Effective: *(?P<effective>\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d))\.?)?",
    re.IGNORECASE,
)


class Conflict(Exception):
    """A material contradiction or stale command needs a new decision."""


# Common ATS notifications put the role and employer in the subject and
# the actual decision in a separate sentence. Require both to agree.
SUBJECT = re.compile(
    r"(?P<kind>Application received|Interview invitation|Application update) *[-\u2013:] *"
    r"(?P<role>[\w +#-]{1,160}?) at (?P<company>[\w &'-]{1,160})",
    re.IGNORECASE,
)
NOTICE = re.compile(
    r"(?:Hi [\w'-]+,\s+)?(?P<stage>We have received your application|"
    r"Thank you for your application|We would like to invite you to an interview|"
    r"We will not proceed with your application)\."
    r"(?:\s+Application (?:ID|number): *(?P<identifier>[A-Za-z0-9_-]{1,64})\.?)?"
    r"(?:\s+(?:Regards|Best regards),?\s+[^\n]{1,60})?",
    re.IGNORECASE,
)
NOTICE_STAGES = {
    "we have received your application": ("application received", "Acknowledged"),
    "thank you for your application": ("application received", "Acknowledged"),
    "we would like to invite you to an interview": (
        "interview invitation",
        "Interview",
    ),
    "we will not proceed with your application": ("application update", "Rejected"),
}


def notice(mail):
    subject = SUBJECT.fullmatch(mail.subject)
    body = NOTICE.fullmatch(mail.authored)
    if not subject or not body:
        return None
    expected, stage = NOTICE_STAGES[body["stage"].casefold()]
    reason = ""
    if (
        subject["kind"].casefold() != expected
        or multiple_roles({"subject": subject["role"]})
        or re.search(r"\b(and|or)\b", subject["role"], re.IGNORECASE)
    ):
        reason = "Conflicting subject or multiple roles"
    spans = {key: ["subject", *subject.span(key)] for key in ("role", "company")}
    spans.update(
        {key: ["body", *body.span(key)] for key in ("stage", "identifier") if body[key]}
    )
    return {
        "company": subject["company"].strip(),
        "role": subject["role"].strip(),
        "stage": stage,
        "identifier": body["identifier"] or "",
        "spans": spans,
        "reason": reason,
        "excerpt": mail.subject + "\n" + mail.authored,
    }


def extract(raw, sent=False):
    return extract_normalized(normalize(raw), sent)


def extract_normalized(mail, sent=False):
    if (
        mail.forwarded
        or mail.unsupported_attachment
        or mail.bulk_promotion
        or review_reason(fields(mail, sent)) in {"instructions", "forward"}
    ):
        return []
    if not sent and (fact := notice(mail)):
        return [fact]
    lines = [m for m in re.finditer(r"[^\r\n]+", mail.authored) if m.group().strip()]
    if not 1 <= len(lines) <= 20:
        return []
    facts = []
    for line in lines:
        text = line.group()
        if not sent and text == "We will not proceed with your application.":
            facts.append(
                {
                    "stage": "Rejected",
                    "reason": "Unclear candidacy",
                    "spans": {"stage": ["body", *line.span()]},
                    "excerpt": text,
                }
            )
            continue
        match = ASSERTION.fullmatch(text)
        if not match:
            # Refuse partial parses of emails with qualifying clauses.
            return []
        stage, intent = PHRASE_LOOKUP[match["stage"].casefold()]
        if sent != (intent == "sent"):
            return []
        spans = {
            k: ["body", line.start() + match.start(k), line.start() + match.end(k)]
            for k, v in match.groupdict().items()
            if v
        }
        values = {
            k: match[k] or ""
            for k in (
                "company",
                "role",
                "identifier",
                "agency",
                "recruiter",
                "requisition",
            )
        }
        if any(len(v) > 160 or v != v.strip() for v in values.values()):
            return []
        reason = ""
        if multiple_roles({"body": match["role"]}) or re.search(
            r"\b(and|or)\b", match["role"], re.IGNORECASE
        ):
            reason = "Several possible roles"
        if match["company"].casefold() in {
            "unknown",
            "undisclosed",
            "confidential",
            "our client",
        }:
            values["company"] = ""
            reason = "Unknown employer"
        if match["effective"]:
            try:
                values["effective"] = datetime.fromisoformat(match["effective"])
            except ValueError:
                reason = "Unclear effective time"
        facts.append(
            {
                **values,
                "stage": stage,
                "intent": intent,
                "reason": reason,
                "spans": spans,
                "excerpt": text,
            }
        )
    return facts


def transition(current, proposed, intent=""):
    if proposed in {"Details", "Review"}:
        return current
    if not current or current == proposed:
        return proposed
    if current in TERMINAL:
        return proposed if intent == "reopen" and proposed == "Interview" else None
    if current == "Review":
        return None
    if current in OPPORTUNITIES:
        if current in {"Declined", "Opportunity closed"}:
            return None
        if proposed in TERMINAL:
            return None
        if proposed == "New" or (
            proposed == "Interested" and current == "In Discussion"
        ):
            return current
        return proposed
    if proposed in OPPORTUNITIES:
        return current if proposed == "New" else None
    if proposed in TERMINAL or intent == "primary" or proposed == "Negotiation":
        return proposed
    # Later parallel tasks or acknowledgments do not replace a primary phase.
    advances = {
        "Applied": {
            "Acknowledged",
            "Shortlisted",
            "Assessment",
            "Interview",
            "HR Discussion",
            "Offer Received",
        },
        "Acknowledged": {
            "Shortlisted",
            "Assessment",
            "Interview",
            "HR Discussion",
            "Offer Received",
        },
        "Shortlisted": {"Assessment", "Interview", "HR Discussion", "Offer Received"},
        "Assessment": {"Interview", "HR Discussion", "Offer Received"},
        "Interview": {"HR Discussion", "Offer Received"},
        "HR Discussion": {"Offer Received"},
        "Negotiation": {"Offer Received"},
    }
    return proposed if proposed in advances.get(current, set()) else current


def projected(item, events):
    stage, at = item.manual_stage, item.manual_at
    prior = None
    for event in sorted(events, key=lambda e: (e.effective, e.ordinal)):
        if item.manual_at and event.effective <= item.manual_at:
            continue
        if event.stage in {"Details", "Review"}:
            continue
        if (
            at == event.effective
            and prior
            and prior.stage != event.stage
            and prior.source_id != event.source_id
        ):
            raise Conflict
        if (
            stage in TERMINAL
            and item.manual_stage == stage
            and event.intent == "reopen"
        ):
            raise Conflict
        # An edited claim cannot carry unrelated reopening or primary-phase authority.
        intent = event.intent
        if (intent == "reopen" and event.stage != "Interview") or (
            intent == "primary" and event.stage not in {"Assessment", "Negotiation"}
        ):
            intent = ""
        stage = transition(stage, event.stage, intent)
        if stage is None:
            raise Conflict
        at, prior = event.effective, event
    return stage or "Review"
