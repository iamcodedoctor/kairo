"""Use synthetic credentials and mock the HTTP boundary before any provider calls."""

import base64
import json
import secrets
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from django.core.management import call_command
from django.test import TransactionTestCase
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.work.models import Job, JobStatus

from . import google
from .management.commands.runsubscriber import Pull, route
from .models import Communication, Credential, Mailbox
from .providers import HistoryExpired, Revoked, Throttled
from .sync import step
from .views import save_connection


class GoogleTests(TransactionTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        key = folder / "key"
        key.write_bytes(secrets.token_bytes(32))
        client = folder / "client"
        override = self.settings(
            GOOGLE_CLIENT_FILE=str(client),
            MAIL_KEY_FILE=str(key),
            GOOGLE_ORIGIN="http://testserver",
        )
        override.enable()
        self.addCleanup(override.disable)
        client.write_text(
            json.dumps(
                {
                    "web": {
                        "project_id": google.settings.GOOGLE_PROJECT,
                        "client_id": "test-id",
                        "client_secret": "test-secret",
                        "redirect_uris": [google.redirect_uri()],
                    }
                }
            )
        )
        self.owner = User.objects.create_user("gmail")
        self.client.force_login(self.owner)
        self.local = "/api/v1/mailbox/"
        self.tokens = {
            "access": "sample-access",
            "refresh": "sample-refresh",
            "expires": timezone.now().timestamp() + 300,
        }
        self.email = "person@example.org"
        self.identity = google.identity(self.email)
        self.http = patch(
            "kairo.mailbox.google.requests.request",
            side_effect=AssertionError("unexpected external request"),
        )
        self.http.start()
        self.addCleanup(self.http.stop)

    def connect(self):
        response = self.client.post(self.local + "connect/", {"days": 7})
        self.assertEqual(response.status_code, 200)
        query = parse_qs(urlsplit(response.json()["url"]).query)
        self.assertEqual(query["scope"], [google.SCOPE])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        return {"code": "test-code", "state": query["state"][0]}

    def test_login_and_replay(self):
        args = self.connect()
        with patch.object(
            google,
            "request",
            side_effect=[
                {
                    "access_token": "sample-access",
                    "refresh_token": "sample-refresh",
                    "expires_in": 3600,
                },
                {"emailAddress": self.email},
            ],
        ) as transport:
            response = self.client.get(self.local + "callback/", args)
            self.assertEqual(response.url, "/settings?gmail=connected")
            self.assertIn("code_verifier", transport.call_args_list[0].kwargs["data"])
            self.assertEqual(
                self.client.get(self.local + "callback/", args).url,
                "/settings?gmail=failed",
            )
            self.assertEqual(transport.call_count, 2)
        with owner_scope(self.owner.pk):
            cred = Credential.objects.get()
            self.assertNotIn(b"sample", bytes(cred.ciphertext))
            self.assertEqual(
                google.unseal(cred.mailbox, cred)["refresh"], "sample-refresh"
            )
        self.assertFalse(Credential.objects.exists())
        status = self.client.get(self.local)
        self.assertEqual(status.json()["state"], "active")
        self.assertNotIn(b"sample", status.content)
        self.assertNotIn(self.email.encode(), status.content)
        other = User.objects.create_user("other")
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.local).status_code, 204)
        with owner_scope(other.pk):
            self.assertFalse(Credential.objects.exists())

    def test_automatic_connection_tracks_selected_history(self):
        with self.settings(AUTO_WORKERS=True, SHADOW_OWNER=""):
            save_connection(self.owner, self.identity, 7, self.tokens)
            with owner_scope(self.owner.pk):
                box = Mailbox.objects.get(owner=self.owner)
                self.assertEqual(box.tracking_since, box.created_at)
                self.assertEqual(box.start, box.created_at - timedelta(days=7))
                self.assertFalse(box.automation_paused)

    def test_manual_sync_activity(self):
        save_connection(self.owner, self.identity, 7, self.tokens)
        self.assertEqual(
            self.client.post(self.local, {"action": "sync"}).status_code, 204
        )
        self.assertEqual(self.client.get(self.local).json()["sync_activity"], "queued")
        with owner_scope(self.owner.pk):
            jobs = Job.objects.filter(owner=self.owner, job_type="mailbox.sync")
            jobs.update(available_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(self.local).json()["sync_activity"], "delayed")
        with owner_scope(self.owner.pk):
            jobs.update(
                status=JobStatus.RUNNING,
                lease_token=secrets.token_hex(16),
                lease_expires_at=timezone.now() + timedelta(minutes=1),
            )
        self.assertEqual(self.client.get(self.local).json()["sync_activity"], "running")

    def test_wrong_state(self):
        args = self.connect()
        args["state"] = "wrong"
        self.assertEqual(
            self.client.get(self.local + "callback/", args).url,
            "/settings?gmail=failed",
        )
        with owner_scope(self.owner.pk):
            self.assertFalse(Mailbox.objects.exists())

    def test_controls(self):
        save_connection(self.owner, self.identity, 7, self.tokens)
        for action in ["pause", "resume", "pause_automation", "resume_automation"]:
            self.assertEqual(
                self.client.post(self.local, {"action": action}).status_code, 204
            )
        with patch.object(google, "request", return_value={}) as transport:
            self.assertEqual(
                self.client.post(self.local, {"action": "disconnect"}).status_code, 204
            )
            self.assertEqual(transport.call_count, 2)
        with owner_scope(self.owner.pk):
            self.assertFalse(Credential.objects.exists())
            self.assertEqual(Mailbox.objects.get().state, "disconnected")

    def worker(self):
        call_command(
            "runworker", "--owner", str(self.owner.pk), "--queue", "sync", "--once"
        )

    def test_sync_and_pull(self):
        save_connection(self.owner, self.identity, 7, self.tokens)
        now = int(timezone.now().timestamp() * 1000)
        item = {
            "id": "m1",
            "threadId": "t1",
            "labelIds": ["SENT"],
            "internalDate": str(now - 100000),
        }
        raw = base64.urlsafe_b64encode(b"Subject: Test\r\n\r\nhello").decode()
        with patch.object(
            google,
            "request",
            side_effect=[
                {"historyId": "11", "expiration": str(now + 604800000)},
                {"messages": [{"id": "m1"}]},
                item,
                {"historyId": "12", "history": [{"labelsAdded": [{"message": item}]}]},
                item,
                dict(item, raw=raw),
            ],
        ) as transport:
            self.worker()
            self.worker()
            self.assertEqual(transport.call_count, 6)
        self.assertEqual(self.client.get(self.local).json()["counts"], {"ready": 1})
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().cursor, "12")
            self.assertTrue(Communication.objects.get().sent)
        feed = Pull.__new__(Pull)
        hint = base64.b64encode(
            json.dumps({"emailAddress": self.email, "historyId": 14}).encode()
        ).decode()
        feed.call = Mock(
            side_effect=[
                {"receivedMessages": [{"message": {"data": hint}, "ackId": "ack"}]},
                {},
            ]
        )
        self.assertTrue(route(feed, [self.owner.pk]))
        feed.call.assert_called_with("acknowledge", {"ackIds": ["ack"]})
        with owner_scope(self.owner.pk):
            self.assertGreater(
                Mailbox.objects.get().dirty, Mailbox.objects.get().synced
            )

    def test_history_gap_visible_until_rescan_completes(self):
        save_connection(self.owner, self.identity, 7, self.tokens)
        with owner_scope(self.owner.pk):
            box = Mailbox.objects.get()

        provider = Mock(identity=self.identity)
        provider.watch.return_value = google.Watch("11", timezone.now())
        provider.listing.return_value = google.Page(())
        provider.history.side_effect = [
            google.Page((), cursor="12"),
            HistoryExpired(),
            google.Page((), cursor="14"),
        ]

        def advance():
            step(owner=self.owner, mailbox_id=box.pk, provider=provider)
            return self.client.get(self.local).json()

        self.assertFalse(advance()["recovering_history"])
        advance()
        last = advance()["last_success"]
        self.assertIsNotNone(last)
        advance()
        for _ in range(3):
            status = advance()
            self.assertTrue(status["recovering_history"])
            self.assertEqual(status["last_success"], last)
        self.assertFalse(advance()["recovering_history"])

    def test_refresh_and_revoke(self):
        save_connection(self.owner, self.identity, 7, dict(self.tokens, expires=0))
        with owner_scope(self.owner.pk):
            box = Mailbox.objects.get()
        with patch.object(
            google, "request", return_value={"access_token": "new", "expires_in": 200}
        ):
            self.assertEqual(google.Gmail(self.owner, box).access(), "new")
        with patch.object(google, "request", side_effect=Revoked):
            self.worker()
        self.assertEqual(self.client.get(self.local).json()["state"], "revoked")

    def test_provider_errors(self):
        for status, exception in [
            (404, HistoryExpired),
            (429, Throttled),
            (401, Revoked),
        ]:
            with patch("kairo.mailbox.google.requests.request") as transport:
                response = transport.return_value.__enter__.return_value
                response.status_code = status
                response.headers = {}
                response.iter_content.return_value = [b"{}"]
                with self.assertRaises(exception):
                    google.request("GET", google.API + "history")

    def test_debug_rejects_consent(self):
        with self.settings(DEBUG=True):
            self.assertEqual(self.client.post(self.local + "connect/").status_code, 503)

    def test_expiry(self):
        args = self.connect()
        session = self.client.session
        session["gmail_consent"]["expires"] = 0
        session.save()
        self.assertEqual(
            self.client.get(self.local + "callback/", args).url,
            "/settings?gmail=failed",
        )
