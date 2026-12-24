"""Convert bounded Gmail evidence into tracker events inside the worker transaction."""

import re
from email.utils import parseaddr

from django.utils import timezone

from kairo.intelligence.extraction import confirmed_notice
from kairo.intelligence.ollama import fields, review_reason

from .commitments import append, reconcile
from .models import MailEvent
from .rules import FAMILY, extract_normalized
from .schedules import calendar_entries, instant
from .timeline import apply_event

# A model label alone never proves a transition. Require authored wording too.
SIGNALS = {
    "application": (
        "Acknowledged",
        r"thank you for (?:applying|your application)|we (?:have |have successfully |successfully )?received your application|your application (?:has been|was) received",
    ),
    "interview": (
        "Interview",
        r"invite you (?:to|for) (?:an? |the )?(?:[\w-]+ ){0,3}interview|(?:schedule|confirm) (?:your |an? )(?:[\w-]+ ){0,3}interview|your interview (?:is|has been) (?:scheduled|confirmed)|advanced to the (?:next|final) (?:panel|interview)",
    ),
    "assessment": (
        "Assessment",
        r"(?:please |to )(?:complete|take) (?:the |our |your |an? )?(?:[\w-]+ ){0,2}(?:assessment|coding test)",
    ),
    "offer": (
        "Offer Received",
        r"we offer you (?:employment|the (?:position|role))|(?:pleased|delighted|excited|happy) to (?:offer you (?:the |a )?(?:position|role)|extend (?:to you |you )?(?:a |an )?(?:formal |job )?offer)",
    ),
    "rescheduled": (
        "Interview",
        r"interview (?:has been |was |is )?rescheduled|reschedule your interview|move your (?:technical )?interview",
    ),
    "rejection": (
        "Rejected",
        r"(?:will not|won.t) (?:be )?(?:proceed|mov(?:e|ing) forward)|decided to (?:pursue|move forward with) other candidates|rejected your application",
    ),
}
BLOCK = re.compile(
    r"\b(?:if|might|may|possibly|not|never|unable|cancel\w*|withdraw\w*|unfortunately|regret|other candidates|rejected|declined|rescinded|on hold|no longer|unsuccessful|instead|however)\b",
    re.IGNORECASE,
)
APP_ID = re.compile(
    r"\bApplication (?:ID|number)\s*[:#]\s*([\w-]{1,64})\b", re.IGNORECASE
)
TIME = re.compile(r"\b(\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?:Z|[+-]\d\d:\d\d| UTC))\b")
PAY = re.compile(
    r"\bannual base salary (?:of |is |: ?)?(USD|GBP|EUR|INR) ([\d,]+)(?![\d,-]|\.\d)",
    re.IGNORECASE,
)


def entity(mail, prediction, key):
    span = prediction.get("spans", {}).get(key)
    if not span:
        return ""
    part, start, end = span
    text = {"body": mail.authored, "subject": mail.subject}[part]
    value = text[start:end].strip()
    if not 1 <= len(value) <= 160 or not re.fullmatch(r"[\w .+#&'\u2019()-]+", value):
        return ""
    if value.casefold() in {
        "unknown",
        "our company",
        "our team",
        "the company",
        "this position",
        "n/a",
    }:
        return ""
    return value


def details(mail, stage, source, label):
    if stage == "Offer Received":
        result = {
            "kind": "terms",
            "key": "receipt",
            "title": "Offer received",
            "status": "Offer",
        }
        pay = PAY.findall(mail.authored)
        if len(pay) == 1 and not re.search(
            r"\d\s*(?:-|to|\u2013)\s*(?:USD|GBP|EUR|INR|\d)",
            mail.authored,
            re.IGNORECASE,
        ):
            currency, amount = pay[0]
            if re.fullmatch(r"\d{1,3}(?:,\d{3})*|\d{1,15}", amount):
                result.update(
                    key="Offer-base",
                    component="base",
                    currency=currency.upper(),
                    low=amount.replace(",", ""),
                    period="year",
                )
        return [result]
    if stage not in {"Interview", "Assessment"}:
        return []
    if mail.calendar and stage == "Interview":
        appointments = calendar_entries(mail.calendar)
        if len(appointments) != 1 or appointments[0]["status"] == "Canceled":
            raise ValueError
        return appointments
    times = TIME.findall(mail.authored)
    if len(times) > 1 or label == "rescheduled":
        raise ValueError
    if not times:
        return []
    start = times[0].replace(" UTC", "Z")
    if instant(start)[1]:
        raise ValueError
    if stage == "Assessment":
        if not re.search(
            r"\b(?:by|deadline:?)\s+" + re.escape(times[0]),
            mail.authored,
            re.IGNORECASE,
        ):
            return []
        return [
            {
                "kind": "task",
                "key": str(source.pk),
                "title": "Complete assessment",
                "status": "Outstanding",
                "start": start,
            }
        ]
    return [
        {
            "kind": "appointment",
            "key": str(source.pk),
            "title": "Interview",
            "start": start,
            "status": "Confirmed"
            if re.search(r"\bconfirmed\b", mail.authored, re.IGNORECASE)
            else "Tentative",
        }
    ]


