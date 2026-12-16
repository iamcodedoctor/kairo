import hashlib
import json
from datetime import timedelta

from django.db.models.functions import Now
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import scoped

from .models import CommandReceipt, JobQueue, Outbox
from .recovery import recover
from .services import JobConflictError, enqueue_job


@scoped()
def submit_test(*, owner, key, delay=0, scheduled=False):
    User.objects.select_for_update().get(pk=owner.pk, is_active=True)
    command = "scheduled.test" if scheduled else "maintenance.test"
    digest = hashlib.sha256(json.dumps({"delay": delay}).encode()).hexdigest()
    receipt = CommandReceipt.objects.filter(
        owner=owner, command=command, key=key
    ).first()
    if receipt:
        if receipt.digest != digest:
            raise JobConflictError
        return receipt.job, False
    job, _ = enqueue_job(
        owner=owner,
        queue=JobQueue.MAINTENANCE,
        job_type="maintenance.test",
        work_key=f"{command}:{key}",
        available_at=timezone.now() + timedelta(seconds=delay),
    )
    CommandReceipt.objects.create(
        owner=owner, command=command, key=key, digest=digest, job=job
    )
    return job, True


@scoped()
def deliver(*, owner):
    events = (
        Outbox.objects.select_for_update(skip_locked=True)
        .filter(owner=owner, delivered_at=None)
        .order_by("created_at")[:50]
    )
    for event in events:
        CommandReceipt.objects.filter(
            owner=owner, job_id=event.job_id, completed_at=None
        ).update(completed_at=Now())
        event.delivered_at = Now()
        event.save(update_fields=["delivered_at"])


def tick(owner, *, schedule_probe=False):
    recover(owner=owner)
    deliver(owner=owner)
    if schedule_probe:
        submit_test(
            owner=owner,
            key=str(int(timezone.now().timestamp()) // 3600),
            scheduled=True,
        )
