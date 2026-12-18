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
