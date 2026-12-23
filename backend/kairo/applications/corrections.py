"""Preview and commit the same evidence plan under the intake owner lock."""

from uuid import uuid4

from kairo.accounts.models import User
from kairo.accounts.scope import scoped
from kairo.mailbox.models import Communication

from .commitments import reconcile, rows_for
from .models import STAGES, Application, CommitmentRevision, Correction, MailEvent
from .rules import FAMILY, Conflict, projected
from .timeline import IDENTITY, record


def prior_batch(owner, event):
    last = event.corrections.filter(owner=owner, version=event.version).first()
    if not last or last.action == "undo":
        raise Conflict
    group = (
        Correction.objects.filter(owner=owner, batch=last.batch)
        if last.batch
        else [last]
    )
    return {row.event_id: row for row in group}


def check_merge(left, right):
    # A merge may not silently discard a manual assertion or distinct attempt.
    if any(
        getattr(left, k).casefold() != getattr(right, k).casefold()
        for k in ("company", "role")
    ):
        raise Conflict
    if left.notes or left.applied or left.manual_stage or left.archived:
        raise Conflict
    for field in ("identifier", "requisition"):
        values = MailEvent.objects.filter(
            owner=left.owner, application__in=[left, right]
        ).values_list(field, flat=True)
        if len(set(values) - {""}) > 1:
            raise Conflict


