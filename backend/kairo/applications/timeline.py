"""Owner-serialized deterministic intake. Provider-specific extraction precedes common timeline projection."""

from datetime import timedelta

from django.db.models import F, Q
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import scoped
from kairo.mailbox.models import Communication

from .commitments import append, reconcile
from .detail_mail import read
from .models import Application, CommitmentRevision, MailEvent
from .rules import (
    FAMILY,
    OPPORTUNITIES,
    TERMINAL,
    Conflict,
    projected,
)

IDENTITY = "fake:timeline"
LIMIT = 25


def resolve(owner, event):
    """Bound retrieval by owner and mailbox, preserving corrected associations."""
    demo = event.source.mailbox.identity == IDENTITY
    scope = Q(company__iexact=event.company, role__iexact=event.role) | Q(
        events__company__iexact=event.company, events__role__iexact=event.role
    )
    if event.identifier:
        scope |= Q(company__iexact=event.company, events__identifier=event.identifier)

        scope |= Q(
            events__identifier=event.identifier, events__company__iexact=event.company
        )
    if event.source.thread_id:
        scope |= Q(events__source__thread_id=event.source.thread_id)
    candidates = (
        Application.objects.filter(
            owner=owner,
            demo=demo,
            merged_into=None,
        )
        .filter(
            Q(events__source__mailbox_id=event.source.mailbox_id)
            | (
                Q(events__isnull=True, manual_at__isnull=False)
                if demo
                else Q(events__isnull=True)
            )
        )
        .filter(scope)
        .distinct()
    )
    rows = list(candidates[: LIMIT + 1])
    if len(rows) > LIMIT:
        return None, "Too many candidates"
    strong = []
    supported = []
    conflicts = []
    closed = []
    for item in rows:
        history = item.events.filter(
            owner=owner, source__mailbox_id=event.source.mailbox_id
        )
        if history.exclude(
            revision=F("source__revision"), source__state="ready"
        ).exists():
            conflicts.append("Source evidence changed")
            continue
        exact = bool(
            event.identifier and history.filter(identifier=event.identifier).exists()
        )
        thread = bool(
            event.source.thread_id
            and history.filter(source__thread_id=event.source.thread_id).exists()
        )
        same = (item.company.casefold(), item.role.casefold()) == (
            event.company.casefold(),
            event.role.casefold(),
        )
        # A roleless interview can acquire a title from corroborating mail.
        # Require both the same conversation and the same recruiter.
        if (
            not demo
            and thread
            and not item.role
            and event.role
            and event.recruiter
            and item.company.casefold() == event.company.casefold()
            and not item.manual_at
            and item.stage == "Interview"
            and history.filter(
                source__thread_id=event.source.thread_id,
                recruiter__iexact=event.recruiter,
                stage="Interview",
                role="",
            ).exists()
            and not Application.objects.filter(
                owner=owner, demo=False, merged_into=None, company__iexact=event.company
            )
            .exclude(pk=item.pk)
            .exists()
        ):
            same = True
        if not same:
            if (
                exact
                or thread
                or history.filter(
                    company__iexact=event.company, role__iexact=event.role
                ).exists()
            ):
                return None, "Conflicting identity"
            continue
        if item.archived or item.stage == "Review" or not item.timeline_managed:
            conflicts.append("Archived or corrected application")
            continue
        if item.stage in TERMINAL and event.intent == "new_attempt" and not exact:
            closed.append(item)
            continue
        if (
            event.identifier
            and history.exclude(identifier__in=["", event.identifier]).exists()
        ):
            conflicts.append("Conflicting application IDs")
            continue
        if (
            event.requisition
            and history.exclude(requisition__in=["", event.requisition]).exists()
        ):
            conflicts.append("Conflicting requisitions")
            continue
        if exact:
            strong.append(item)
            continue
        recent = history.filter(
            effective__range=(
                event.effective - timedelta(days=120),
                event.effective + timedelta(days=120),
            )
        )
        recruiter = (
            event.recruiter
            and recent.filter(
                recruiter__iexact=event.recruiter, agency__iexact=event.agency
            ).exists()
        )
        if (
            thread and recent.filter(source__thread_id=event.source.thread_id).exists()
        ) or recruiter:
            supported.append(item)
    consequential = event.stage in TERMINAL or event.intent == "reopen"
    if len(strong) == 1 and event.intent != "new_attempt":
        return strong[0], ""
    if conflicts:
        return None, conflicts[0]
    if consequential:
        return None, "Outcome needs a unique application ID"
    if (
        event.intent == "new_attempt"
        and len(closed) == len(rows)
        and event.identifier
        and all(
            not item.events.filter(effective__gte=event.effective).exists()
            for item in closed
        )
    ):
        return None, ""
    if len(supported) == 1 and len(rows) == 1 and event.intent != "new_attempt":
        return supported[0], ""
    if rows or (event.stage in OPPORTUNITIES and event.stage != "New"):
        return None, "Insufficient or competing evidence"
    return None, ""


