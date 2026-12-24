import json
from unittest.mock import patch

import requests
from django.test import TransactionTestCase
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.applications.models import Application
from kairo.intelligence.shadow import interpret
from kairo.work.models import Job, JobQueue
from kairo.work.recovery import RetryLater
from kairo.work.registry import execute_job
from kairo.work.services import claim_job

from . import interpretation
from .fakes import fixtures
from .models import Communication, Mailbox
from .parsing import normalize
from .processing import reprocess
from .providers import Revoked
from .scheduling import schedule
from .sync import connect_fake, queue_source

PREDICTION = {
    "label": "application",
    "supported": True,
    "unsupported_fields": [],
    "company": "",
    "role": "",
    "evidence": "Thank you",
}


class ShadowTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("shadow")
        self.box = connect_fake(owner=self.owner, identity="fake:demo")
        self.enterContext(self.settings(SHADOW_OWNER=str(self.owner.pk)))
        self.provider = fixtures(self.box.created_at)
        self.enterContext(
            patch("kairo.mailbox.processing.fixtures", return_value=self.provider)
        )
        self.predict = self.enterContext(
            patch("kairo.intelligence.shadow.predict", return_value=PREDICTION)
        )

    def fetch(self, name="application"):
        with owner_scope(self.owner.pk):
            row = Communication.objects.create(
                owner=self.owner,
                mailbox=self.box,
                message_id=name,
                thread_id=name,
                received_at=timezone.now(),
            )
            queue_source(self.owner, self.box, row)
        job = claim_job(owner=self.owner, queue=JobQueue.SYNC)
        execute_job(job)
        execute_job(job)
        return row

    def claim(self):
        return claim_job(owner=self.owner, queue=JobQueue.INTERPRETATION)

    def test_disabled_owner_and_bulk_excluded(self):
        with self.settings(SHADOW_OWNER="somebody-else"):
            self.fetch()
        self.fetch("newsletter")
        self.assertIsNone(self.claim())
        self.predict.assert_not_called()

    def test_replay_and_minimization(self):
        row = self.fetch()
        job = self.claim()
        execute_job(job)
        execute_job(job)
        self.predict.assert_called_once()
        self.assertIsNone(self.claim())
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.shadow["label"], "application")
            self.assertEqual(row.shadow["spans"]["evidence"], ["body", 0, 9])
            self.assertNotIn("Thank you", json.dumps([row.shadow, job.payload]))
            self.assertFalse(Application.objects.exists())

    def test_ineligible_before_inference(self):
        row = self.fetch()
        self.provider.remove("application")
        execute_job(self.claim())
        self.predict.assert_not_called()
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.state, "unavailable")
            self.assertIsNone(row.shadow)

    def test_revocation_stops_inference(self):
        self.fetch()
        self.provider.failure = Revoked()
        execute_job(self.claim())
        self.predict.assert_not_called()
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().state, "revoked")

    def test_pause_fences_inflight_prediction(self):
        row = self.fetch()

        def pause(*args):
            with owner_scope(self.owner.pk):
                Mailbox.objects.update(automation_paused=True)
                interpretation.defer(self.box)
            return PREDICTION

        self.predict.side_effect = pause
        old = self.claim()
        execute_job(old)
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.shadow, {"state": "deferred"})
            Mailbox.objects.update(automation_paused=False)
        schedule(owner=self.owner)
        self.predict.side_effect = None
        execute_job(old)
        self.predict.assert_called_once()
        execute_job(self.claim())
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.shadow["state"], "done")

    def test_new_revision_drops_old_result(self):
        row = self.fetch()

        def replace(*args):
            reprocess(owner=self.owner, mailbox_id=self.box.pk, source_id=row.pk)
            return PREDICTION

        self.predict.side_effect = replace
        execute_job(self.claim())
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.revision, 2)
            self.assertIsNone(row.shadow)

    def test_timeout_does_not_rollback_ingestion(self):
        row = self.fetch()
        self.predict.side_effect = requests.Timeout()
        with self.assertRaises(RetryLater):
            execute_job(self.claim())
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.state, "ready")
            self.assertEqual(row.shadow["state"], "pending")
            self.assertEqual(Job.objects.count(), 2)

    def test_guards(self):
        for name in ("forward", "untrusted", "offer"):
            result = interpret(normalize(self.provider.fetch(name)[1]), sent=False)
            self.assertEqual(result["label"], "review")
        self.predict.assert_not_called()
        self.fetch("sent")
        execute_job(self.claim())
        self.assertNotIn("Rejected", str(self.predict.call_args))
        with owner_scope(self.owner.pk):
            self.assertEqual(
                Communication.objects.get().shadow["reason"], "sent_direction"
            )

    def test_invitation_proposal_is_bound_to_source_revision(self):
        from .fakes import message

        body = (
            "We invite you to interview for the Platform Engineer role at "
            "Northstar Labs. Application ID: NS-4812."
        )
        self.predict.return_value = {
            **PREDICTION,
            "label": "interview",
            "company": "Northstar Labs",
            "role": "Platform Engineer",
            "evidence": "Interview invitation",
        }
        ref, _ = self.provider.fetch("invitation")
        self.provider.put(ref, message("Interview invitation", body).as_bytes())
        row = self.fetch("invitation")
        execute_job(self.claim())
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            proposal = row.shadow["proposal"]
            self.assertEqual(proposal["stage"], "Interview")
            self.assertEqual(proposal["source"], {"id": str(row.pk), "revision": 1})
            self.assertEqual(row.message_id, ref.message_id)
            self.assertFalse(Application.objects.exists())
            for key, value in {
                "company": "Northstar Labs",
                "role": "Platform Engineer",
                "stage": "interview",
                "application_id": "NS-4812",
            }.items():
                part, start, end = row.shadow["spans"][key]
                self.assertEqual(part, "body")
                self.assertEqual(body[start:end], value)
                self.assertNotIn(value, json.dumps(row.shadow["spans"]))

    def test_incomplete_and_conflicting_invitations(self):
        from .fakes import message

        body = "We invite you to interview for the Platform Engineer role at Northstar Labs."
        self.predict.return_value = {
            **PREDICTION,
            "label": "interview",
            "company": "Northstar Labs",
            "role": "Platform Engineer",
            "evidence": "invite you",
        }

        def classify(text):
            return interpret(
                normalize(message("Interview", text).as_bytes()), sent=False
            )

        result = classify(body)
        self.assertIn("proposal", result)
        self.assertNotIn("application_id", result["spans"])
        for text in (
            body.replace(" at Northstar Labs", ""),
            body.replace(" for the Platform Engineer role", ""),
            body + " Application ID: A1. Application ID: B2.",
            body + " We have withdrawn this invitation.",
        ):
            self.assertNotIn("proposal", classify(text))
        self.predict.return_value["role"] = "Engineer"
        self.assertNotIn("proposal", classify(body))
        self.predict.return_value["label"] = "offer"
        self.assertEqual(
            classify(body + " We offer you the Data Analyst job.")["label"], "review"
        )

    def test_google_automatic_match_and_shadow_inbox(self):
        from rest_framework.test import APIRequestFactory, force_authenticate

        from .models import Mailbox
        from .views import ShadowInbox

        with owner_scope(self.owner.pk):
            self.box.identity = "google:test"
            self.box.save(update_fields=["identity"])
            self.provider.identity = self.box.identity
            job = Application.objects.create(
                owner=self.owner, company="Acme", role="Engineer", stage="Applied"
            )
            Application.objects.create(
                owner=self.owner,
                company="Demo",
                role="Tester",
                stage="Applied",
                demo=True,
            )
        fake = self.enterContext(
            patch("kairo.mailbox.processing.Gmail", return_value=self.provider)
        )
        embed = self.enterContext(
            patch(
                "kairo.mailbox.shadow_links.embed",
                side_effect=lambda _client, rows: {row["id"]: [1.0] for row in rows},
            )
        )
        choose = self.enterContext(
            patch("kairo.intelligence.evaluation.compare.choose", return_value=1)
        )
        source = self.fetch()
        execute_job(self.claim())
        self.assertTrue(fake.called and embed.called and choose.called)
        with owner_scope(self.owner.pk):
            source.refresh_from_db()
            self.assertEqual(source.shadow["link"]["target"], "job/" + str(job.pk))
            self.assertEqual(source.shadow["link"]["candidates"], 1)
            self.assertNotIn("Thank you", json.dumps(source.shadow))
            self.assertEqual(Application.objects.get(pk=job.pk).stage, "Applied")

        def request(user, post=False):
            factory = APIRequestFactory()
            req = (
                factory.post("/", {"action": "scan"}, format="json")
                if post
                else factory.get("/")
            )
            force_authenticate(req, user=user)
            return ShadowInbox.as_view()(req)

        self.assertEqual(
            request(self.owner).data["rows"][0]["target"], "Acme · Engineer"
        )
        self.assertEqual(
            request(User.objects.create_user("otherowner")).status_code, 404
        )
        with owner_scope(self.owner.pk):
            Communication.objects.filter(pk=source.pk).update(shadow=None)
        self.assertEqual(request(self.owner, True).data["queued"], 1)
        self.assertEqual(request(self.owner, True).data["queued"], 0)
        with owner_scope(self.owner.pk):
            Mailbox.objects.filter(pk=self.box.pk).update(automation_paused=True)
        self.assertEqual(request(self.owner, True).status_code, 409)

    def test_optional_second_opinion_requires_evidence(self):
        mail = normalize(self.provider.fetch("application")[1])
        with self.settings(CLASSIFIER_FALLBACK=True):
            for supported in (True, False):
                self.predict.side_effect = [
                    {**PREDICTION, "label": "review"},
                    {**PREDICTION, "supported": supported},
                ]
                result = interpret(mail, sent=False)
                self.assertEqual(result["primary_label"], "review")
                self.assertEqual(
                    result["label"], "application" if supported else "review"
                )
                self.assertNotIn("Thank you", str(result))
