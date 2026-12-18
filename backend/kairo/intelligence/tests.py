import json
from unittest import TestCase
from unittest.mock import Mock

import requests

from .evaluate import cases, challenge, evaluate
from .ollama import classify, review_reason, validate


class ProposalTests(TestCase):
    def setUp(self):
        self.data = {name: data for name, data, _ in cases()}

    def test_sent_attribution(self):
        data = self.data["sent"]
        self.assertNotIn("Rejected", json.dumps(data))
        for label, evidence in [
            ("candidate_reply", "Rejected"),
            ("rejection", "I confirm."),
            ("offer", "Interview"),
        ]:
            with self.assertRaises(ValueError):
                validate(json.dumps({"label": label, "evidence": evidence}), data)
        self.assertEqual(
            validate('{"label":"candidate_reply","evidence":"I confirm."}', data),
            "candidate_reply",
        )

    def test_unsupported_output(self):
        for content in [
            "{",
            "[]",
            "{}",
            '{"label":"offer","evidence":""}',
            '{"label":"invented","evidence":"Offer"}',
            '{"label":"offer","evidence":"Offer","send":true}',
        ]:
            with self.assertRaises(ValueError):
                validate(content, self.data["offer"])

    def test_known_ambiguities(self):
        for name in ("mixed", "injection", "untrusted", "forward"):
            self.assertTrue(review_reason(self.data[name]))
        self.assertIsNone(review_reason(self.data["invitation"]))

    def test_limits(self):
        client = Mock()
        with self.assertRaises(ValueError):
            classify(client, "qwen3:4b", {"subject": "x" * 4000})
        client.post.assert_not_called()
        client.post.return_value.json.return_value = {
            "done": True,
            "done_reason": "length",
            "message": {"content": "{}"},
        }
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            classify(client, "qwen3:4b", self.data["offer"])

    def test_outage_is_scored_as_failure(self):
        client = Mock()
        client.get.return_value.json.return_value = {
            "models": [{"name": "qwen3:4b", "digest": "fake"}]
        }
        client.post.side_effect = requests.Timeout()
        report = evaluate(client, "qwen3:4b", "challenge")
        self.assertEqual(report["total"], len(list(challenge())))
        self.assertEqual(report["correct"], 2)
        self.assertEqual(client.post.call_count, 8)
        self.assertNotIn("Saturday dinner", json.dumps(report))
