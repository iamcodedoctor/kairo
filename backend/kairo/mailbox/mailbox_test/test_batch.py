import base64
import json
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.urls import path

from kairo.accounts.models import User

from .. import google
from ..views import Callback
from . import batch, views
from .generator import TOTAL

urlpatterns = [
    path("test/", views.MailTest.as_view()),
    path("api/v1/mailbox/callback/", Callback.as_view()),
]
MAIL = {
    "subject": "A fictional interview",
    "body": "Hello there",
    "company": "Example",
    "role": "Engineer",
}


@override_settings(
    ROOT_URLCONF=__name__, DEBUG=False, GOOGLE_ORIGIN="http://testserver"
)
class SenderTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        key = Path(root.name) / "key"
        key.write_bytes(bytes(32))
        self.owner = User.objects.create_user("owner")
        self.client.force_login(self.owner)
        self.enterContext(
            self.settings(
                MAIL_KEY_FILE=str(key),
                MAIL_TEST_DIR=root.name,
                MAIL_TEST_OWNER=str(self.owner.pk),
            )
        )
        self.enterContext(patch.object(views, "connected", return_value=True))
        self.enterContext(
            patch.object(
                google,
                "config",
                return_value={"client_id": "test", "client_secret": "secret"},
            )
        )
        self.enterContext(patch.object(batch, "generate", return_value=MAIL))
        self.transport = self.enterContext(patch.object(google, "request"))
        self.sender = "fictionalsender@gmail.com"

    def authorize(self, email=None, size=100):
        response = self.client.post(
            "/test/",
            {
                "action": "authorize",
                "sender": self.sender,
                "size": size,
                "batchId": self.client.get("/test/").json()["batchId"],
            },
            content_type="application/json",
        )
        query = parse_qs(urlsplit(response.json()["url"]).query)
        self.assertIn(batch.SEND, query["scope"][0])
        self.assertNotIn(google.SCOPE, query["scope"][0])
        self.transport.side_effect = [
            {"scope": batch.SEND, "access_token": "private-grant", "expires_in": 3600},
            {"email": email or self.sender, "email_verified": True},
        ]
        result = self.client.get(
            "/api/v1/mailbox/callback/", {"state": query["state"][0], "code": "test"}
        )
        self.transport.side_effect = None
        return result.url

    def test_consent_and_batch(self):
        self.assertEqual(self.authorize(), "/mailbox-test")
        self.assertNotIn(
            "private-grant", (batch.directory() / "batch.json").read_text()
        )
        self.transport.reset_mock()
        self.transport.return_value = {"id": "sent-id"}
        for _ in range(101):
            batch.tick()
        self.assertEqual(TOTAL, 100)
        self.assertEqual(self.transport.call_count, 100)
        raw = base64.urlsafe_b64decode(self.transport.call_args.kwargs["body"]["raw"])
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        self.assertEqual(str(msg["To"]), batch.RECIPIENT)
        self.assertEqual(str(msg["From"]), self.sender)
        self.assertIn("100]", msg.get_content())
        self.assertEqual(self.client.get("/test/").json()["status"], "complete")
        with batch.batch() as state:
            self.assertNotIn("grant", state)

    def test_next_batch_archives_only_after_approval(self):
        batch.start(self.sender, "token", time.time() + 600)
        with batch.batch() as state:
            state.update(status="complete", sent=100, samples=[MAIL] * 100)
            state.pop("grant")
            original = state["id"]
        archive = batch.directory() / "completed" / f"{original}.json"
        self.assertIn("failed", self.authorize("wrong@gmail.com", size=200))
        self.assertFalse(archive.exists())
        self.assertEqual(self.authorize(size=200), "/mailbox-test")
        self.assertEqual(json.loads(archive.read_text())["samples"], [MAIL] * 100)
        current = self.client.get("/test/").json()
        self.assertNotEqual(current["batchId"], original)
        self.assertEqual(
            (current["archived"], current["total"], current["sent"]), (100, 200, 0)
        )
        with self.assertRaises(ValueError):
            batch.start(
                self.sender, "old", time.time() + 600, previous=original, size=200
            )
        self.transport.return_value = {"id": "sent-id"}
        with batch.batch() as state:
            state.update(sent=199, samples=[MAIL] * 199)
        batch.tick()
        self.assertEqual(self.client.get("/test/").json()["status"], "complete")
        self.assertEqual(self.authorize(size=300), "/mailbox-test")
        current = self.client.get("/test/").json()
        self.assertEqual((current["archived"], current["total"]), (300, 300))
        self.assertEqual(len(list(archive.parent.glob("*.json"))), 2)

    def test_reject_unlisted_sizes(self):
        for size in (0, 101, 400, "100", 100.0):
            response = self.client.post(
                "/test/",
                {"action": "authorize", "sender": self.sender, "size": size},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 400)

    def test_wrong_sender_and_owner(self):
        self.assertIn("failed", self.authorize("different@gmail.com"))
        self.assertEqual(self.client.get("/test/").json()["status"], "idle")
        for sender in (batch.RECIPIENT, "bad\nBcc:other@gmail.com"):
            self.assertEqual(
                self.client.post(
                    "/test/", {"action": "authorize", "sender": sender}
                ).status_code,
                400,
            )
        self.client.force_login(User.objects.create_user("other"))
        self.assertEqual(self.client.get("/test/").status_code, 404)

    def test_uncertain_delivery_waits_for_manual_resolution(self):
        batch.start(self.sender, "token", time.time() + 600)
        self.transport.side_effect = google.ProviderError
        batch.tick()
        batch.tick()
        self.assertEqual(self.transport.call_count, 1)
        state = self.client.get("/test/").json()
        self.assertEqual(state["status"], "uncertain")
        self.client.post("/test/", {"action": "delivered", "marker": state["marker"]})
        self.assertEqual(self.client.get("/test/").json()["sent"], 1)

    def test_pause_expiry_and_resume(self):
        batch.start(self.sender, "token", 0)
        self.client.post("/test/", {"action": "pause"})
        batch.tick()
        self.client.post("/test/", {"action": "resume"})
        batch.tick()
        self.transport.assert_not_called()
        self.assertEqual(self.client.get("/test/").json()["status"], "reauthorize")
        self.assertEqual(self.authorize(), "/mailbox-test")
        self.assertEqual(self.client.get("/test/").json()["generated"], 1)

    @override_settings(FOLLOWUP_TEST=True)
    def test_followups_only_after_consent_preserve_thread_and_do_not_repeat(self):
        from ..management.commands.scorefollowups import verify
        from . import followups

        def prepared(*args):
            return {
                "digest": "test",
                "sender": self.sender,
                "titles": {"job": "Oak"},
                "seeds": {},
                "samples": [
                    {
                        **MAIL,
                        "id": str(i),
                        "expected": "job",
                        "refs": [0] if i == 1 else [],
                    }
                    for i in range(78)
                ],
            }

        self.enterContext(patch.object(followups, "prepare", side_effect=prepared))
        self.assertEqual(self.client.get("/test/").json()["total"], 78)
        batch.tick()
        self.transport.assert_not_called()
        self.assertEqual(self.authorize(size=78), "/mailbox-test")
        self.transport.reset_mock()
        self.transport.return_value = {"id": "sent"}
        batch.tick()
        batch.tick()
        self.assertEqual(self.transport.call_count, 1)
        with batch.batch() as state:
            self.assertTrue(state["waiting"])
            msg = BytesParser(policy=policy.default).parsebytes(
                base64.urlsafe_b64decode(self.transport.call_args.kwargs["body"]["raw"])
            )
            msg["Message-ID"] = "<first@example.org>"
            i, rfc, parsed = verify(msg.as_bytes(), state)
            self.assertEqual(i, 0)
            self.assertEqual(parsed["authored"], MAIL["body"])
            msg.replace_header("From", "unknown@example.org")
            self.assertIsNone(verify(msg.as_bytes(), state))
            state["samples"][0]["rfc_id"] = rfc
        batch.tick()
        reply = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(self.transport.call_args.kwargs["body"]["raw"])
        )
        self.assertEqual(reply["In-Reply-To"], "<first@example.org>")
        for _ in range(80):
            batch.tick()
        self.assertEqual(self.transport.call_count, 78)
        self.assertFalse((batch.directory() / "batch.json").exists())
        with batch.batch() as state:
            self.assertEqual(state["status"], "complete")
            self.assertNotIn("grant", state)
            previous = state["id"]
        with self.assertRaises(ValueError):
            batch.start(
                self.sender,
                "token",
                time.time() + 600,
                previous=previous,
                size=78,
                digest="test",
            )
