import secrets
from contextlib import contextmanager
from datetime import timedelta
from threading import Event, Thread

from django.db import DatabaseError, connections
from django.db.models.functions import Now

from kairo.accounts.models import User
from kairo.accounts.scope import scoped

from .events import notify
from .models import Job, JobStatus
from .services import DEFAULT_LEASE_SECONDS, JobLeaseLostError


class RetryLater(Exception):
    def __init__(self, seconds=0):
        self.seconds = seconds


def current(owner, job):
    return Job.objects.filter(
        pk=job.pk,
        owner=owner,
        owner__is_active=True,
        status=JobStatus.RUNNING,
        lease_token=job.lease_token,
        generation=job.generation,
        lease_expires_at__gt=Now(),
    )


@scoped()
def renew(*, owner, job):
    if not current(owner, job).update(
        lease_expires_at=Now() + timedelta(seconds=DEFAULT_LEASE_SECONDS),
        updated_at=Now(),
    ):
        raise JobLeaseLostError


@contextmanager
def heartbeat(owner, job):
    stop = Event()
    lost = Event()

    def pulse():
        try:
            while not stop.wait(DEFAULT_LEASE_SECONDS / 3):
                renew(owner=owner, job=job)
        except (DatabaseError, JobLeaseLostError):
            lost.set()
        finally:
            connections.close_all()

    renew(owner=owner, job=job)
    thread = Thread(target=pulse, daemon=True)
    thread.start()
    try:
        yield
        if lost.is_set():
            raise JobLeaseLostError
    finally:
        stop.set()
        thread.join()


def failure_fields(job, code, delay):
    fields = {
        "lease_token": None,
        "lease_expires_at": None,
        "last_error_code": code,
        "updated_at": Now(),
    }
    if job.attempts >= job.max_attempts:
        return dict(fields, status=JobStatus.FAILED, finished_at=Now())
    window = min(3600, 5 * 2 ** min(job.attempts - 1, 10))
    wait = max(delay, window // 2 + secrets.randbelow(window // 2 + 1))
    return dict(
        fields, status=JobStatus.PENDING, available_at=Now() + timedelta(seconds=wait)
    )


@scoped()
def fail(*, owner, job, delay=0):
    Job.objects.select_for_update().filter(owner=owner, pk=job.pk).first()
    if not current(owner, job).update(**failure_fields(job, "handler_error", delay)):
        raise JobLeaseLostError
    notify(owner.pk, "progress")


@scoped()
def recover(*, owner, limit=50):
    expired = (
        Job.objects.select_for_update(skip_locked=True)
        .filter(owner=owner, status=JobStatus.RUNNING, lease_expires_at__lte=Now())
        .order_by("lease_expires_at")[:limit]
    )
    count = 0
    for job in expired:
        Job.objects.filter(pk=job.pk, owner=owner).update(
            **failure_fields(job, "lease_expired", 0)
        )
        count += 1
    return count


@scoped()
def retry(*, owner, job_id):
    if (
        not User.objects.select_for_update()
        .filter(pk=owner.pk, is_active=True)
        .exists()
    ):
        return False
    return bool(
        Job.objects.filter(pk=job_id, owner=owner, status=JobStatus.FAILED).update(
            attempts=0,
            status=JobStatus.PENDING,
            finished_at=None,
            available_at=Now(),
            updated_at=Now(),
        )
    )
