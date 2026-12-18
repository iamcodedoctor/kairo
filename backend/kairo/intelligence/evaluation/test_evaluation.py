import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from django.urls import path
from rest_framework.test import APIClient

from .audit import schedule
from .dataset import digest, read, split
from .metrics import guarded, summarize
from .runner import predict, run
from .views import Evaluation

urlpatterns = [path("eval/", Evaluation.as_view())]
ROW = {
    "id": "fixture",
    "subject": "Interview",
    "body": "Meet River for the Engineer role",
    "expected": "interview",
    "company": "River",
    "role": "Engineer",
    "scenario": "hidden",
}
VALID = {
    "label": "interview",
    "company": "River",
    "role": "Engineer",
    "evidence": "Meet River",
}


class BenchTests(SimpleTestCase):
    def test_schedule_keeps_uncertainty(self):
        details = schedule("Monday, 2026\u201112\u201125 at 10:30 AM PST")
        self.assertEqual(
            details,
            {
                "dates": ["2026-12-25"],
                "times": ["10:30 AM"],
                "zones": ["PST"],
                "warnings": ["weekday mismatch"],
            },
        )
        self.assertEqual(schedule("Friday, 25 December 2026")["warnings"], [])
        self.assertEqual(schedule("February 30, 2026")["warnings"], ["invalid date"])
        self.assertEqual(schedule("next Friday")["dates"], [])

    def test_group_split(self):
        rows = [
            dict(ROW, id=str(i), company=str(chr(97 + i)), body=chr(97 + i) * 5)
            for i in range(12)
        ]
        rows[1]["company"] = rows[0]["company"]
        rows[2]["body"] = rows[3]["body"] = (
            "hello there this is an identical template for all roles"
        )
        bins = split(rows)
        lookup = {r["id"]: s for s, group in bins.items() for r in group}
        self.assertEqual(len(lookup), 12)
        self.assertEqual(lookup["0"], lookup["1"])
        self.assertEqual(lookup["2"], lookup["3"])
        self.assertEqual(split(rows), bins)

    def test_manifest_minimization(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            raw = dict(ROW, sender_message_id="secret", marker="private")
            (folder / "batch.json").write_text(
                json.dumps({"status": "complete", "sent": 2, "samples": [raw, raw]})
            )
            rows = read(folder)
            self.assertEqual(len(rows), 1)
            self.assertNotIn("marker", rows[0])
            self.assertNotIn("sender_message_id", rows[0])
            self.assertEqual(rows[0]["id"], digest([ROW["subject"], ROW["body"]]))

    def test_no_answer_in_prompt_and_evidence_check(self):
        client = Mock()
        client.post.return_value.json.return_value = {
            "done_reason": "stop",
            "message": {
                "content": json.dumps(
                    dict(VALID, evidence="invented", company="fiction")
                )
            },
        }
        p = predict(client, "qwen3:4b", "v1", ROW)
        message = client.post.call_args.kwargs["json"]["messages"][-1]
        self.assertEqual(set(json.loads(message["content"])), {"subject", "body"})
        self.assertFalse(p["supported"])
        self.assertEqual(p["unsupported_fields"], ["company"])
        report = summarize([ROW], {"fixture": p})
        self.assertEqual(report["accuracy"], 0)
        self.assertEqual(report["counts"]["raw_correct"], 1)
        self.assertIsNone(report["classes"]["interview"]["precision"])

    def test_postprocessing_is_blind_and_keeps_errors(self):
        row = {"body": "We reviewed both the Designer and Engineer applications."}
        prediction = {**VALID, "label": "offer"}
        self.assertEqual(guarded(row, prediction)["label"], "review")
        self.assertEqual(
            guarded({"body": "Thank you for reviewing my application."}, prediction)[
                "label"
            ],
            "candidate_reply",
        )
        self.assertEqual(guarded(row, {"error": "timeout"}), {"error": "timeout"})
        self.assertEqual(prediction["label"], "offer")

    def test_failure_and_wrong_outcome(self):
        result = summarize(
            [ROW, dict(ROW, id="other")],
            {
                "fixture": {"error": "timeout"},
                "other": dict(VALID, supported=True, label="offer"),
            },
        )
        self.assertEqual(result["counts"]["invalid"], 1)
        self.assertEqual(result["counts"]["unsafe_terminal"], 1)
        self.assertEqual(result["classes"]["interview"]["recall"], 0)

    def test_resume_by_digest(self):
        with (
            TemporaryDirectory() as tmp,
            patch(__package__ + ".runner.load", return_value={"development": [ROW]}),
            patch(__package__ + ".runner.local_client") as client,
            patch(__package__ + ".runner.predict", return_value=VALID.copy()) as infer,
        ):
            tags = client.return_value.__enter__.return_value.get.return_value.json
            tags.return_value = {"models": [{"name": "qwen3:4b", "digest": "v1"}]}
            for _ in range(2):
                run(Path(tmp), "qwen3:4b", "development")
            self.assertEqual(infer.call_count, 1)
            tags.return_value = {"models": [{"name": "qwen3:4b", "digest": "v2"}]}
            run(Path(tmp), "qwen3:4b", "development")
            self.assertEqual(infer.call_count, 2)

    @override_settings(
        ROOT_URLCONF=__name__, EVAL_OWNER="owner", DEBUG=False, MAIL_TEST_DIR="/unused"
    )
    def test_owner_only_and_allowlist(self):
        client = APIClient()
        client.force_authenticate(user=Mock(pk="other"))
        self.assertEqual(client.get("/eval/").status_code, 404)
        client.force_authenticate(user=Mock(pk="owner"))
        self.assertEqual(client.post("/eval/", {"model": "external"}).status_code, 400)
        with patch(__package__ + ".views.load", return_value={"development": [ROW]}):
            self.assertEqual(client.get("/eval/").json()["splits"], {"development": 1})
