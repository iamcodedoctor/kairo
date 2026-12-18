import uuid
from typing import ClassVar

from django.conf import settings
from django.db import models
from django.utils import timezone

# Create your models here.


class JobStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class JobQueue(models.TextChoices):
    SYNC = "sync", "Synchronization"
    INTERPRETATION = "interpretation", "Interpretation"
    DISPATCH = "dispatch", "Dispatch"
    MAINTENANCE = "maintenance", "Maintenance"


class Job(models.Model):
    # Identity and ownership

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="jobs"
    )

    job_type = models.CharField(max_length=100)

    queue = models.CharField(
        max_length=32,
        choices=JobQueue.choices,
    )

    work_key = models.CharField(max_length=255)

    generation = models.PositiveBigIntegerField(default=1)

    payload = models.JSONField(default=dict, blank=True)

    # Execution and scheduling

    status = models.CharField(
        max_length=16, choices=JobStatus.choices, default=JobStatus.PENDING
    )

    priority = models.PositiveSmallIntegerField(default=100)

    available_at = models.DateTimeField(default=timezone.now)

    attempts = models.PositiveIntegerField(default=0)

    max_attempts = models.PositiveIntegerField(default=5)

    # Worker lease

    lease_token = models.UUIDField(null=True, blank=True, editable=False)

    lease_expires_at = models.DateTimeField(null=True, blank=True)

    # Diagnostics:

    last_error_code = models.CharField(max_length=100, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["owner", "id"], name="work_job_owner_pk"),
            models.UniqueConstraint(
                fields=[
                    "owner",
                    "job_type",
                    "work_key",
                    "generation",
                ],
                name="work_job_unique_key",
            ),
            models.CheckConstraint(
                condition=models.Q(generation__gte=1),
                name="work_job_valid_generation",
            ),
            models.CheckConstraint(
                condition=models.Q(max_attempts__gte=1),
                name="work_job_valid_max_attempts",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    attempts__lte=models.F("max_attempts"),
                ),
                name="work_job_attempts_limit",
            ),
            models.CheckConstraint(
                condition=models.Q(queue__in=JobQueue.values),
                name="work_job_valid_queue",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=JobStatus.values),
                name="work_job_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status=JobStatus.RUNNING,
                        lease_token__isnull=False,
                        lease_expires_at__isnull=False,
                    )
                    | (
                        ~models.Q(status=JobStatus.RUNNING)
                        & models.Q(
                            lease_token__isnull=True,
                            lease_expires_at__isnull=True,
                        )
                    )
                ),
                name="work_job_valid_lease",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status__in=[
                            JobStatus.SUCCEEDED,
                            JobStatus.FAILED,
                            JobStatus.CANCELLED,
                        ],
                        finished_at__isnull=False,
                    )
                    | models.Q(
                        status__in=[
                            JobStatus.PENDING,
                            JobStatus.RUNNING,
                        ],
                        finished_at__isnull=True,
                    )
                ),
                name="work_job_valid_finished_at",
            ),
        ]

        indexes: ClassVar[list[models.Index]] = [
            models.Index(
                fields=["queue", "available_at", "priority", "id"],
                condition=models.Q(status=JobStatus.PENDING),
                name="work_job_pending_idx",
            ),
            models.Index(
                fields=["lease_expires_at"],
                condition=models.Q(status=JobStatus.RUNNING),
                name="work_job_lease_idx",
            ),
            models.Index(
                fields=["owner", "status"],
                name="work_job_owner_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.job_type} ({self.status}) - {self.id}"


class CommandReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    command = models.CharField(max_length=100)
    key = models.CharField(max_length=128)
    digest = models.CharField(max_length=64)
    job = models.OneToOneField(Job, on_delete=models.CASCADE)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["owner", "command", "key"], name="work_receipt_key"
            ),
        )


class Outbox(models.Model):
    """One durable completion event for each successful job."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    job = models.OneToOneField(Job, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    delivered_at = models.DateTimeField(null=True)
