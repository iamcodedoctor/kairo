import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings
from django.urls import path
from rest_framework.test import APIClient

from .board import DEFAULT, describe
from .compare import evidence, run
from .views import HistoryBoard

urlpatterns = [path("board/", HistoryBoard.as_view())]


@override_settings(ROOT_URLCONF=__name__, DEBUG=False, EVAL_OWNER="one")
class BoardTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(override_settings(MAIL_TEST_DIR=directory.name))
        self.folder = Path(directory.name) / "one" / "history-v1"
        self.folder.mkdir(parents=True)
        self.client = APIClient()
        self.client.force_authenticate(SimpleNamespace(pk="one", is_authenticated=True))
        self.messages = [
            {
                "id": k,
                "body": "Oak Engineer",
                "thread": k,
                "subject": "Interview",
                "seed": k == "a",
                "at": str(i),
            }
            for i, k in enumerate("ab")
        ]
        raw = json.dumps(self.messages)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        (self.folder / "messages.json").write_text(raw)
        (self.folder / "cards.json").write_text(
            json.dumps(
                {"a": {"company": "Oak", "role": "Engineer", "events": ["hidden"]}}
            )
        )
        result = run(self.messages, {}, "Rules", None)
        result["summary"] = {"review": 1}
        (self.folder / "comparison.json").write_text(
            json.dumps(
                {"digest": digest, "embedding_seconds": 0, "runs": {DEFAULT: result}}
            )
        )
        self.edit = {"message": "b", "target": "a", "digest": digest, "version": 0}

    def test_isolation(self):
        self.client.force_authenticate(SimpleNamespace(pk="two", is_authenticated=True))
        self.assertEqual(self.client.get("/board/").status_code, 404)
        self.assertEqual(
            self.client.post("/board/", self.edit, format="json").status_code, 404
        )

    def test_correct_refresh_stale_and_reset(self):
        before = self.client.get("/board/")
        self.assertEqual(before["Cache-Control"], "no-store")
        self.assertNotIn("events", before.data["cards"]["a"])
        self.assertIsNone(before.data["messages"][1]["assigned"])
        self.assertEqual(
            self.client.post("/board/", self.edit, format="json").status_code, 200
        )
        current = self.client.get("/board/").data
        self.assertEqual(current["messages"][1]["assigned"], "a")
        self.assertEqual(current["scores"][DEFAULT]["review"], 1)
        self.assertEqual(
            self.client.post("/board/", self.edit, format="json").status_code, 409
        )
        reset = self.client.post(
            "/board/", {**self.edit, "version": 1, "target": None}, format="json"
        )
        self.assertFalse(reset.data["messages"][1]["manual"])

    def test_invalid_target_and_stale_dataset(self):
        for fields in ({"target": "bad"}, {"message": "a"}):
            self.assertEqual(
                self.client.post(
                    "/board/", {**self.edit, **fields}, format="json"
                ).status_code,
                400,
            )
        (self.folder / "messages.json").write_text("[]")
        self.assertEqual(self.client.get("/board/").status_code, 409)

    def test_conflicting_identity(self):
        self.assertIsNone(
            evidence(
                {**self.messages[1], "subject": "Re — Pine | Designer", "thread": "a"},
                {"a": [self.messages[0]]},
            )[0]
        )
        self.assertEqual(
            describe(
                {
                    **self.messages[1],
                    "body": "We need to reschedule your video interview:",
                }
            ),
            "Rescheduled",
        )
