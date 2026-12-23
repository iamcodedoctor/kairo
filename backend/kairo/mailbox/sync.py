"""One page per step. Network calls never hold an owner or mailbox lock."""

from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope, scoped
from kairo.work.events import notify
from kairo.work.models import JobQueue
from kairo.work.services import enqueue_job

from .interpretation import defer
from .models import Communication, Mailbox, SyncRun
from .providers import (
    HistoryExpired,
    InvalidPage,
    MailProvider,
    Revoked,
    Subscription,
    Throttled,
)

State = Mailbox.State
Stage = SyncRun.Stage
Disposition = Communication.State
EXCLUDED = frozenset({"DRAFT", "SPAM", "TRASH"})


class Inactive(Exception):
    """A suspended or replaced connection cannot commit work."""


def lock(owner, box):
    if (
        not User.objects.select_for_update()
        .filter(pk=owner.pk, is_active=True)
        .exists()
    ):
        raise Inactive
    current = (
        Mailbox.objects.select_for_update()
        .filter(owner=owner, pk=box.pk, generation=box.generation, state=State.ACTIVE)
        .first()
    )
    if not current:
        raise Inactive
    return current


def snapshot(owner, mailbox_id):
    with owner_scope(owner.pk):
        box = Mailbox.objects.filter(
            pk=mailbox_id, owner=owner, owner__is_active=True, state=State.ACTIVE
        ).first()
        if not box:
            raise Inactive
        return box


def queue_source(owner, box, source):
    enqueue_job(
        owner=owner,
        queue=JobQueue.SYNC,
        job_type="mailbox.fetch",
        generation=box.generation,
        work_key=f"{source.pk}:{source.revision}",
        payload={
            "mailbox": str(box.pk),
            "source": str(source.pk),
            "revision": source.revision,
        },
    )


@scoped()
def connect_fake(*, owner, identity, days=30):
    if not identity.startswith("fake:") or not 1 <= days <= 3650:
        raise ValueError("Expected a synthetic mailbox and a bounded interval.")
    User.objects.select_for_update().get(pk=owner.pk, is_active=True)
    now = timezone.now()
    if (
        Mailbox.objects.filter(owner=owner)
        .exclude(state=State.DISCONNECTED)
        .exclude(identity=identity)
        .exists()
    ):
        raise ValueError("Disconnect the previous mailbox first.")
    box, _ = Mailbox.objects.get_or_create(
        owner=owner,
        identity=identity,
        defaults={"created_at": now, "start": now - timedelta(days=days)},
    )
    if box.state != State.ACTIVE:
        box.state = State.ACTIVE
        box.dirty += 1
        box.save()
        for source in Communication.objects.filter(
            owner=owner, mailbox=box, state=Disposition.PENDING
        ):
            queue_source(owner, box, source)
    return box


def invalidate(box, state):
    defer(box)
    box.generation += 1
    box.state = state
    if state in (State.DISCONNECTED, State.REVOKED):
        box.tracking_since = None
    box.watch_expires = None
    box.renewed_at = None
    box.save()
    SyncRun.objects.filter(mailbox=box, stage__in=[Stage.LIST, Stage.HISTORY]).update(
        stage=Stage.ABORTED, error=state
    )


@scoped()
def suspend(*, owner, mailbox_id, disconnect=False):
    User.objects.select_for_update().get(pk=owner.pk)
    box = Mailbox.objects.select_for_update().get(owner=owner, pk=mailbox_id)
    if disconnect or box.state == State.ACTIVE:
        invalidate(box, State.DISCONNECTED if disconnect else State.PAUSED)


@scoped()
def receive(*, owner, mailbox_id, subscription: Subscription, hint):
    # Caller supplies the trusted owner route. Never take ownership from the hint.
    changed = Mailbox.objects.filter(
        owner=owner,
        pk=mailbox_id,
        identity=hint.identity,
        state=State.ACTIVE,
        owner__is_active=True,
    ).update(dirty=F("dirty") + 1)
    if changed:
        notify(owner.pk, "progress", wake=True)
        transaction.on_commit(lambda: subscription.acknowledge(hint.ack_id))
    return bool(changed)


def needs_sync(box, now):
    return (
        box.dirty != box.synced
        or not box.last_success
        or now - box.last_success >= timedelta(minutes=15)
    )


def start(owner, box, provider, *, rescan=False, guard=None):
    now = timezone.now()
    initial = rescan or not box.cursor
    renew = (
        initial
        or not box.renewed_at
        or now - box.renewed_at >= timedelta(days=1)
        or not box.watch_expires
        or box.watch_expires <= now + timedelta(hours=1)
    )
    watch = provider.watch() if renew else None
    with owner_scope(owner.pk):
        current = lock(owner, box)
        if guard:
            guard()
        if current.cursor != box.cursor or active_run(current):
            return
        if watch:
            current.renewed_at = now
            current.watch_expires = watch.expires
            current.save()
        # Use the historical cursor on renewal. A watch never advances committed history.
        SyncRun.objects.create(
            owner=owner,
            mailbox=current,
            generation=current.generation,
            start=current.start,
            end=timezone.now(),
            dirty=box.dirty,
            stage=Stage.LIST if initial else Stage.HISTORY,
            anchor=watch.anchor if initial else current.cursor,
        )


