"""In-memory parsing. Only operational results cross the storage boundary."""

from django.db.models.functions import Now

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope, scoped
from kairo.intelligence.shadow import interpret
from kairo.work.models import Job, JobStatus
from kairo.work.recovery import RetryLater
from kairo.work.services import JobLeaseLostError

from . import interpretation, shadow_links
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
    try:
        result, normalized, _ = read_source(provider, source)
    except Revoked:
        with owner_scope(owner.pk):
            current = lock(owner, box)
            verify_claim(context, locked=True)
            invalidate(current, Mailbox.State.REVOKED)
        return
    with owner_scope(owner.pk):
        current = lock(owner, box)
        verify_claim(context, locked=True)
        changed = Communication.objects.filter(
            pk=source.pk,
            owner=owner,
            mailbox=box,
            revision=source.revision,
            state=Disposition.PENDING,
        ).update(
            state=result,
            shadow=None,
            has_calendar=bool(normalized and normalized.calendar),
            unsupported_attachment=bool(
                normalized and normalized.unsupported_attachment
            ),
        )

        if changed and result == Disposition.READY:
            interpretation.queue(owner, current, source)


def read_source(provider, source):
    ref = None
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
    return result, normalized, ref


def shadow_source(context, owner, box):
    current = lock(owner, box)
    verify_claim(context, locked=True)
    if current.automation_paused or not interpretation.available(owner):
        raise Inactive
    source = Communication.objects.filter(
        owner=owner,
        mailbox=current,
        pk=context.payload["source"],
        revision=context.payload["revision"],
        state=Disposition.READY,
        shadow__state="pending",
        shadow__ticket=context.payload["ticket"],
    ).first()
    if not source:
        raise Inactive
    return current, source


def process_shadow(context, owner, box, provider):
    if provider.identity != box.identity:
        raise Inactive
    with owner_scope(owner.pk):
        _, source = shadow_source(context, owner, box)
    try:
        result, mail, ref = read_source(provider, source)
    except Revoked:
        with owner_scope(owner.pk):
            current, _ = shadow_source(context, owner, box)
            invalidate(current, Mailbox.State.REVOKED)
        return
    if result == Disposition.READY:
        with owner_scope(owner.pk):
            shadow_source(context, owner, box)
        prediction = interpret(mail, sent="SENT" in ref.labels)
        if box.identity.startswith("google:"):

            def read_prior(old):
                with owner_scope(owner.pk):
                    shadow_source(context, owner, box)
                    if not Communication.objects.filter(
                        pk=old.pk,
                        owner=owner,
                        mailbox=box,
                        revision=old.revision,
                        state="ready",
                        shadow__state="done",
                    ).exists():
                        return None
                disposition, earlier, _ = read_source(provider, old)
                return earlier if disposition == Disposition.READY else None

            try:
                prediction["link"] = shadow_links.suggest(
                    owner, box, source, mail, prediction, read_prior
                )
            except Revoked:
                with owner_scope(owner.pk):
                    current, _ = shadow_source(context, owner, box)
                    invalidate(current, Mailbox.State.REVOKED)
                return
    with owner_scope(owner.pk):
        current, source = shadow_source(context, owner, box)
        if result == Disposition.READY:
            if (
                current.tracking_since
                and box.identity.startswith("google:")
                and source.shadow.get("tracking") == current.tracking_since.isoformat()
            ):
                from kairo.applications.gmail import track

                prediction["tracking"] = track(
                    owner,
                    source,
                    mail,
                    prediction,
                    sent=source.sent or "SENT" in ref.labels,
                )
            # Bind only after rechecking owner, mailbox, revision and queue ticket.
            if "proposal" in prediction:
                prediction["proposal"]["source"] = {
                    "id": str(source.pk),
                    "revision": source.revision,
                }
            source.shadow = {"state": "done", **prediction}
            source.save(update_fields=["shadow"])
        else:
            source.shadow = None
            source.state = result
            source.save(update_fields=["state", "shadow"])


@scoped()
def reprocess(*, owner, mailbox_id, source_id):
    box = lock(owner, Mailbox.objects.get(pk=mailbox_id, owner=owner))
    source = Communication.objects.select_for_update().get(
        pk=source_id, owner=owner, mailbox=box
    )
    if source.state == Disposition.EXCLUDED:
        raise ValueError("Excluded source")
    source.state = Disposition.PENDING
    source.shadow = None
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
        if context.job_type == interpretation.JOB_TYPE:
            process_shadow(context, owner, box, provider)
        elif context.job_type == "mailbox.fetch":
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
