"""Owner-scoped shadow matching. Never persist raw messages or embeddings."""

import requests
from django.db.models import Q

from kairo.accounts.scope import owner_scope
from kairo.applications.models import Application
from kairo.intelligence.evaluation.compare import embed, match
from kairo.intelligence.models_local import MATCHER
from kairo.intelligence.ollama import fields, local_client, review_reason
from kairo.work.recovery import RetryLater

from .models import Communication

SKIP = ("review", "unrelated")


def applications(owner):
    return Application.objects.filter(
        owner=owner, demo=False, archived=False, merged_into=None
    ).exclude(stage="Review")


def context_rows(owner, box, source):
    with owner_scope(owner.pk):
        records = list(
            applications(owner)
            .order_by("-updated")
            .values("id", "company", "role", "stage")[:25]
        )
        prior = (
            Communication.objects.filter(
                owner=owner, mailbox=box, state="ready", shadow__state="done"
            )
            .filter(
                Q(received_at__lt=source.received_at)
                | Q(received_at=source.received_at, pk__lt=source.pk)
            )
            .exclude(shadow__label__in=SKIP)
            .order_by("-received_at", "-pk")
        )
        same = (
            list(prior.filter(thread_id=source.thread_id)[:1])
            if source.thread_id
            else []
        )
        recent = list(prior.exclude(pk__in=[s.pk for s in same])[: 4 - len(same)])
    return records, same + recent


def visible(key, mail, thread):
    return {
        "id": key,
        "subject": mail.subject[:240],
        "body": mail.authored[:900],
        "thread": thread,
    }


def suggest(owner, box, source, mail, prediction, read_prior):
    if prediction["label"] in SKIP:
        return {
            "reason": "Needs review" if prediction["label"] == "review" else "Unrelated"
        }
    if prediction.get("method") == "confirmed_notice":
        # Timeline resolution still checks IDs, threads and competing identities.
        return {"reason": "Confirmed by subject and message body"}
    records, prior = context_rows(owner, box, source)
    pool = {}
    for app in records:
        key = "job/" + str(app["id"])
        pool[key] = [
            {
                "id": key,
                "subject": app["company"] + " | " + app["role"],
                "body": app["stage"],
                "thread": "",
            }
        ]
    for old in prior:
        earlier = read_prior(old)
        if not earlier or review_reason(fields(earlier, old.sent)):
            continue
        key = "mail/" + str(old.pk)
        parent = old.shadow.get("link", {}).get("target")
        if parent and parent.startswith("job/") and parent not in pool:
            continue
        if (
            parent
            and parent.startswith("mail/")
            and not any("mail/" + str(p.pk) == parent for p in prior)
        ):
            parent = None
        pool.setdefault(parent or key, []).append(visible(key, earlier, old.thread_id))
    if not pool:
        return {"reason": "No prior candidates"}
    incoming = visible(str(source.pk), mail, source.thread_id)
    try:
        with local_client() as client:
            vectors = embed(
                client, [incoming, *(row for rows in pool.values() for row in rows)]
            )
            decision, calls = match(incoming, pool, vectors, MATCHER, client)
    except requests.RequestException as exc:
        raise RetryLater(30) from exc
    except (ValueError, KeyError, TypeError, IndexError):
        return {"reason": "Invalid model output"}
    return {
        "target": decision["selected"],
        "reason": decision["reason"],
        "candidates": len(pool),
        "model_used": bool(calls),
    }
