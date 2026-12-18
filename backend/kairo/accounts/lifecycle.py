from django.contrib.sessions.models import Session
from django.db.models.functions import Now
from django.utils import timezone

from kairo.work.models import Job, JobStatus

from .models import Preferences, User
from .scope import owner_scope


def freeze(owner_id):
    """Block login and invalidate previously granted job leases."""
    with owner_scope(owner_id):
        owner = User.objects.select_for_update().get(pk=owner_id)
        owner.is_active = False
        owner.save(update_fields=["is_active"])
        Job.objects.filter(
            owner=owner, status__in=[JobStatus.RUNNING, JobStatus.PENDING]
        ).update(
            status=JobStatus.CANCELLED,
            finished_at=Now(),
            updated_at=Now(),
            lease_token=None,
            lease_expires_at=None,
        )
        for session in Session.objects.filter(
            expire_date__gt=timezone.now()
        ).iterator():
            if session.get_decoded().get("_auth_user_id") == str(owner_id):
                session.delete()


def cleanup_work(owner_id):
    """Remove operational data only. Full erasure requires restore exclusions."""
    with owner_scope(owner_id):
        owner = User.objects.select_for_update().get(pk=owner_id, is_active=False)
        Job.objects.filter(owner=owner).delete()
        Preferences.objects.filter(owner=owner).delete()
