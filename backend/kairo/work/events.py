"""Commit-bound wakeups. Jobs and API snapshots remain the sources of truth."""

import time

import psycopg
from django.db import connection
from django.http import HttpResponseForbidden, StreamingHttpResponse
from django.views.decorators.http import require_GET
from psycopg import sql


def channel(owner_id):
    return f"kairo_mail_{owner_id.hex}"


def notify(owner_id, event, *, wake=False):
    # PostgreSQL coalesces duplicate notifications within a transaction and
    # discards them on rollback. Never transmit message data through NOTIFY.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_notify(%s, %s)", [channel(owner_id), event])
        if wake:
            cursor.execute("SELECT pg_notify('kairo_work', '')")


def listen(name):
    listener = psycopg.connect(**connection.get_connection_params(), autocommit=True)
    try:
        listener.execute(sql.SQL("LISTEN {}").format(sql.Identifier(name)))
    except BaseException:
        listener.close()
        raise
    return listener


def stream(owner_id):
    # Reauthenticate on reconnect. Heartbeats also detect closed browser tabs.
    with listen(channel(owner_id)) as listener:
        yield "retry: 1500\ndata: refresh\n\n"
        end = time.monotonic() + 120
        while time.monotonic() < end:
            batch = list(listener.notifies(timeout=10, stop_after=1))
            if not batch:
                yield ": heartbeat\n\n"
            elif any(item.payload == "results" for item in batch):
                yield "data: results\n\n"
            else:
                yield "data: progress\n\n"


@require_GET
def mailbox_events(request):
    if not request.user.is_authenticated:
        return HttpResponseForbidden()
    return StreamingHttpResponse(
        stream(request.user.pk),
        content_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "private, no-store"},
    )