def active_run(box):
    return SyncRun.objects.filter(
        mailbox=box, stage__in=[Stage.LIST, Stage.HISTORY]
    ).first()


def record(owner, box, run, ref):
    source = Communication.objects.filter(
        mailbox=box, message_id=ref.message_id
    ).first()
    if ref.removed or ref.labels & EXCLUDED:
        if source:
            source.shadow = None
            source.state = (
                Disposition.UNAVAILABLE if ref.removed else Disposition.EXCLUDED
            )
            source.seen_in = run.pk
            source.save()
        return
    if ref.received_at < box.start:
        return
    if source:
        source.seen_in = run.pk
        source.sent = "SENT" in ref.labels
        if source.state not in (Disposition.UNAVAILABLE, Disposition.EXCLUDED):
            source.save()
            return
        source.revision += 1
        source.state = Disposition.PENDING
    else:
        source = Communication(
            owner=owner,
            mailbox=box,
            message_id=ref.message_id,
            thread_id=ref.thread_id,
            received_at=ref.received_at,
            seen_in=run.pk,
            sent="SENT" in ref.labels,
        )
    source.save()
    queue_source(owner, box, source)


def commit_page(owner, box, run, page):
    if run.stage == Stage.LIST and not page.next_token:
        # Verify absent references by fetch. Listing alone is not proof of deletion.
        missing = (
            Communication.objects.filter(
                mailbox=box, received_at__gte=run.start, received_at__lt=run.end
            )
            .exclude(seen_in=run.pk)
            .exclude(
                state__in=[
                    Disposition.UNAVAILABLE,
                    Disposition.EXCLUDED,
                    Disposition.PENDING,
                ]
            )
        )
        for source in missing.iterator():
            source.shadow = None
            source.revision += 1
            source.state = Disposition.PENDING
            source.save()
            queue_source(owner, box, source)
    run.error = ""
    run.page = page.next_token
    run.pages += 1
    if not run.page:
        if run.stage == Stage.LIST:
            run.stage = Stage.HISTORY
        else:
            if not page.cursor:
                raise ValueError("Missing final history cursor")
            run.stage = Stage.DONE
            run.completed_at = timezone.now()
            box.cursor = page.cursor
            box.synced = run.dirty
            box.last_success = run.completed_at
            box.save()
    run.save()


def step(*, owner, mailbox_id, provider: MailProvider, rescan=False, guard=None):
    """Advance at most one durable boundary. Return True when caught up."""
    box = snapshot(owner, mailbox_id)
    if box.identity != provider.identity:
        raise Inactive
    with owner_scope(owner.pk):
        run = active_run(box)
    try:
        if not run:
            start(owner, box, provider, rescan=rescan, guard=guard)
            return False
        if run.generation != box.generation:
            raise Inactive
        if run.stage == Stage.LIST:
            page = provider.listing(run.start, run.end, run.page)
        else:
            page = provider.history(run.anchor, run.page)
        # Publish every Gmail reference immediately. On interruption the page
        # replays against the same unique message IDs and revision work keys.
        if page.stream is not None:
            for ref in page.stream:
                with owner_scope(owner.pk):
                    current = lock(owner, box)
                    if guard:
                        guard()
                    if not SyncRun.objects.filter(
                        pk=run.pk,
                        stage=run.stage,
                        pages=run.pages,
                        restarts=run.restarts,
                    ).exists():
                        return False
                    record(owner, current, run, ref)
    except Revoked:
        with owner_scope(owner.pk):
            current = lock(owner, box)
            if guard:
                guard()
            invalidate(current, State.REVOKED)
        raise
    except Throttled:
        if run:
            with owner_scope(owner.pk):
                lock(owner, box)
                if guard:
                    guard()
                SyncRun.objects.filter(
                    pk=run.pk, stage=run.stage, pages=run.pages, restarts=run.restarts
                ).update(error="quota")
        raise
    except (HistoryExpired, InvalidPage) as exc:
        if not run:
            raise
        with owner_scope(owner.pk):
            current = lock(owner, box)
            if guard:
                guard()
            if not SyncRun.objects.filter(
                pk=run.pk, stage=run.stage, pages=run.pages, restarts=run.restarts
            ).exists():
                return False
            if isinstance(exc, HistoryExpired):
                run.stage = Stage.ABORTED
                run.error = "history_expired"
                current.cursor = ""
                current.dirty += 1
                current.save()
            else:
                run.page = ""
                run.restarts += 1
                run.error = "invalid_page"
            run.save()
        return False

    with owner_scope(owner.pk):
        current = lock(owner, box)
        if guard:
            guard()
        if not SyncRun.objects.filter(
            pk=run.pk, stage=run.stage, pages=run.pages, restarts=run.restarts
        ).exists():
            return False
        for ref in page.items:
            record(owner, current, run, ref)
        commit_page(owner, current, run, page)
        return run.stage == Stage.DONE and current.dirty == current.synced
