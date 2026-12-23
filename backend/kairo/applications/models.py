import uuid

from django.conf import settings
from django.db import models

STAGES = (
    "Applied",
    "Acknowledged",
    "Shortlisted",
    "Assessment",
    "Interview",
    "HR Discussion",
    "Negotiation",
    "Offer Received",
    "Hired",
    "Rejected",
    "Withdrawn",
    "Closed",
)


class Application(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    demo = models.BooleanField(default=False)
    company = models.CharField(max_length=160)
    role = models.CharField(max_length=160)
    stage = models.CharField(max_length=32)
    applied = models.DateField(null=True)
    notes = models.TextField(blank=True)
    archived = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    history = models.JSONField(default=list)
    updated = models.DateTimeField(auto_now=True)
    # Preserve the user's stage independently of the derived email timeline.
    manual_stage = models.CharField(max_length=32, blank=True)
    manual_at = models.DateTimeField(null=True)
    timeline_managed = models.BooleanField(default=False)
    merged_into = models.ForeignKey("self", null=True, on_delete=models.PROTECT)
    opportunity = models.CharField(max_length=24, blank=True)


class MailEvent(models.Model):
    """One independently addressable claim from an owner-scoped source."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    source = models.ForeignKey("mailbox.Communication", on_delete=models.PROTECT)
    revision = models.PositiveBigIntegerField()
    application = models.ForeignKey(
        Application, null=True, on_delete=models.PROTECT, related_name="events"
    )
    effective = models.DateTimeField()
    company = models.CharField(max_length=160, blank=True)
    role = models.CharField(max_length=160, blank=True)
    identifier = models.CharField(max_length=64, blank=True)
    stage = models.CharField(max_length=32)
    ordinal = models.PositiveIntegerField(default=0)
    family = models.CharField(max_length=24, default="candidacy")
    agency = models.CharField(max_length=160, blank=True)
    recruiter = models.CharField(max_length=160, blank=True)
    requisition = models.CharField(max_length=64, blank=True)
    intent = models.CharField(max_length=24, blank=True)
    excerpt = models.TextField(blank=True)
    recorded = models.DateTimeField(null=True)
    spans = models.JSONField(default=dict)
    reason = models.CharField(max_length=64, blank=True)
    dismissed = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=("source", "ordinal"), name="source_fact"),
        )
        indexes = (
            models.Index(fields=["owner", "identifier"], name="event_identifier"),
            models.Index(fields=["application", "effective"], name="event_chronology"),
        )


class Correction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    event = models.ForeignKey(
        MailEvent, on_delete=models.PROTECT, related_name="corrections"
    )
    at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=32)
    previous = models.ForeignKey(Application, null=True, on_delete=models.PROTECT)
    batch = models.UUIDField(null=True, db_index=True)
    previous_stage = models.CharField(max_length=32, blank=True)
    destination = models.ForeignKey(
        Application, null=True, related_name="+", on_delete=models.PROTECT
    )
    previous_reason = models.CharField(max_length=64, blank=True)
    previous_dismissed = models.BooleanField()
    version = models.PositiveIntegerField()

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["event", "version"], name="correction_version"
            ),
        )


class CommitmentRevision(models.Model):
    """An immutable statement. Event-backed revisions follow their source association."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    application = models.ForeignKey(Application, null=True, on_delete=models.PROTECT)
    event = models.ForeignKey(
        MailEvent, null=True, on_delete=models.PROTECT, related_name="details"
    )
    kind = models.CharField(max_length=20)
    identity = models.CharField(max_length=512)
    effective = models.DateTimeField()
    manual = models.BooleanField(default=False)
    data = models.JSONField()

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=(
                    models.Q(application__isnull=True, event__isnull=False)
                    | models.Q(application__isnull=False, event__isnull=True)
                ),
                name="commitment_origin",
            ),
        )
        indexes = (
            models.Index(
                fields=["owner", "kind", "identity"], name="commitment_lookup"
            ),
        )


class ReminderIntent(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    application = models.ForeignKey(Application, on_delete=models.PROTECT)
    revision = models.ForeignKey(CommitmentRevision, on_delete=models.PROTECT)
    offset_hours = models.PositiveSmallIntegerField()
    due = models.DateTimeField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("revision", "offset_hours"), name="one_reminder_per_offset"
            ),
        )
        indexes = (
            models.Index(fields=["owner", "active", "due"], name="reminder_due"),
        )