def track(owner, source, mail, prediction, sent, *, recheck=False):
    """Caller holds the current mailbox, owner and interpretation ticket locks."""
    if (
        not source.mailbox.identity.startswith("google:")
        or source.owner_id != owner.pk
        or source.mailbox.owner_id != owner.pk
    ):
        raise ValueError("Invalid tracker source")
    if sent or prediction["label"] in {"unrelated", "candidate_reply", "outreach"}:
        return "Ignored"
    prior = MailEvent.objects.filter(owner=owner, source=source).first()
    if prior and not (
        recheck
        and prior.version == 1
        and not prior.dismissed
        and not prior.application_id
        and prior.stage == "Review"
        and prior.revision == source.revision
        and prediction.get("method") == "confirmed_notice"
    ):
        return (
            "Already recorded"
            if prior.revision == source.revision
            else "Source changed"
        )
    label = prediction["label"]
    stage, pattern = SIGNALS.get(label, ("Review", None))
    company, role = (entity(mail, prediction, k) for k in ("company", "role"))
    sender = parseaddr(mail.author)[1].casefold()
    reason = ""
    spans = dict(prediction.get("spans", {}))
    notice = (
        confirmed_notice(mail)
        if prediction.get("method") == "confirmed_notice"
        else None
    )
    exact = extract_normalized(mail)
    # A screening receipt already cross-checks both names ignoring whitespace.
    # Preserve its subject spelling and coordinates for single-line bodies too.
    if (
        not (notice and label == "application" and notice["spans"] == spans)
        and len(exact) == 1
        and exact[0]["stage"] == stage
        and not exact[0].get("reason")
    ):
        fact = exact[0]
        if (company and company.casefold() != fact["company"].casefold()) or (
            role and role.casefold() != fact["role"].casefold()
        ):
            reason = "Conflicting extracted identity"
        company, role = fact["company"], fact["role"]
        spans = fact["spans"]
    signal = (
        re.search(r"\b(?:" + pattern + r")\b", mail.authored, re.IGNORECASE)
        if pattern
        else None
    )
    if notice and notice["label"] == label and notice["spans"] == spans:
        spans["stage"] = spans["evidence"]
    else:
        notice = None
    ids = set(APP_ID.findall(mail.authored + "\n" + mail.subject))
    identifier = next(iter(ids)) if len(ids) == 1 else ""
    if (
        label == "review"
        or mail.forwarded
        or mail.bulk_promotion
        or review_reason(fields(mail, False))
    ):
        reason = "Ambiguous or unsupported message"
    elif (
        (not signal and not notice)
        or len(ids) > 1
        or len(exact) > 1
        or (not notice and BLOCK.search(mail.subject + " " + mail.authored))
        or (
            label == "offer"
            and re.search(
                r"\b(?:interview|assessment|proposed|potential|subject to approval)\b",
                mail.authored,
                re.IGNORECASE,
            )
        )
        or stage == "Rejected"
    ):
        reason = "Verify the proposed change"
    elif not sender or len(sender) > 160 or "@" not in sender:
        reason = "Sender unclear"
    elif (
        not notice
        and label == "application"
        and re.search(
            r"\b(?:interview|offer|assessment|shortlisted)\b",
            mail.authored,
            re.IGNORECASE,
        )
    ):
        reason = "Multiple possible stages"
    if signal and not notice:
        spans["stage"] = ["body", *signal.span()]
    # A same-sender, same-thread follow-up can omit the job title. Never
    # inherit identity from a different mailbox or from an unassigned event.
    if (
        not reason
        and source.thread_id
        and stage != "Acknowledged"
        and (not company or not role)
    ):
        previous = (
            MailEvent.objects.filter(
                owner=owner,
                source__mailbox=source.mailbox,
                source__thread_id=source.thread_id,
                source__state="ready",
                recruiter=sender,
                application__isnull=False,
            )
            .values_list("application_id", "application__company", "application__role")
            .distinct()[:2]
        )
        if len(previous) == 1 and stage != "Offer Received":
            _, employer, title = previous[0]
            company = company or employer
            role = role or title
    event = MailEvent(
        owner=owner,
        source=source,
        revision=source.revision,
        effective=source.received_at,
        recorded=timezone.now(),
        company=company,
        role=role,
        identifier=identifier,
        stage=stage,
        family="screening" if notice and label == "application" else FAMILY[stage],
        reason=reason,
        spans=spans,
        recruiter=sender[:160],
    )
    try:
        extras = [] if reason else details(mail, stage, source, label)
    except ValueError:
        event.reason = "Verify schedule or revision"
        extras = []
    target = prediction.get("link", {}).get("target") or ""
    suggested = target[4:] if target.startswith("job/") else None
    if target.startswith("mail/"):
        suggested = (
            MailEvent.objects.filter(
                owner=owner,
                source__mailbox=source.mailbox,
                source_id=target[5:],
                application__isnull=False,
            )
            .values_list("application_id", flat=True)
            .first()
        )
    apply_event(
        owner,
        event,
        # The first message in the import window may already be a later stage.
        allow_first_contact=label in {"application", "interview", "assessment"}
        and not event.reason,
        suggested=str(suggested) if suggested else None,
    )
    if prior:
        # Only replace a pristine unresolved event after a successful recheck.
        if not event.application_id:
            return "Review"
        event.pk = prior.pk
        event.version = prior.version + 1
        event.save(force_update=True)
    else:
        event.save()
    for data in extras:
        append(event.application, event, data)
    if event.application_id:
        reconcile(event.application)
    return "Recorded" if event.application_id else "Review"
