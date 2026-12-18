"""Schedule only newly parsed revisions for the explicitly enabled owner."""

from uuid import uuid4

from django.conf import settings

from kairo.work.models import JobQueue
from kairo.work.services import enqueue_job

from .models import Communication

JOB_TYPE = "mailbox.interpret"


def enabled(owner):
    return getattr(settings, "SHADOW_OWNER", "") == str(owner.pk)


def queue(owner, box, source):
    # Called under the mailbox lock. A fresh ticket fences off pre-pause jobs.
    if not enabled(owner):
        return
    if box.automation_paused:
        source.shadow = {"state": "deferred"}
    else:
        ticket = uuid4().hex
        source.shadow = {"state": "pending", "ticket": ticket}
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
    Communication.objects.filter(mailbox=box, shadow__state="pending").update(
        shadow={"state": "deferred"}
    )


def resume_deferred(owner, box):
    if enabled(owner) and not box.automation_paused:
        for source in Communication.objects.filter(
            owner=owner,
            mailbox=box,
            state=Communication.State.READY,
            shadow__state="deferred",
        ).iterator():
            queue(owner, box, source)
