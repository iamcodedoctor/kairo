from unittest import TestCase

from .history import metrics, replay, retrieve


def mail(key, text, day, seed=False, thread=None):
    return {
        "id": key,
        "subject": "",
        "body": text,
        "at": day,
        "seed": seed,
        "thread": thread,
    }


class HistoryTests(TestCase):
    def test_disambiguate_same_company_and_role_collisions(self):
        pool = {
            k: [mail(k, v, 0)]
            for k, v in {
                "a": "Oak Designer",
                "b": "Oak Analyst",
                "c": "Elm Analyst",
            }.items()
        }
        self.assertEqual(
            retrieve(mail("x", "Oak Analyst screening", 1), pool, 1), ["b"]
        )

    def test_replay_uses_only_past_decisions_and_keeps_review_separate(self):
        messages = [
            mail("a", "Analyst", 0, True, "thread"),
            mail("b", "Designer", 0, True),
            mail("c", "Congratulations", 1, thread="thread"),
            mail("d", "Unsure", 2),
            mail("e", "Hiring", 3),
        ]
        sizes = []

        def decide(m, options):
            sizes.append(sum(map(len, options)))
            return 1 if m["id"] == "c" else 0

        results = replay(messages[::-1], decide)
        self.assertEqual(sizes, [2, 3, 3])
        self.assertEqual(results["c"]["selected"], "a")
        summary = metrics(results, {"c": "a", "d": "b", "e": "b"})
        self.assertEqual(
            (summary["correct"], summary["review"], summary["wrong"]), (1, 2, 0)
        )
        with self.assertRaises(ValueError):
            metrics(results, {})

    def test_reply_and_subject_outweigh_generic_body(self):
        pool = {
            "a": [mail("a", "Oak Designer", 0, True, "oak")],
            "b": [
                mail("b", "Elm Analyst planning interview final panel", 0, True, "elm")
            ],
        }
        incoming = mail("x", "planning interview final panel", 1)
        incoming["subject"] = "Oak Designer"
        self.assertEqual(retrieve(incoming, pool)[0], "a")
        incoming["thread"] = "elm"
        self.assertEqual(retrieve(incoming, pool)[0], "b")

    def test_mislink_counts_against_entire_history(self):
        results = {"m": {"candidates": ["a", "b"], "selected": "b"}}
        self.assertEqual(metrics(results, {"m": "a"})["wrong"], 1)
