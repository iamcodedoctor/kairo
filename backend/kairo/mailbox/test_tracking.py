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
        mime=None,
        received_at=None,
    ):
        key = f"{len(self.gmail.mail) + 1:08x}"
        now = received_at or timezone.now()
        raw = (mime or message("Application update", body)).as_bytes()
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

    def test_first_interview_with_missing_role_and_attachments(self):
        invite = message(
            "Interview Invitation : Acme Candidate : Pat",
            "We appreciate your interest in ACME. Please treat this mail as confirmation for a Microsoft Teams discussion.",
        )
        invite.add_alternative(
            "BEGIN:VCALENDAR\nMETHOD:REQUEST\nBEGIN:VEVENT\nUID:demo\nSUMMARY:Interview\nDTSTART:20270110T100000Z\nEND:VEVENT\nEND:VCALENDAR",
            subtype="calendar",
        )
        invite.add_attachment(
            b"ignored", maintype="application", subtype="pdf", filename="info.pdf"
        )
        self.deliver("", mime=invite)
        with owner_scope(self.owner.pk):
            item = Application.objects.get()
            self.assertEqual(
                (item.company, item.role, item.stage), ("Acme", "", "Interview")
            )
            self.assertEqual(CommitmentRevision.objects.count(), 1)

    def test_screening_without_earlier_receipt(self):
        body = "Thank you for applying for the Software Engineer position at NORTHSTAR. As part of our initial screening, we have some questions."
        self.deliver(
            body,
            "review",
            mime=message(
                "North Star: Software Engineer Application \u2013 Initial Screening Questions",
                body,
            ),
        )
        with owner_scope(self.owner.pk):
            item = Application.objects.get()
            self.assertEqual(
                (item.company, item.role, item.stage),
                ("North Star", "Software Engineer", "Acknowledged"),
            )
            self.assertEqual(item.events.get().family, "screening")

    def test_cancelled_invitation_never_starts_card(self):
        body = "We appreciate your interest in ACME. Confirmation for a Teams discussion. Your interview has been cancelled."
        self.deliver(
            body,
            "review",
            mime=message("Interview Invitation: Acme Candidate: Pat", body),
        )
        with owner_scope(self.owner.pk):
            self.assertFalse(Application.objects.exists())

    def test_recheck_only_replaces_pristine_review_once(self):
        body = "Thank you for applying for the Software Engineer position at NORTHSTAR. If selected, complete the assessment."
        mime = message(
            "North Star: Software Engineer Application - Initial Screening Questions",
            body,
        )
        with patch("kairo.intelligence.shadow.confirmed_notice", return_value=None):
            self.deliver(body, "review", mime=mime)
        with owner_scope(self.owner.pk):
            event = MailEvent.objects.get()
            self.assertFalse(event.application_id)

        def check():
            request = APIRequestFactory().post(
                "/", {"action": "recheck", "event": str(event.pk)}, format="json"
            )
            force_authenticate(request, user=self.owner)
            return ShadowInbox.as_view()(request)

        with patch("kairo.mailbox.review.Gmail", return_value=self.gmail):
            self.assertEqual(check().data, {"tracking": "Recorded"})
            self.assertEqual(check().status_code, 409)
        with owner_scope(self.owner.pk):
            self.assertEqual(MailEvent.objects.get().pk, event.pk)
            self.assertEqual(Application.objects.get().company, "North Star")

    def test_history_is_bounded_and_does_not_import(self):
        from datetime import timedelta

        from .review import earlier

        self.deliver(
            "We received your application for the Software Engineer role at Google."
        )
        with owner_scope(self.owner.pk):
            event = MailEvent.objects.select_related("source").get()
            with patch("kairo.mailbox.review.Gmail") as provider:
                provider.call.return_value = {"messages": [{}, {}, {}]}
                provider.metadata.side_effect = [
                    Reference("abc", "one", event.effective - timedelta(days=d))
                    for d in (3, 91, -1)
                ]
                rows = earlier(provider, event)
                self.assertEqual(len(rows), 1)
                self.assertTrue(rows[0]["same_thread"])
                self.assertIn(
                    "from:team@example.org", provider.call.call_args.kwargs["q"]
                )
                self.assertEqual(Communication.objects.count(), 1)

    def test_same_sender_and_thread_can_fill_a_missing_role(self):
        invite = message(
            "Interview confirmation with Acme", "Your interview is confirmed with Acme."
        )
        self.deliver("", mime=invite)
        self.deliver(
            "We received your application for the Software Engineer role at Acme.",
            company="Acme",
        )
        with owner_scope(self.owner.pk):
            item = Application.objects.get()
            self.assertEqual(
                (item.role, item.stage), ("Software Engineer", "Interview")
            )
            self.assertEqual(item.events.count(), 2)

    def test_partial_interview_does_not_guess_between_roles(self):
        self.deliver(
            "We received your application for the Software Engineer role at Acme.",
            company="Acme",
        )
        self.deliver(
            "",
            thread="other",
            mime=message(
                "Interview confirmation with Acme",
                "Your interview is confirmed with Acme.",
            ),
        )
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.get().stage, "Acknowledged")
            self.assertEqual(
                MailEvent.objects.get(application=None).reason,
                "Confirm which role this interview concerns",
            )

    def test_first_contact_creates_active_overview_cards(self):
        self.deliver(
            "We invite you to interview at Acme.", "interview", company="Acme", role=""
        )
        self.deliver(
            "Please complete the assessment for the Software Engineer role at Orbit.",
            "assessment",
            company="Orbit",
            thread="two",
        )
        self.deliver(
            "We received your application at Delta.",
            company="Delta",
            role="",
            thread="three",
        )
        self.client.force_login(self.owner)
        data = self.client.get("/api/v1/applications/").json()
        self.assertCountEqual(
            [(r["company"], r["stage"]) for r in data["records"] if not r["archived"]],
            [("Acme", "Interview"), ("Orbit", "Assessment"), ("Delta", "Acknowledged")],
        )
        self.assertTrue(all(c["application_id"] for c in data["claims"]))

    def test_initial_import_tracks_mail_predating_activation(self):
        from datetime import timedelta

        now = timezone.now()
        with self.settings(AUTO_WORKERS=True, SHADOW_OWNER=""):
            with owner_scope(self.owner.pk):
                self.box.start = now - timedelta(days=7)
                self.box.tracking_since = now
                self.box.save()
            invite = message(
                "Interview Invitation : Acme Candidate : Pat",
                "We appreciate your interest in Acme. Confirmation for a Teams discussion.",
            )
            invite.add_attachment(b"ignored", maintype="application", subtype="pdf")
            screening = message(
                "North Star: Software Engineer Application - Initial Screening Questions",
                "Thank you for applying for the Software Engineer position at NORTHSTAR.",
            )
            self.deliver("", mime=invite, received_at=now - timedelta(days=1))
            self.deliver(
                "", mime=screening, thread="two", received_at=now - timedelta(days=2)
            )
            self.predict.assert_not_called()
            with owner_scope(self.owner.pk):
                self.assertCountEqual(
                    Application.objects.values_list("company", "stage"),
                    [("Acme", "Interview"), ("North Star", "Acknowledged")],
                )