@scoped()
def correct(
    *,
    owner,
    event_id,
    version,
    action,
    target=None,
    versions=None,
    stage=None,
    selected=(),
):
    User.objects.select_for_update().get(pk=owner.pk, is_active=True)
    query = MailEvent.objects.filter(
        owner=owner, source__owner=owner, source__mailbox__owner=owner
    ).select_related("source")
    event = query.filter(pk=event_id, version=version).first()
    if not event:
        raise Conflict
    mailbox = event.source.mailbox
    demo = mailbox.identity == IDENTITY
    if not demo and not mailbox.identity.startswith("google:"):
        raise Conflict
    query = query.filter(source__mailbox=mailbox)
    old = event.application_id
    reason = ""
    dismissed = False
    before = {}
    moving = [event]
    new = None
    if action == "undo":
        before = prior_batch(owner, event)
        moving = list(query.filter(pk__in=before))
        if len(moving) != len(before) or any(
            e.version != before[e.pk].version or e.application_id != old for e in moving
        ):
            raise Conflict
        target = before[event.pk].previous_id
    elif action in {"assign", "approve", "edit", "merge"}:
        if not target or event.dismissed:
            raise Conflict
        if action == "edit":
            if stage not in STAGES:
                raise Conflict
        elif old == target:
            raise Conflict
        if action == "merge":
            if not old:
                raise Conflict
            moving = list(query.filter(application_id=old))
    elif action in {"split", "create"}:
        if event.dismissed or (action == "split") != bool(old):
            raise Conflict
        if not event.company or not event.role:
            raise Conflict
        if old:
            ids = {event.pk, *selected}
            moving = list(query.filter(application_id=old, pk__in=ids))
            if (
                len(moving) != len(ids)
                or not query.filter(application_id=old).exclude(pk__in=ids).exists()
            ):
                raise Conflict
        new = Application(
            owner=owner,
            demo=demo,
            timeline_managed=True,
            company=event.company,
            role=event.role,
            version=0,
        )
        target = new.pk
    elif action in {"dismiss", "reject", "unlink"}:
        if (action == "unlink") != bool(old) or event.dismissed:
            raise Conflict
        target = None
        dismissed = action != "unlink"
        reason = {
            "dismiss": "Dismissed",
            "reject": "Rejected proposal",
            "unlink": "Unlinked",
        }[action]
    else:
        raise Conflict

    # Keep all revisions of a commitment together when its evidence moves.
    if old and target != old and action != "merge":
        rows = CommitmentRevision.objects.filter(
            owner=owner, event__application_id=old
        ).values_list("event_id", "kind", "identity")
        links = list(rows)
        members = {e.pk for e in moving}
        while True:
            keys = {(k, i) for pk, k, i in links if pk in members}
            expanded = members | {pk for pk, k, i in links if (k, i) in keys}
            if expanded == members:
                break
            if before:
                raise Conflict
            members = expanded
        if (
            action == "split"
            and not query.filter(application_id=old).exclude(pk__in=members).exists()
        ):
            raise Conflict
        moving = list(query.filter(pk__in=members))
    if any(
        e.source.revision != e.revision or e.source.state != Communication.State.READY
        for e in moving
    ):
        raise Conflict
    ids = {key for key in (old, target) if key and (not new or key != new.pk)}
    items = Application.objects.filter(owner=owner, demo=demo, pk__in=ids).in_bulk()
    for item in items.values():
        if item.events.exclude(source__mailbox=mailbox).exists():
            raise Conflict
        if not item.timeline_managed:
            if demo or action not in {"approve", "assign", "edit"}:
                raise Conflict
            item.manual_stage = item.stage
            item.manual_at = item.updated
            item.timeline_managed = True
    current = {str(k): item.version for k, item in items.items()}
    if len(items) != len(ids) or (versions is not None and current != versions):
        raise Conflict
    if new:
        items[new.pk] = new
    if old and items[old].merged_into_id:
        raise Conflict
    if action == "merge":
        check_merge(items[old], items[target])
        items[old].merged_into_id = target
    if before and before[event.pk].action == "merge":
        if items[target].merged_into_id != old:
            raise Conflict
        items[target].merged_into_id = None
    if target and (items[target].archived or items[target].merged_into_id):
        raise Conflict

    batch = uuid4()
    audit = []
    for e in moving:
        audit.append(
            Correction(
                owner=owner,
                event=e,
                version=e.version + 1,
                action=action,
                batch=batch,
                previous_id=old,
                destination_id=target,
                previous_reason=e.reason,
                previous_dismissed=e.dismissed,
                previous_stage=e.stage,
            )
        )
        if before:
            previous = before[e.pk]
            reason, dismissed = previous.previous_reason, previous.previous_dismissed
            e.stage = previous.previous_stage or e.stage
        elif action == "edit":
            e.stage = stage
        e.family = FAMILY[e.stage]
        e.application_id = target
        e.reason = reason
        e.dismissed = dismissed
        e.version += 1
    changes = []
    affected = CommitmentRevision.objects.filter(owner=owner, event__in=moving)
    if action == "merge":
        if Application.objects.filter(owner=owner, merged_into_id=old).exists():
            raise Conflict
        affected = rows_for(items[old])
    for kind, title in affected.values_list("kind", "data__title").distinct():
        changes.append(f"{kind.capitalize()} · {title} · Recheck reminders")
    for key, item in items.items():
        events = (
            []
            if item is new
            else list(
                item.events.filter(owner=owner).exclude(pk__in=[e.pk for e in moving])
            )
        )
        if key == target:
            events.extend(moving)
        if key == old and before and before[event.pk].action in {"split", "create"}:
            if not events and item.version == 1:
                item.merged_into_id = target
                item.archived = target is None
            elif events:
                changes.append("Later evidence stays with its current record.")
        result = projected(item, events)
        after = (
            "Merged" if item.merged_into_id else "Archived" if item.archived else result
        )
        changes.append(
            f"{item.company} · {item.role} ({len(events)} emails) · {item.stage or item.opportunity or 'New record'} → {after}"
        )
        if versions is not None:
            record(
                item, result, f"{action.capitalize()} · {len(moving)} evidence item(s)"
            )
    if not changes:
        changes.append(reason or "Return this message to review")
    if versions is not None:
        Correction.objects.bulk_create(audit)
        MailEvent.objects.bulk_update(
            moving, ["application", "reason", "dismissed", "version", "stage", "family"]
        )
        for item in items.values():
            reconcile(item)
    return {"versions": current, "changes": changes}
