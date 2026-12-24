"""Explicit Gmail review actions. No automatic expansion of mailbox coverage."""

import re
from datetime import timedelta
from email.utils import parseaddr

from django.db.models import F
from django.utils import timezone

from kairo.accounts.scope import owner_scope
from kairo.applications.gmail import track
from kairo.applications.models import MailEvent
from kairo.intelligence.extraction import confirmed_notice
from kairo.intelligence.ollama import fields, review_reason

from .google import Gmail
from .models import Mailbox
from .processing import read_source
from .sync import EXCLUDED, Disposition, Inactive, lock


def earlier(provider, event):
    """Only fetch metadata. Treat stored sender values as untrusted query inputs."""
    sender = event.recruiter
    if not re.fullmatch(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+", sender):
        return []
    start = timezone.now() - timedelta(days=90)
    end = event.source.received_at
    if end <= start:
        return []
    result = provider.call(
        "messages",
        q=f"from:{sender} after:{int(start.timestamp())} before:{int(end.timestamp())} -in:drafts -in:spam -in:trash",
        maxResults=10,
    )
    rows = []
    for item in result.get("messages", [])[:10]:
        ref = provider.metadata(item)
        if (
            not ref.removed
            and not ref.labels & EXCLUDED
            and "SENT" not in ref.labels
            and start <= ref.received_at < end
            and ref.message_id != event.source.message_id
            and re.fullmatch(r"[a-fA-F0-9]{1,128}", ref.message_id)
        ):
            rows.append(
                {
                    "id": ref.message_id,
                    "at": ref.received_at,
                    "same_thread": bool(
                        ref.thread_id and ref.thread_id == event.source.thread_id
                    ),
                }
            )
    return rows


def investigate(owner, event_id, action):
    def events():
        return MailEvent.objects.filter(
            owner=owner,
            pk=event_id,
            source__owner=owner,
            source__mailbox__owner=owner,
            source__mailbox__identity__startswith="google:",
            source__mailbox__state=Mailbox.State.ACTIVE,
            source__mailbox__automation_paused=False,
            source__state="ready",
            source__revision=F("revision"),
            dismissed=False,
        ).select_related("source__mailbox")

    with owner_scope(owner.pk):
        event = events().first()
        if not event:
            raise Inactive
        source = event.source
        box = source.mailbox
    provider = Gmail(owner, box)
    if action == "earlier":
        rows = earlier(provider, event)
        with owner_scope(owner.pk):
            lock(owner, box)
            if not events().filter(version=event.version).exists():
                raise Inactive
        return {"earlier": rows}

    def eligible(e):
        return (
            e
            and e.version == 1
            and e.stage == "Review"
            and not e.application_id
            and e.source.mailbox.tracking_since
            and not e.source.sent
            and (e.source.shadow or {}).get("state") == "done"
        )

    if action != "recheck" or not eligible(event):
        raise Inactive
    result, mail, ref = read_source(provider, source)
    if (
        result != Disposition.READY
        or "SENT" in ref.labels
        or parseaddr(mail.author)[1].casefold() != event.recruiter
        or review_reason(fields(mail, False))
    ):
        return {"tracking": "Review"}
    prediction = confirmed_notice(mail)
    if not prediction:
        return {"tracking": "Review"}
    with owner_scope(owner.pk):
        current = lock(owner, box)
        latest = events().select_for_update().first()
        if (
            not eligible(latest)
            or current.tracking_since != box.tracking_since
            or latest.source.revision != source.revision
            or latest.source.shadow != source.shadow
        ):
            raise Inactive
        outcome = track(owner, latest.source, mail, prediction, False, recheck=True)
        if outcome == "Recorded":
            latest.source.shadow = {"state": "done", **prediction, "tracking": outcome}
            latest.source.save(update_fields=["shadow"])
        return {"tracking": outcome}
