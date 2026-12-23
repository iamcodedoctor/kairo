"""Exercise real queues and persistence with a simulated Gmail transport."""

from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.applications.corrections import correct
from kairo.applications.models import Application, CommitmentRevision, MailEvent
from kairo.applications.rules import Conflict
from kairo.work.models import JobQueue
from kairo.work.registry import execute_job
from kairo.work.services import claim_job

from .fakes import FakeGmail, message
from .models import Communication, Mailbox
from .providers import Reference
from .sync import queue_source
from .views import ShadowInbox


class TrackingTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("tracking")
        self.enterContext(self.settings(SHADOW_OWNER=str(self.owner.pk)))
        now = timezone.now()
        with owner_scope(self.owner.pk):
            self.box = Mailbox.objects.create(
                owner=self.owner, identity="google:test", created_at=now, start=now
            )
        self.gmail = FakeGmail(self.box.identity)
        self.enterContext(
            patch("kairo.mailbox.processing.Gmail", return_value=self.gmail)
        )
        self.predict = self.enterContext(patch("kairo.intelligence.shadow.predict"))
        self.link = self.enterContext(
            patch("kairo.mailbox.processing.shadow_links.suggest", return_value={})
        )
        self.action("enable_tracking")

    def action(self, name):
        request = APIRequestFactory().post("/", {"action": name}, format="json")
        force_authenticate(request, user=self.owner)
        response = ShadowInbox.as_view()(request)
        self.assertIn(response.status_code, [200, 202])
        return response.data

    def work(self, queue):
        job = claim_job(owner=self.owner, queue=queue)
        self.assertIsNotNone(job)
        execute_job(job)

    def deliver(
        self,
        body,
        label="application",
        thread="one",
        defer=False,
        role="Software Engineer",
        company="Google",
    ):
        key = f"{len(self.gmail.mail) + 1:08x}"
        now = timezone.now()
        raw = message("Application update", body).as_bytes()
        self.gmail.put(Reference(key, thread, now, frozenset()), raw)
        self.predict.return_value = {
            "label": label,
            "company": company,
            "role": role,
            "supported": True,
            "unsupported_fields": [],
            "evidence": body[:10],
        }
        with owner_scope(self.owner.pk):
            row = Communication.objects.create(
                owner=self.owner,
                mailbox=self.box,
                message_id=key,
                thread_id=thread,
                received_at=now,
            )
            queue_source(self.owner, self.box, row)
        self.work(JobQueue.SYNC)
        if not defer:
            self.work(JobQueue.INTERPRETATION)
        return row

    def test_receipt_interviews_offer_and_corrections(self):
        self.deliver(
            "Thank you for applying for the Software Engineer position at Google."
        )
        self.deliver(
            "We invite you to interview for the Software Engineer role at Google. Video interview: 2027-05-03T15:00Z",
            "interview",
            thread="new",
        )
        self.deliver(
            "Your interview is confirmed for 2027-05-09T12:00Z.",
            "interview",
            thread="new",
            role="",
            company="",
        )
        offer = self.deliver(
            "We are pleased to offer you the position of Software Engineer at Google. Annual base salary of USD 120,000.",
            "offer",
            "three",
        )
        with owner_scope(self.owner.pk):
            item = Application.objects.get()
            self.assertFalse(item.demo)
            self.assertEqual(item.stage, "Offer Received")
            self.assertEqual(item.events.count(), 4)
            self.assertEqual(
                CommitmentRevision.objects.filter(kind="appointment").count(), 2
            )
            self.assertEqual(
                CommitmentRevision.objects.get(kind="terms").data["low"], "120000"
            )
            event = MailEvent.objects.get(source=offer)
            self.assertFalse(event.excerpt)
            args = {
                "owner": self.owner,
                "event_id": event.pk,
                "version": event.version,
                "action": "unlink",
            }
            preview = correct(**args)
            correct(**args, versions=preview["versions"])
            item.refresh_from_db()
            self.assertEqual(item.stage, "Interview")
            demo = Application.objects.create(
                owner=self.owner,
                company="Google",
                role="Engineer",
                stage="Applied",
                demo=True,
                timeline_managed=True,
            )
            with self.assertRaises(Conflict):
                correct(
                    owner=self.owner,
                    event_id=event.pk,
                    version=2,
                    action="approve",
                    target=demo.pk,
                )
        self.client.force_login(self.owner)
        result = self.client.get("/api/v1/applications/").json()
        self.assertEqual(len(result["claims"]), 4)
        self.assertTrue(all(not c["demo"] and c["gmail"] for c in result["claims"]))

    def test_review_disagreement_and_no_outcome_on_weak_evidence(self):
        self.deliver(
            "We received your application for the Software Engineer role at Google."
        )
        self.deliver(
            "We will not move forward with your Software Engineer application at Google.",
            "rejection",
        )
        self.link.return_value = {"target": "job/wrong"}
        self.deliver(
            "We invite you to interview for the Software Engineer role at Google.",
            "interview",
        )
        self.deliver(
            "We received your application for the Software Engineer role at Google. However this position is on hold."
        )
        self.deliver("Your newsletter is here.", "unrelated")
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.get().stage, "Acknowledged")
            self.assertEqual(MailEvent.objects.filter(application=None).count(), 3)

    def test_switch_fences_inflight_then_explicit_backfill(self):
        self.deliver(
            "Thank you for applying for the Software Engineer position at Google.",
            defer=True,
        )
        self.action("disable_tracking")
        self.action("enable_tracking")
        self.work(JobQueue.INTERPRETATION)
        with owner_scope(self.owner.pk):
            self.assertFalse(Application.objects.exists())
        self.assertEqual(self.action("track_previous")["queued"], 1)
        self.work(JobQueue.INTERPRETATION)
        self.assertEqual(self.action("track_previous")["queued"], 0)
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.get().stage, "Acknowledged")
            self.assertEqual(MailEvent.objects.count(), 1)

    def test_replay_preserves_manual_changes_and_does_not_duplicate(self):
        from .interpretation import queue

        source = self.deliver(
            "We received your application for the Software Engineer role at Google."
        )
        with owner_scope(self.owner.pk):
            card = Application.objects.get()
            card.manual_at = timezone.now()
            card.manual_stage = card.stage = "Interview"
            card.save()
            source.refresh_from_db()
            self.box.refresh_from_db()
            queue(self.owner, self.box, source)
        self.work(JobQueue.INTERPRETATION)
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.get().stage, "Interview")
            self.assertEqual(MailEvent.objects.count(), 1)

    def test_assessment_and_ambiguous_second_job(self):
        self.deliver(
            "We received your application for the Software Engineer role at Google."
        )
        self.deliver(
            "Please complete the assessment for the Software Engineer role at Google by 2027-06-01T12:00Z.",
            "assessment",
        )
        self.deliver(
            "We received your application for the Product Designer role at Google.",
            role="Product Designer",
        )
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.get().stage, "Assessment")
            self.assertEqual(
                CommitmentRevision.objects.get().data["start"], "2027-06-01T12:00Z"
            )
            self.assertEqual(
                MailEvent.objects.get(application=None).reason, "Conflicting identity"
            )

    def test_no_new_tracking_after_disable_and_resume(self):
        from .interpretation import defer, resume_deferred

        self.deliver(
            "Thank you for applying for the Software Engineer position at Google.",
            defer=True,
        )
        with owner_scope(self.owner.pk):
            defer(self.box)
        self.action("disable_tracking")
        with owner_scope(self.owner.pk):
            self.box.refresh_from_db()
            resume_deferred(self.owner, self.box)
        self.work(JobQueue.INTERPRETATION)
        self.work(JobQueue.INTERPRETATION)
        with owner_scope(self.owner.pk):
            self.assertFalse(MailEvent.objects.exists())

    def test_resume_and_enable_does_not_backfill(self):
        self.action("disable_tracking")
        with owner_scope(self.owner.pk):
            Mailbox.objects.filter(pk=self.box.pk).update(automation_paused=True)
        earlier = self.deliver(
            "Thank you for applying for the Software Engineer position at Google.",
            defer=True,
        )
        self.assertTrue(self.action("resume_tracking")["tracking"])
        self.work(JobQueue.INTERPRETATION)
        with owner_scope(self.owner.pk):
            earlier.refresh_from_db()
            self.box.refresh_from_db()
            self.assertFalse(self.box.automation_paused)
            self.assertEqual(earlier.shadow["state"], "done")
            self.assertFalse(MailEvent.objects.exists())
        self.deliver(
            "Thank you for applying for the Software Engineer position at Google."
        )
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.get().events.count(), 1)
