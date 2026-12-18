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
