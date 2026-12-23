"""Project owner-scoped facts without overwriting older evidence."""

from collections import defaultdict
from datetime import datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from .models import CommitmentRevision, MailEvent, ReminderIntent
from .rules import TERMINAL
from .schedules import instant, region, safe_link


def rows_for(item):
    return (
        CommitmentRevision.objects.filter(owner_id=item.owner_id)
        .filter(
            Q(event__application=item)
            | Q(application=item)
            | Q(application__merged_into=item)
        )
        .select_related("event__source")
        .order_by("effective", "pk")
    )


def append(item, event, data, *, manual=False, now=None):
    return CommitmentRevision.objects.create(
        owner_id=event.owner_id if event else item.owner_id,
        application=None if event else item,
        event=event,
        kind=data["kind"],
        identity=data["key"],
        manual=manual,
        effective=(now or timezone.now()) if manual else event.effective,
        data=data,
    )


def choose(rows):
    """Chronology orders claims. A calendar sequence overrides transport order."""
    active = rows[0]
    conflict = ""
    for row in rows[1:]:
        a, b = active.data, row.data
        if row.manual:
            active, conflict = row, ""
            continue
        if row.kind == "appointment" and "sequence" in b and "sequence" in a:
            if b["sequence"] < a["sequence"]:
                continue
            if b["sequence"] == a["sequence"]:
                if b != a and not active.manual:
                    conflict = "Conflicting calendar revisions"
                continue
        elif active.effective == row.effective and a != b:
            conflict = "Conflicting simultaneous updates"
            continue
        elif row.kind == "task":
            if (
                not b.get("fulfills")
                and not active.manual
                and not a.get("fulfills")
                and (
                    a["title"] != b["title"] or a.get("requester") != b.get("requester")
                )
            ):
                conflict = "Different requests share a task reference"
                continue
            if a["status"] in {"Dismissed", "Completed", "Canceled"} and not b.get(
                "renew"
            ):
                continue
            if b.get("fulfills") and (
                a.get("deliverable") != "confirmation" or a["status"] != "Outstanding"
            ):
                continue
        elif row.kind == "terms" and a != b and not b.get("amend"):
            conflict = "Competing terms need review"
            continue
        active, conflict = row, ""
    return active, conflict


def projection(item, now=None, *, revisions=None, outcomes=None):
    now = now or timezone.now()
    if item.merged_into_id:
        return []
    groups = defaultdict(list)
    for r in rows_for(item) if revisions is None else revisions:
        groups[r.kind, r.identity].append(r)
    if not groups:
        return []
    terminal = list(
        item.events.filter(stage__in=TERMINAL).values_list("effective", flat=True)
        if outcomes is None
        else outcomes
    )
    terminal.extend(
        datetime.fromisoformat(h["at"]) for h in item.history if h.get("terminal")
    )
    cutoff = max(terminal, default=None)
    result = []
    for (kind, key), rows in groups.items():
        current, issue = choose(rows)
        data = current.data.copy()
        status = data["status"]
        if current.event and (
            current.event.source.state != "ready"
            or current.event.source.revision != current.event.revision
        ):
            issue = "Original evidence unavailable"
        if data.get("fulfills"):
            original = next(
                (
                    r
                    for r in reversed(rows)
                    if r.effective <= current.effective and not r.data.get("fulfills")
                ),
                None,
            )
            if original and original.data.get("deliverable") == "confirmation":
                data = {**original.data, "status": "Completed"}
            else:
                issue = "No matching confirmation request"
        if (
            kind == "terms"
            and status == "Accepted"
            and not current.manual
            and not any(
                prior.data["status"] == "Offer" and prior.effective <= current.effective
                for (category, _), history in groups.items()
                if category == "terms"
                for prior in history
            )
        ):
            issue = issue or "No earlier offer found"
        start, problem = instant(data.get("start"), data.get("zone", ""))
        issue = issue or problem or data.get("issue", "")
        end, problem = instant(
            data.get("end"), data.get("end_zone") or data.get("zone", "")
        )
        issue = issue or problem
        exact = start if isinstance(start, datetime) else None
        if end and (not exact or not isinstance(end, datetime) or end <= exact):
            issue = "Invalid end time"
        if data.get("link") and not safe_link(data["link"]):
            issue = "Unsupported meeting link"
            data["link"] = ""
        if kind == "appointment" and status in {"Confirmed", "Tentative"}:
            if not exact and not data.get("alternatives"):
                issue = issue or "Appointment time unknown"
            if exact and not issue and (end or exact) <= now:
                status = "Elapsed"
        elif (
            kind == "task"
            and status == "Outstanding"
            and start
            and not issue
            and (
                (exact and exact < now)
                or (not exact and start < now.astimezone(region(data["zone"])).date())
            )
        ):
            status = "Overdue"
        closed = item.stage in TERMINAL or (cutoff and current.effective <= cutoff)
        if (
            closed
            and not data.get("continuing")
            and status in {"Outstanding", "Overdue", "Confirmed", "Tentative"}
        ):
            status = "Canceled"
        if (
            status in {"Completed", "Canceled", "Dismissed"}
            and not current.data.get("fulfills")
            and not conflict_required(issue)
        ):
            issue = ""
        if issue:
            status = "Review"
        result.append(
            {
                "revision": current,
                "data": data,
                "status": status,
                "issue": issue,
                "instant": exact,
                "history": rows,
                "key": key,
                "kind": kind,
            }
        )
    return result


