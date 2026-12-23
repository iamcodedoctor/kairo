"""Owner-scoped metadata only. No OAuth secrets, addresses or MIME bodies."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Owned(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        abstract = True


class Mailbox(Owned):
    class State(models.TextChoices):
        ACTIVE = "active"
        PAUSED = "paused"
        REVOKED = "revoked"
        DISCONNECTED = "disconnected"

    identity = models.CharField(max_length=128)
    state = models.CharField(max_length=16, choices=State, default=State.ACTIVE)
    generation = models.PositiveBigIntegerField(default=1)
    tracking_since = models.DateTimeField(null=True, editable=False)
    automation_paused = models.BooleanField(default=False)
    start = models.DateTimeField()
    created_at = models.DateTimeField()
    cursor = models.CharField(max_length=128, blank=True)
    last_success = models.DateTimeField(null=True)
    watch_expires = models.DateTimeField(null=True)
    renewed_at = models.DateTimeField(null=True)
    dirty = models.PositiveBigIntegerField(default=0)
    synced = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["owner", "id"], name="mail_owner_pk"),
            models.UniqueConstraint(fields=["owner", "identity"], name="mail_identity"),
            models.UniqueConstraint(
                fields=["owner"],
                condition=~Q(state="disconnected"),
                name="mail_one_connected",
            ),
        )


class SyncRun(Owned):
    """Frozen listing bounds, then history catch-up from the saved watch anchor."""

    class Stage(models.TextChoices):
        LIST = "list"
        HISTORY = "history"
        DONE = "done"
        ABORTED = "aborted"

    mailbox = models.ForeignKey(Mailbox, on_delete=models.CASCADE)
    stage = models.CharField(max_length=16, choices=Stage)
    generation = models.PositiveBigIntegerField()
    dirty = models.PositiveBigIntegerField()
    start = models.DateTimeField()
    end = models.DateTimeField()
    anchor = models.CharField(max_length=128)
    page = models.TextField(blank=True)
    pages = models.PositiveIntegerField(default=0)
    restarts = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=32, blank=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["mailbox"],
                condition=Q(stage__in=["list", "history"]),
                name="mail_active_run",
            ),
        )


class Communication(Owned):
    class State(models.TextChoices):
        PENDING = "pending"
        READY = "ready"
        UNRELATED = "unrelated"
        UNAVAILABLE = "unavailable"
        EXCLUDED = "excluded"
        UNSUPPORTED = "unsupported"

    mailbox = models.ForeignKey(Mailbox, on_delete=models.CASCADE)
    message_id = models.CharField(max_length=128)
    thread_id = models.CharField(max_length=128)
    received_at = models.DateTimeField()
    seen_in = models.UUIDField(null=True)
    revision = models.PositiveBigIntegerField(default=1)
    state = models.CharField(max_length=16, choices=State, default=State.PENDING)
    sent = models.BooleanField(default=False)
    shadow = models.JSONField(null=True, editable=False)
    has_calendar = models.BooleanField(default=False)
    unsupported_attachment = models.BooleanField(default=False)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["mailbox", "message_id"], name="mail_source_identity"
            ),
        )
        indexes = (models.Index(fields=["mailbox", "state"], name="mail_backlog"),)


class Credential(Owned):
    mailbox = models.OneToOneField(Mailbox, on_delete=models.CASCADE)
    ciphertext = models.BinaryField()
    key_version = models.PositiveIntegerField(default=1)
    refreshing_until = models.DateTimeField(null=True)
