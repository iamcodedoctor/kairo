"""In-memory parsing. Only operational results cross the storage boundary."""

from django.db.models.functions import Now

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope, scoped
from kairo.work.models import Job, JobStatus
from kairo.work.recovery import RetryLater
from kairo.work.services import JobLeaseLostError

from .fakes import fixtures
from .google import Gmail
from .models import Communication, Mailbox
from .parsing import Unsupported, normalize
from .providers import Missing, Revoked, Throttled
from .sync import (
    EXCLUDED,
    Disposition,
    Inactive,
    invalidate,
    lock,
    queue_source,
    snapshot,
    step,
)


def verify_claim(context, *, locked=False):
    if locked:
        Job.objects.select_for_update().get(pk=context.job_id)
    claim = Job.objects.filter(
        pk=context.job_id,
        owner_id=context.owner_id,
        status=JobStatus.RUNNING,
        generation=context.generation,
        attempts=context.attempt,
        lease_token=context.lease_token,
        lease_expires_at__gt=Now(),
    )
    if not claim.exists():
        raise JobLeaseLostError


def process(context, owner, box, provider):
    if box.generation != context.generation or box.identity != provider.identity:
        raise Inactive
    with owner_scope(owner.pk):
        verify_claim(context)
        source = Communication.objects.filter(
            owner=owner,
            mailbox=box,
            pk=context.payload["source"],
            revision=context.payload["revision"],
            state=Disposition.PENDING,
        ).first()
    if not source:
        return
    normalized = None
    try:
        ref, raw = provider.fetch(source.message_id)
        if ref.message_id != source.message_id:
            raise ValueError("Wrong provider reference")
        if ref.labels & EXCLUDED:
            result = Disposition.EXCLUDED
        else:
            normalized = normalize(raw)
            result = (
                Disposition.UNRELATED
                if normalized.bulk_promotion
                else Disposition.READY
            )
    except Missing:
        result = Disposition.UNAVAILABLE
    except Unsupported:
        result = Disposition.UNSUPPORTED
    except Revoked:
        with owner_scope(owner.pk):
            invalidate(lock(owner, box), Mailbox.State.REVOKED)
        return
    with owner_scope(owner.pk):
        lock(owner, box)
        verify_claim(context, locked=True)
        Communication.objects.filter(
            pk=source.pk,
            owner=owner,
            mailbox=box,
            revision=source.revision,
            state=Disposition.PENDING,
        ).update(
            state=result,
            has_calendar=bool(normalized and normalized.calendar),
            unsupported_attachment=bool(
                normalized and normalized.unsupported_attachment
            ),
        )


@scoped()
def reprocess(*, owner, mailbox_id, source_id):
    box = lock(owner, Mailbox.objects.get(pk=mailbox_id, owner=owner))
    source = Communication.objects.select_for_update().get(
        pk=source_id, owner=owner, mailbox=box
    )
    if source.state == Disposition.EXCLUDED:
        raise ValueError("Excluded source")
    source.state = Disposition.PENDING
    source.revision += 1
    source.save()
    queue_source(owner, box, source)


def execute(context, provider=None):
    """Select the provider from the stored identity."""
    owner = User.objects.get(pk=context.owner_id)
    try:
        box = snapshot(owner, context.payload["mailbox"])
        if box.generation != context.generation:
            return
        if provider is None:
            if box.identity.startswith("google:"):
                provider = Gmail(owner, box)
            elif box.identity == "fake:demo":
                provider = fixtures(box.created_at)
            else:
                raise ValueError("No provider configured")
        if context.job_type == "mailbox.fetch":
            process(context, owner, box, provider)
        else:
            for _ in range(100):
                with owner_scope(owner.pk):
                    verify_claim(context)
                if step(
                    owner=owner,
                    mailbox_id=box.pk,
                    provider=provider,
                    guard=lambda: verify_claim(context, locked=True),
                ):
                    return
            raise RetryLater(5)
    except (Inactive, Revoked):
        return
    except Throttled as exc:
        raise RetryLater(exc.seconds) from exc
