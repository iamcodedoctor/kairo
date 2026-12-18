"""Pull only for explicitly provisioned owners. Unmatched hints stay unacknowledged."""

import base64
import json
import time
import uuid

import google.auth
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope

from ...google import ProviderError, identity, request
from ...models import Mailbox
from ...providers import Hint, Revoked, Throttled
from ...sync import receive


class Pull:
    def __init__(self):
        self.credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/pubsub"]
        )
        self.url = f"https://pubsub.googleapis.com/v1/projects/{settings.GOOGLE_PROJECT}/subscriptions/{settings.GOOGLE_SUBSCRIPTION}:"

    def call(self, method, body):
        if not self.credentials.valid:
            self.credentials.refresh(Request())
        return request(
            "POST", self.url + method, token=self.credentials.token, body=body
        )

    def pull(self):
        results = self.call("pull", {"maxMessages": 1}).get("receivedMessages", [])
        if not results:
            return None
        item = results[0]
        data = json.loads(base64.b64decode(item["message"]["data"], validate=True))
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("emailAddress"), str)
            or not data.get("historyId")
        ):
            raise ProviderError
        return Hint(identity(data["emailAddress"]), item["ackId"])

    def acknowledge(self, ack_id):
        self.call("acknowledge", {"ackIds": [ack_id]})


def route(feed, owners):
    hint = feed.pull()
    if not hint:
        return False
    for owner in User.objects.filter(pk__in=owners, is_active=True):
        with owner_scope(owner.pk):
            box = Mailbox.objects.filter(
                owner=owner, identity=hint.identity, state=Mailbox.State.ACTIVE
            ).first()
            if box:
                return receive(
                    owner=owner, mailbox_id=box.pk, subscription=feed, hint=hint
                )
    return False


class Command(BaseCommand):
    help = "Pull Gmail notifications and persist a sync request before acknowledging."

    def add_arguments(self, parser):
        parser.add_argument("--owner", type=uuid.UUID, action="append", required=True)
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        try:
            feed = Pull()
        except GoogleAuthError:
            raise CommandError("Subscriber credentials unavailable.") from None
        while True:
            close_old_connections()
            try:
                routed = route(feed, options["owner"])
            except (
                GoogleAuthError,
                ProviderError,
                Revoked,
                Throttled,
                KeyError,
                ValueError,
            ) as exc:
                if options["once"]:
                    raise CommandError("Subscriber request failed.") from None
                self.stderr.write("Subscriber unavailable. Retrying.")
                time.sleep(exc.seconds if isinstance(exc, Throttled) else 10)
                continue
            if routed and getattr(settings, "MAIL_TEST_OWNER", ""):
                from ...mailbox_test.batch import batch

                with batch() as state:
                    if state["status"] != "idle":
                        state["acknowledged"] = state.get("acknowledged", 0) + 1
                        state["last_ack"] = time.time()
            if options["once"]:
                return
            if not routed:
                time.sleep(1)
