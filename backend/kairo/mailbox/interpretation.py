"""Fence tracker writes to an explicitly enabled mailbox and activation period."""

from uuid import uuid4

from django.conf import settings
from django.db.models import F, Q, Value
from django.db.models.functions import JSONObject

from kairo.work.models import JobQueue
from kairo.work.services import enqueue_job

from .models import Communication

JOB_TYPE = "mailbox.interpret"


def enabled(owner):
    return getattr(settings, "SHADOW_OWNER", "") == str(owner.pk)


def available(owner):
    if getattr(settings, "SHADOW_OWNER", ""):
        return enabled(owner)
    return getattr(settings, "AUTO_WORKERS", False)


def automatic():
    return getattr(settings, "AUTO_WORKERS", False) and not getattr(
        settings, "SHADOW_OWNER", ""
    )


def trackable(ready):
    return (
        ready.filter(shadow__state="done")
        .exclude(shadow__has_key="tracking")
        .exclude(shadow__label__in=["unrelated", "candidate_reply", "outreach"])
    )


def queue(owner, box, source, *, include_earlier=False, requested=False):
    # Called under the mailbox lock. A fresh ticket fences off pre-pause jobs.
    epoch = box.tracking_since
    # The import boundary controls coverage. The activation timestamp fences writes.
    if automatic() and epoch and source.received_at >= box.start:
        include_earlier = True
    if not enabled(owner) and not (
        available(owner)
        and box.identity.startswith("google:")
        and (requested or (epoch and include_earlier))
    ):
        return
    tracking = (
        epoch.isoformat()
        if epoch and (include_earlier or source.received_at >= epoch)
        else None
    )
    if box.automation_paused:
        source.shadow = {"state": "deferred", "tracking": tracking}
    else:
        ticket = uuid4().hex
        source.shadow = {"state": "pending", "ticket": ticket, "tracking": tracking}
        enqueue_job(
            owner=owner,
            queue=JobQueue.INTERPRETATION,
            job_type=JOB_TYPE,
            generation=box.generation,
            work_key=f"{source.pk}:{source.revision}:{ticket}",
            payload={
                "mailbox": str(box.pk),
                "source": str(source.pk),
                "revision": source.revision,
                "ticket": ticket,
            },
        )
    source.save(update_fields=["shadow"])


def defer(box):
    pending = Communication.objects.filter(mailbox=box, shadow__state="pending")
    pending.filter(shadow__tracking__isnull=False).exclude(
        shadow__tracking=None
    ).update(shadow=JSONObject(state=Value("deferred"), tracking=F("shadow__tracking")))
    pending.update(shadow={"state": "deferred"})


def resume_deferred(owner, box):
    if available(owner) and not box.automation_paused:
        deferred = Communication.objects.filter(
            owner=owner,
            mailbox=box,
            state=Communication.State.READY,
            shadow__state="deferred",
        ).order_by("received_at", "pk")
        # Each committed batch wakes the scheduler. Release the mailbox lock
        # between batches so parsing and tracker writes can continue.
        if automatic():
            deferred = deferred[:25]
        for source in deferred.iterator():
            queue(
                owner,
                box,
                source,
                requested=True,
                include_earlier=bool(
                    box.tracking_since
                    and source.shadow.get("tracking") == box.tracking_since.isoformat()
                ),
            )


def catch_up(owner, box):
    """Drain the selected history and arrivals even with a pre-upgrade sync worker."""
    if not automatic() or not box.tracking_since or box.automation_paused:
        return
    ready = Communication.objects.filter(
        owner=owner,
        mailbox=box,
        state=Communication.State.READY,
        received_at__gte=box.start,
    )
    rows = ready.filter(
        Q(shadow__isnull=True) | Q(pk__in=trackable(ready).values("pk"))
    ).order_by("received_at", "pk")[:25]
    for row in rows:
        queue(owner, box, row)