def conflict_required(issue):
    return issue in {
        "Conflicting calendar revisions",
        "Conflicting simultaneous updates",
        "Original evidence unavailable",
        "Different requests share a task reference",
    }


def reconcile(item, now=None):
    """Replace eligibility atomically. Never dispatch here or revive a past offset."""
    now = now or timezone.now()
    intents = ReminderIntent.objects.filter(
        owner_id=item.owner_id, application=item, active=True
    )
    live = []
    if not item.archived and not item.merged_into_id and item.stage != "Review":
        for entry in projection(item, now):
            if (
                entry["status"] not in {"Confirmed", "Outstanding"}
                or not entry["instant"]
                or entry["instant"] <= now
            ):
                continue
            offsets = (24, 1) if entry["kind"] == "appointment" else (24, 2)
            future = [(h, entry["instant"] - timedelta(hours=h)) for h in offsets]
            # Collapse already crossed offsets into one useful current intent.
            missed = [pair for pair in future if pair[1] <= now]
            for hours, due in future:
                if due <= now and (hours, due) != missed[-1]:
                    continue
                rev = entry["revision"]
                intent, _ = ReminderIntent.objects.get_or_create(
                    owner_id=item.owner_id,
                    revision=rev,
                    offset_hours=hours,
                    defaults={"application": item, "due": max(now, due)},
                )
                if intent.application_id != item.pk or not intent.active:
                    intent.application = item
                    intent.active = True
                    intent.due = max(now, due)
                    intent.save()
                live.append(intent.pk)
    intents.exclude(pk__in=live).update(active=False)


def eligible(item, entries, now):
    """Recheck live facts against the clock before returning a reminder plan."""
    if item.archived or item.merged_into_id or item.stage == "Review":
        return {}
    current = {
        e["revision"].pk
        for e in entries
        if e["status"] in {"Outstanding", "Confirmed"}
        and e["instant"]
        and e["instant"] > now
    }
    result = defaultdict(list)
    for intent in ReminderIntent.objects.filter(
        owner_id=item.owner_id, application=item, active=True, revision_id__in=current
    ).order_by("due"):
        times = result[intent.revision_id]
        if intent.due <= now and times:
            times.clear()
        times.append(intent.due)
    return result


def summaries(owner, items, now):
    """One bulk read of evidence and terminal outcomes for the application list."""
    grouped = defaultdict(list)
    outcomes = defaultdict(list)
    for revision in (
        CommitmentRevision.objects.filter(owner=owner)
        .select_related("event__source", "application")
        .order_by("effective", "pk")
    ):
        key = (
            revision.event.application_id
            if revision.event
            else revision.application.merged_into_id or revision.application_id
        )
        if key in items and not items[key].archived:
            grouped[key].append(revision)
    if not grouped:
        return []
    for pk, at in MailEvent.objects.filter(owner=owner, stage__in=TERMINAL).values_list(
        "application_id", "effective"
    ):
        outcomes[pk].append(at)
    results = []
    for key, rows in grouped.items():
        for entry in projection(
            items[key], now, revisions=rows, outcomes=outcomes[key]
        ):
            if entry["status"] in {
                "Review",
                "Outstanding",
                "Overdue",
                "Confirmed",
                "Tentative",
            }:
                results.append(
                    {
                        "application": key,
                        "title": entry["data"]["title"],
                        "status": entry["status"],
                        "issue": entry["issue"],
                        "instant": entry["instant"],
                    }
                )
    return results
