import uuid
from datetime import datetime, timedelta
from typing import Any

from django.core.exceptions import ValidationError
from django.db.models import F
from django.db.models.functions import Now
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import scoped

from .events import notify
from .models import Job, JobQueue, JobStatus, Outbox

DEFAULT_LEASE_SECONDS = 300


class JobConflictError(Exception):
    """A work key was reused with conflicting job parameters."""


class JobLeaseLostError(Exception):
    """The worker no longer holds a valid lease for this job."""


@scoped()
def enqueue_job(
    *,
    owner: User,
    job_type: str,
    queue: JobQueue,
    work_key: str,
    payload: dict[str, Any] | None = None,
    generation: int = 1,
    priority: int = 100,
    available_at: datetime | None = None,
    max_attempts: int = 5,
) -> tuple[Job, bool]:
    """Create a background job or return an existing matching job."""

    if (
        not User.objects.select_for_update()
        .filter(pk=owner.pk, is_active=True)
        .exists()
    ):
        raise ValidationError("Owner unavailable.")

    if not job_type or not job_type.strip():
        raise ValidationError("Job type cannot be empty.")

    if not work_key or not work_key.strip():
        raise ValidationError("Work key cannot be empty.")

    if queue not in JobQueue.values:
        raise ValidationError("Invalid job queue.")

    if generation < 1:
        raise ValidationError("Generation must be at least 1.")

    if priority < 0:
        raise ValidationError("Priority cannot be negative.")

    if max_attempts < 1:
        raise ValidationError("Maximum attempts must be at least 1.")

    if payload is None:
        payload = {}

    if not isinstance(payload, dict):
        raise ValidationError("Payload must be a dictionary.")

    if available_at is None:
        available_at = timezone.now()

    if timezone.is_naive(available_at):
        raise ValidationError("Available time must be timezone-aware.")

    job_type = job_type.strip()
    work_key = work_key.strip()

    candidate = Job(
        owner=owner,
        job_type=job_type,
        queue=queue,
        work_key=work_key,
        payload=payload,
        generation=generation,
        priority=priority,
        available_at=available_at,
        max_attempts=max_attempts,
    )

    candidate.full_clean(
        validate_unique=False,
        validate_constraints=False,
    )

    job, created = Job.objects.get_or_create(
        owner=owner,
        job_type=job_type,
        work_key=work_key,
        generation=generation,
        defaults={
            "queue": queue,
            "payload": payload,
            "priority": priority,
            "available_at": available_at,
            "max_attempts": max_attempts,
        },
    )

    if not created and (job.queue != queue or job.payload != payload):
        raise JobConflictError(
            "An existing job has different parameters for this work key."
        )

    if created:
        notify(owner.pk, "progress", wake=True)
    return job, created


@scoped(durable=True)
def claim_job(
    *,
    owner: User,
    queue: JobQueue,
    job_types: tuple[str, ...] | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> Job | None:
    """Claim the next eligible job and assign an execution lease."""

    if queue not in JobQueue.values:
        raise ValidationError("Invalid job queue.")

    if lease_seconds < 1:
        raise ValidationError("Lease duration must be positive.")

    if (
        not User.objects.select_for_update()
        .filter(pk=owner.pk, is_active=True)
        .exists()
    ):
        return None

    eligible_jobs = Job.objects.filter(
        owner=owner,
        queue=queue,
        status=JobStatus.PENDING,
        available_at__lte=Now(),
        attempts__lt=F("max_attempts"),
    )
    if job_types is not None:
        eligible_jobs = eligible_jobs.filter(job_type__in=job_types)

    job = (
        eligible_jobs.select_for_update(skip_locked=True)
        .order_by("priority", "available_at", "id")
        .first()
    )

    if job is None:
        return None

    job.status = JobStatus.RUNNING
    job.lease_token = uuid.uuid4()
    job.lease_expires_at = Now() + timedelta(seconds=lease_seconds)
    job.attempts += 1

    job.save(
        update_fields=[
            "status",
            "lease_token",
            "lease_expires_at",
            "attempts",
            "updated_at",
        ]
    )

    job.refresh_from_db(fields=["lease_expires_at"])

    return job


@scoped()
def complete_job(
    *,
    owner: User,
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    generation: int,
) -> None:
    """Mark a job successful while its execution lease remains valid."""

    if lease_token is None:
        raise JobLeaseLostError("A valid lease token is required.")

    if (
        not User.objects.select_for_update()
        .filter(pk=owner.pk, is_active=True)
        .exists()
    ):
        raise JobLeaseLostError("Owner unavailable.")
    try:
        job = (
            Job.objects.select_for_update()
            .only("id", "queue")
            .get(
                id=job_id,
                owner=owner,
            )
        )
    except Job.DoesNotExist:
        raise JobLeaseLostError(
            "The job is unavailable or its lease is no longer valid."
        ) from None

    updated = Job.objects.filter(
        id=job_id,
        owner=owner,
        status=JobStatus.RUNNING,
        lease_token=lease_token,
        generation=generation,
        lease_expires_at__gt=Now(),
    ).update(
        status=JobStatus.SUCCEEDED,
        lease_token=None,
        lease_expires_at=None,
        finished_at=Now(),
        updated_at=Now(),
        last_error_code="",
    )

    if updated != 1:
        raise JobLeaseLostError(
            "The job is unavailable or its lease is no longer valid."
        )

    Outbox.objects.create(owner=owner, job_id=job_id)
    notify(owner.pk, "results" if job.queue == JobQueue.INTERPRETATION else "progress")
