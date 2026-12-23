"""Validate recipient-side sync and score only the authorized test continuations."""

import time
from dataclasses import asdict
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.intelligence.evaluation.compare import embed, match
from kairo.intelligence.models_local import MATCHER
from kairo.intelligence.ollama import local_client
from kairo.intelligence.shadow import interpret
from kairo.work.recovery import RetryLater

from ...google import Gmail, identity
from ...mailbox_test.batch import ERRORS, RECIPIENT, batch
from ...mailbox_test.followups import enabled
from ...models import Communication, Mailbox
from ...parsing import Normalized, Unsupported, normalize
from ...providers import Missing
from ...sync import Inactive


def verify(raw, state):
    mail = BytesParser(policy=policy.default).parsebytes(raw)
    if (
        parseaddr(str(mail["From"]))[1].lower() != state["sender"]
        or parseaddr(str(mail["To"]))[1].lower() != RECIPIENT
        or mail.get_content_type() != "text/plain"
    ):
        return None
    content = mail.get_content().split()
    for i, s in enumerate(state["samples"]):
        if not s.get("sent_at"):
            continue
        if (
            content == (s["body"] + " " + s["marker"]).split()
            and str(mail["Subject"]).split() == s["subject"].split()
        ):
            mid = mail.get("Message-ID", "")
            if not mid.startswith("<") or not mid.endswith(">"):
                raise ValueError("Missing message ID")
            parsed = asdict(normalize(raw))
            parsed["authored"] = parsed["authored"].removesuffix(s["marker"]).rstrip()
            if parsed["authored"].split() != s["body"].split():
                raise ValueError("Authored text mismatch")
            parsed["author"] = state["sender"]
            return i, str(mid), parsed
    return None


def receive(owner, box, state):
    with owner_scope(owner.pk):
        ids = list(
            Communication.objects.filter(
                owner=owner,
                mailbox=box,
                state=Communication.State.READY,
                sent=False,
                received_at__gte=datetime.fromtimestamp(state["started"] - 10, UTC),
            )
            .order_by("received_at")
            .values_list("message_id", flat=True)
        )
    provider = Gmail(owner, box)
    seen = set(state["seen"])
    for mid in ids:
        if mid in seen:
            continue
        try:
            ref, raw = provider.fetch(mid)
            with batch() as current:
                found = verify(raw, current)
        except (Missing, Unsupported):
            found = None
        with batch() as live:
            if mid in live["seen"]:
                continue
            live["seen"].append(mid)
            if found:
                index, rfc, parsed = found
                sample = live["samples"][index]
                if sample.get("rfc_id"):
                    live["duplicates"] += 1
                else:
                    sample.update(
                        rfc_id=rfc,
                        thread=ref.thread_id,
                        received=time.time(),
                        parsed=parsed,
                    )


def visible(sample):
    row = {k: sample[k] for k in ("id", "subject", "body", "thread")}
    if "parsed" in sample:
        row.update(
            subject=sample["parsed"]["subject"], body=sample["parsed"]["authored"]
        )
    return row


def score(state, client, vectors):
    pool = {key: [visible(m)] for key, m in state["seeds"].items()}
    rows = sorted(
        (s for s in state["samples"] if "received" in s), key=lambda s: s["received"]
    )
    for s in rows:
        if "decision" not in s:
            break
        if target := s["decision"]["selected"]:
            pool[target].append(visible(s))
    else:
        return False
    # Only verified text, with transport markers and answer keys removed.
    label = interpret(Normalized(**s["parsed"]), sent=False)["label"]
    incoming = visible(s)
    missing = [m for h in pool.values() for m in h if m["id"] not in vectors]
    vectors.update(embed(client, [*missing, incoming]))
    decision, _ = match(incoming, pool, vectors, MATCHER, client)
    with batch() as live:
        item = next(row for row in live["samples"] if row["id"] == s["id"])
        item.update(
            decision=decision, label=label, seconds=round(time.time() - s["sent_at"], 1)
        )
        live["issue"] = ""
    return True


class Command(BaseCommand):
    help = "Observe the dedicated follow-up test only."

    def handle(self, **options):
        if settings.DEBUG or not enabled() or not settings.MAIL_TEST_OWNER:
            raise CommandError("Use --followups")
        owner = User.objects.get(pk=settings.MAIL_TEST_OWNER, is_active=True)
        vectors = {}
        with local_client() as client:
            while True:
                time.sleep(2)
                close_old_connections()
                with batch() as state:
                    if state["status"] == "idle":
                        continue
                if state["status"] == "complete" and all(
                    "decision" in s for s in state["samples"]
                ):
                    time.sleep(30)
                    continue
                try:
                    with owner_scope(owner.pk):
                        box = Mailbox.objects.get(
                            owner=owner,
                            identity=identity(RECIPIENT),
                            state=Mailbox.State.ACTIVE,
                        )
                    receive(owner, box, state)
                    with batch() as snapshot:
                        pass
                    score(snapshot, client, vectors)
                except (
                    *ERRORS,
                    Inactive,
                    RetryLater,
                    Mailbox.DoesNotExist,
                    Unsupported,
                ) as exc:
                    with batch() as live:
                        live["issue"] = type(exc).__name__
                    time.sleep(max(8, getattr(exc, "seconds", 0)))
