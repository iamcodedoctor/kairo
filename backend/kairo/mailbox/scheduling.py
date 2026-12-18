from django.utils import timezone

from kairo.accounts.scope import scoped
from kairo.work.models import Job, JobQueue, JobStatus
from kairo.work.services import enqueue_job

from .interpretation import resume_deferred
from .models import Mailbox
from .sync import lock, needs_sync


@scoped()
def schedule(*, owner, force=False):
    box = Mailbox.objects.filter(owner=owner, state=Mailbox.State.ACTIVE).first()
    if not box:
        return None
    box = lock(owner, box)
    resume_deferred(owner, box)
    if force:
        box.dirty += 1
        box.save()
    now = timezone.now()
    if not needs_sync(box, now):
        return None
    existing = Job.objects.filter(
        owner=owner,
        job_type="mailbox.sync",
        generation=box.generation,
        payload__mailbox=str(box.pk),
        status__in=[JobStatus.PENDING, JobStatus.RUNNING],
    ).first()
    if existing:
        return existing
    return enqueue_job(
        owner=owner,
        queue=JobQueue.SYNC,
        job_type="mailbox.sync",
        work_key=f"{box.pk}:{box.dirty}:{int(now.timestamp()) // 900}",
        priority=10,
        generation=box.generation,
        payload={"mailbox": str(box.pk)},
    )[0]