def record(item, stage, text):
    if stage in OPPORTUNITIES:
        item.opportunity = stage
        item.stage = ""
    else:
        if item.opportunity:
            item.opportunity = "Converted" if stage != "Review" else ""
        item.stage = stage
    item.version += 1
    item.history.append({"at": timezone.now().isoformat(), "text": text})
    item.save()


def apply_event(owner, event, *, suggested=None, allow_first_contact=False):
    partial = allow_first_contact and not event.role
    if (
        partial
        and Application.objects.filter(
            owner=owner, demo=False, company__iexact=event.company, merged_into=None
        ).exists()
    ):
        event.reason = event.reason or (
            "Confirm which role this interview concerns"
            if event.stage == "Interview"
            else "Confirm which role this message concerns"
        )
    if (
        not event.company
        or (not event.role and not partial)
        or event.company.casefold()
        in {"unknown", "undisclosed", "confidential", "our client"}
    ):
        event.reason = event.reason or "Incomplete identity"
    if event.reason:
        return
    item, event.reason = resolve(owner, event)
    if event.reason:
        return
    demo = event.source.mailbox.identity == IDENTITY
    if not demo and suggested and (not item or suggested != str(item.pk)):
        event.reason = "Matching evidence disagrees"
        return
    if not item:
        if (
            not demo
            and not allow_first_contact
            and event.stage not in {"Acknowledged", "Applied"}
        ):
            event.reason = "No confirmed application"
            return
        if event.stage == "Details":
            event.reason = "Update needs an existing application"
            return
        if event.intent == "reopen":
            event.reason = "Reopening needs a prior outcome"
            return
        item = Application(
            owner=owner,
            demo=demo,
            timeline_managed=True,
            company=event.company,
            role=event.role,
            version=0,
        )
        history = []
    else:
        if event.intent == "reopen" and item.stage not in TERMINAL:
            event.reason = "Reopening needs a prior outcome"
            return
        history = list(item.events.filter(owner=owner))
    try:
        stage = projected(item, [*history, event])
    except Conflict:
        event.reason = "Conflicting timeline"
        return
    if not demo and not item.role and event.role:
        item.role = event.role
    record(item, stage, f"Email · {event.stage}")
    event.application = item


@scoped()
def ingest(*, owner, source_id, revision, raw):
    User.objects.select_for_update().get(pk=owner.pk, is_active=True)
    source = (
        Communication.objects.select_for_update()
        .filter(
            owner=owner,
            pk=source_id,
            revision=revision,
            mailbox__owner=owner,
            mailbox__identity=IDENTITY,
            state=Communication.State.READY,
        )
        .first()
    )
    if not source:
        raise Conflict
    prior = (
        MailEvent.objects.filter(owner=owner, source=source).order_by("ordinal").first()
    )
    if prior:
        if prior.revision != revision:
            raise Conflict
        return prior
    events = []
    facts, details = read(raw, source.sent)
    for ordinal, fact in enumerate(facts):
        event = MailEvent(
            owner=owner,
            source=source,
            revision=revision,
            ordinal=ordinal,
            effective=fact.pop("effective", source.received_at),
            recorded=timezone.now(),
            family=FAMILY[fact["stage"]],
            **fact,
        )
        events.append(event)
    for event in sorted(events, key=lambda e: e.effective):
        if event.intent in {"calendar", "fulfillment"}:
            reply = event.intent == "fulfillment"
            matches = CommitmentRevision.objects.filter(
                owner=owner,
                kind="task" if reply else "appointment",
                identity__in=[d["key"] for d in details],
                event__source__mailbox=source.mailbox,
                event__application__isnull=False,
                event__application__archived=False,
                event__source__state="ready",
                event__revision=F("event__source__revision"),
            )
            if reply:
                matches = matches.filter(
                    event__source__thread_id=source.thread_id,
                    data__deliverable="confirmation",
                    effective__lte=source.received_at,
                ).exclude(event__source__thread_id="")
            pairs = set(matches.values_list("identity", "event__application_id"))
            targets = {pk for _, pk in pairs}
            if len(targets) == 1 and len(pairs) == len(details):
                item = Application.objects.get(pk=targets.pop(), owner=owner, demo=True)
                event.application = item
                event.company, event.role = item.company, item.role
                record(
                    item,
                    item.stage or item.opportunity,
                    "Sent confirmation" if reply else "Calendar update",
                )
            else:
                event.reason = (
                    "No unique confirmation request"
                    if reply
                    else "Calendar appointment needs an application"
                )
        else:
            apply_event(owner, event)
        event.save()
        for data in details:
            append(event.application, event, data)
        if event.application_id:
            reconcile(event.application)
    return events[0] if events else None
