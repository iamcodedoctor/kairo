"""Read-only preview of frozen synthetic emails. Only explicit edits create rows."""

from pathlib import Path
from uuid import uuid5

from django.conf import settings

from kairo.intelligence.evaluation.dataset import load

from .models import Application

STAGE = {
    "application": "Acknowledged",
    "interview": "Interview",
    "rescheduled": "Interview",
    "assessment": "Assessment",
    "offer": "Offer Received",
    "rejection": "Rejected",
}


def samples(owner):
    root = getattr(settings, "MAIL_TEST_DIR", None)
    if not root:
        return {}
    try:
        parts = load(Path(root) / str(owner.pk))
    except (OSError, ValueError, KeyError):
        return {}
    result = {}
    for rows in parts.values():
        for row in rows:
            key = uuid5(owner.pk, row["id"])
            result[key] = row
    return result


def preview(owner, key, row):
    return Application(
        id=key,
        owner=owner,
        demo=True,
        company=row["company"],
        role=row["role"],
        stage=STAGE.get(row["expected"], "Review"),
        version=0,
    )
