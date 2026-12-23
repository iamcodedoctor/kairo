from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier

from django.core.management import call_command
from django.db import connections
from django.test import Client, TransactionTestCase
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.mailbox.fakes import message
from kairo.mailbox.models import Communication, Mailbox

from .examples import MESSAGES
from .models import Application, Correction, MailEvent
from .rules import transition
from .timeline import IDENTITY, Conflict, ingest

URL = "/api/v1/applications/"


class TimelineTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("timeline")
        self.other = User.objects.create_user("second")
        self.client.force_login(self.owner)

    def seed(self):
        call_command("timeline_demo", self.owner.username, stdout=StringIO())
        return self.client.get(URL).json()

    def decide(self, claim, operation, **kwargs):
        return self.client.post(
            f"{URL}events/{claim['id']}/",
            {"operation": operation, "version": claim["version"], **kwargs},
            content_type="application/json",
        )

    def source(self, key, thread=None, days=0):
        with owner_scope(self.owner.pk):
            now = timezone.now()
            box, _ = Mailbox.objects.get_or_create(
                owner=self.owner,
                identity=IDENTITY,
                defaults={"state": "disconnected", "start": now, "created_at": now},
            )
            return Communication.objects.create(
                owner=self.owner,
                mailbox=box,
                message_id=key,
                thread_id=thread or key,
                received_at=now - timedelta(days=days),
                state="ready",
            )

    def deliver(self, source, name="receipt", identifier="NS-4812"):
        subject, body = MESSAGES[name]
        body = (
            body.replace("NS-4812", identifier)
            if identifier
            else body.split(" Application ID")[0]
        )
        return ingest(
            owner=self.owner,
            source_id=source.pk,
            revision=1,
            raw=message(subject, body).as_bytes(),
        )

    def test_demo_replay_and_owner_scope(self):
        data = self.seed()
        self.assertEqual(self.seed(), data)
        self.assertEqual(
            {r["role"]: r["stage"] for r in data["records"]},
            {"Platform Engineer": "Interview", "Product Designer": "Acknowledged"},
        )
        self.assertEqual(len(data["claims"]), 4)
        claims = {c["message"]: c for c in data["claims"]}
        self.assertNotEqual(claims["invite"]["thread"], claims["receipt"]["thread"])
        self.assertEqual(
            claims["invite"]["application_id"], claims["receipt"]["application_id"]
        )
        self.assertIsNone(claims["unknown"]["application_id"])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(URL).json()["claims"], [])
        self.assertEqual(
            self.decide(claims["unknown"], "dismiss", versions={}).status_code, 409
        )
        with owner_scope(self.other.pk):
            self.assertFalse(MailEvent.objects.exists())

    def test_preview_reassign_replay_and_undo(self):
        data = self.seed()
        invite = next(c for c in data["claims"] if c["message"] == "invite")
        target = next(r for r in data["records"] if r["role"] == "Product Designer")
        args = {"target": target["id"]}
        preview = self.decide(invite, "assign", **args).json()
        self.assertEqual(len(preview["changes"]), 2)
        self.assertEqual(self.seed(), data)
        self.assertEqual(
            self.decide(invite, "assign", versions={}, **args).status_code, 409
        )
        self.assertEqual(
            self.decide(
                invite, "assign", versions=preview["versions"], **args
            ).status_code,
            200,
        )
        moved = next(c for c in self.seed()["claims"] if c["message"] == "invite")
        self.assertEqual(moved["application_id"], target["id"])
        self.assertTrue(moved["can_undo"])
        self.assertEqual(self.decide(invite, "unlink").status_code, 409)
        self.deliver(self.source("later", days=2), "designer")
        preview = self.decide(moved, "undo").json()
        self.assertEqual(
            self.decide(moved, "undo", versions=preview["versions"]).status_code, 200
        )
        restored = self.seed()
        self.assertEqual(len(restored["claims"]), 5)
        self.assertEqual(
            {r["role"]: r["stage"] for r in restored["records"]},
            {"Platform Engineer": "Interview", "Product Designer": "Acknowledged"},
        )
        with owner_scope(self.owner.pk):
            self.assertEqual(Correction.objects.count(), 2)
        with owner_scope(self.other.pk):
            self.assertFalse(Correction.objects.exists())

    def test_manual_edit_invalidates_preview_and_survives_replay(self):
        data = self.seed()
        invite = next(c for c in data["claims"] if c["message"] == "invite")
        item = next(r for r in data["records"] if r["id"] == invite["application_id"])
        preview = self.decide(invite, "unlink").json()
        item.update(stage="Shortlisted", notes="Corrected by owner")
        self.assertEqual(
            self.client.put(
                URL + item["id"] + "/", item, content_type="application/json"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.decide(invite, "unlink", versions=preview["versions"]).status_code, 409
        )
        preview = self.decide(invite, "unlink").json()
        self.assertEqual(
            self.decide(invite, "unlink", versions=preview["versions"]).status_code, 200
        )
        data = self.seed()
        self.assertEqual(
            next(r for r in data["records"] if r["id"] == item["id"])["stage"],
            "Shortlisted",
        )
        self.assertIsNone(
            next(c for c in data["claims"] if c["id"] == invite["id"])["application_id"]
        )

    def test_dismiss_and_undo(self):
        claim = next(c for c in self.seed()["claims"] if not c["application_id"])
        self.assertEqual(self.decide(claim, "dismiss", versions={}).status_code, 200)
        dismissed = next(c for c in self.seed()["claims"] if c["dismissed"])
        self.assertEqual(self.decide(dismissed, "undo", versions={}).status_code, 200)
        self.assertFalse(any(c["dismissed"] for c in self.seed()["claims"]))

    def test_identifier_thread_time_and_late_delivery(self):
        event = self.deliver(self.source("interview"), "invite")
        older = self.deliver(self.source("early", days=3))
        self.assertEqual(event.application_id, older.application_id)
        self.assertEqual(older.application.stage, "Interview")
        self.assertTrue(self.deliver(self.source("wrong"), identifier="OTHER").reason)
        self.assertTrue(self.deliver(self.source("unknown"), identifier="").reason)
        self.assertTrue(
            self.deliver(self.source("stale", "early", 200), identifier="").reason
        )
        self.assertEqual(
            self.deliver(self.source("reply", "early"), identifier="").application_id,
            event.application_id,
        )

    def test_no_live_or_stale_intake(self):
        src = self.source("changed")
        with owner_scope(self.owner.pk):
            Communication.objects.update(revision=2)
        with self.assertRaises(Conflict):
            self.deliver(src)
        with owner_scope(self.owner.pk):
            Communication.objects.update(revision=1)
            Mailbox.objects.update(identity="google:example")
        with self.assertRaises(Conflict):
            self.deliver(src)

    def test_racing_creations_and_duplicate_delivery(self):
        first = self.source("a")
        second = self.source("b")
        barrier = Barrier(3)

        def race(source):
            try:
                barrier.wait(timeout=10)
                return self.deliver(source).application_id
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(race, [first, second, first]))
        self.assertEqual(len(set(results)), 1)
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.count(), 1)
            self.assertEqual(MailEvent.objects.count(), 2)

    def test_guard_table(self):
        for current, incoming, expected in [
            ("Applied", "Acknowledged", "Acknowledged"),
            ("Acknowledged", "Interview", "Interview"),
            ("Interview", "Acknowledged", "Interview"),
            ("Negotiation", "Interview", "Negotiation"),
            ("Interview", "Rejected", "Rejected"),
            ("Rejected", "Interview", None),
        ]:
            self.assertEqual(transition(current, incoming), expected)

    def test_simultaneous_manual_stage_and_two_deliveries(self):
        original = self.deliver(self.source("start", days=4))
        first = self.source("first", days=2)
        second = self.source("second", days=1)
        client = Client()
        client.force_login(self.owner)
        item = self.client.get(URL).json()["records"][0]
        item["stage"] = "Shortlisted"
        barrier = Barrier(3)

        def race(source):
            try:
                barrier.wait(timeout=10)
                if source:
                    return self.deliver(source, "invite").application_id
                return client.put(
                    URL + item["id"] + "/", item, content_type="application/json"
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=3) as pool:
            a, b, status = pool.map(race, [first, second, None])
        self.assertEqual(a, original.application_id)
        self.assertEqual(b, a)
        self.assertIn(status, (200, 409))
        with owner_scope(self.owner.pk):
            self.assertEqual(MailEvent.objects.count(), 3)
            self.assertEqual(
                Application.objects.get().stage,
                "Shortlisted" if status == 200 else "Interview",
            )

    def fact(
        self,
        key,
        phrase,
        *,
        identifier="A1",
        extra="",
        thread=None,
        sent=False,
        company="Acme",
        days=0,
    ):
        source = self.source(key, thread, days)
        if sent:
            with owner_scope(self.owner.pk):
                Communication.objects.filter(pk=source.pk).update(sent=True)
        body = f"{phrase} for the Developer role at {company}."
        if identifier:
            body += f" Application ID: {identifier}."
        return ingest(
            owner=self.owner,
            source_id=source.pk,
            revision=1,
            raw=message("Update", body + extra).as_bytes(),
        )

    def test_opportunity_progression_conversion_and_multiple_facts(self):
        call_command(
            "timeline_demo", self.owner.username, "--extended", stdout=StringIO()
        )
        data = self.client.get(URL).json()
        self.assertEqual(
            [o["opportunity"] for o in data["opportunities"]], ["Interested"]
        )
        self.assertEqual(len(data["records"]), 4)
        converted = next(i for i in data["records"] if i["company"] == "Ridge Studio")
        self.assertEqual(converted["stage"], "Interview")
        self.assertEqual(
            {
                c["message"]
                for c in data["claims"]
                if c["application_id"] == converted["id"]
            },
            {"lead", "selection"},
        )
        self.assertEqual(
            next(i for i in data["records"] if i["company"] == "River Tools")["stage"],
            "Shortlisted",
        )
        self.assertEqual(
            len([c for c in data["claims"] if c["message"] == "updates"]), 2
        )
        call_command(
            "timeline_demo", self.owner.username, "--extended", stdout=StringIO()
        )
        self.assertEqual(len(self.client.get(URL).json()["claims"]), 10)

    def test_outcomes_attempts_and_reopening(self):
        initial = self.fact(
            "receipt", "We received your application", extra=" Requisition: R1."
        )
        rejected = self.fact("rejected", "We rejected your application")
        self.assertEqual(rejected.application.stage, "Rejected")
        self.assertTrue(self.fact("unknown", "We invite you to interview").reason)
        reopened = self.fact(
            "reopen", "We reopened your application and invite you to interview"
        )
        self.assertEqual(reopened.application_id, initial.application_id)
        self.assertEqual(reopened.application.stage, "Interview")
        self.fact("closed", "We rejected your application")
        second = self.fact(
            "new",
            "We received your new application",
            identifier="A2",
            extra=" Requisition: R1.",
        )
        self.assertIsNotNone(second.application_id)
        self.assertNotEqual(initial.application_id, second.application_id)
        self.assertEqual(
            self.fact(
                "next", "We invite you to interview", identifier="A2"
            ).application_id,
            second.application_id,
        )
        self.assertEqual(self.fact("generic", "Weekly newsletter"), None)

    def test_independent_dates_and_parallel_phases(self):
        self.fact(
            "invite",
            "We invite you to interview",
            extra=" Effective: 2026-01-03T14:30Z.",
        )
        older = self.fact(
            "older",
            "We received your application",
            extra=" Effective: 2026-01-01T12:30Z.",
        )
        self.assertEqual(older.application.stage, "Interview")
        self.assertEqual(older.effective.day, 1)
        self.assertEqual(
            self.fact("task", "Please complete the assessment").application.stage,
            "Interview",
        )
        self.assertEqual(
            self.fact("primary", "The next phase is an assessment").application.stage,
            "Assessment",
        )

    def test_agency_and_namespace(self):
        agency = " Agency: Sky. Recruiter: alex@example.org."
        a = self.fact("client", "We received your application", extra=agency)
        b = self.fact(
            "another", "We received your application", extra=agency, company="Other"
        )
        self.assertNotEqual(a.application_id, b.application_id)
        self.assertTrue(
            self.fact(
                "mixed",
                "We invite you to interview",
                extra=agency,
                company="Other",
                thread="client",
            ).reason
        )
        self.assertTrue(
            self.fact(
                "hidden", "We invite you to interview", company="Undisclosed"
            ).reason
        )
        self.assertTrue(
            self.fact(
                "noid", "We rejected your application", identifier="", thread="client"
            ).reason
        )

    def command(self, event, action, **kwargs):
        claim = {"id": str(event.pk), "version": event.version}
        preview = self.decide(claim, action, **kwargs)
        self.assertEqual(preview.status_code, 200, preview.content)
        result = self.decide(
            claim, action, versions=preview.json()["versions"], **kwargs
        )
        self.assertEqual(result.status_code, 200, result.content)
        with owner_scope(self.owner.pk):
            event.refresh_from_db()

    def test_split_merge_and_compensating_undo(self):
        receipt = self.fact("first", "We received your application")
        invite = self.fact("invite", "We invite you to interview")
        self.command(invite, "split")
        separate = invite.application_id
        self.assertNotEqual(receipt.application_id, separate)
        self.assertTrue(self.fact("conflict", "We shortlisted you").reason)
        self.command(invite, "merge", target=str(receipt.application_id))
        self.assertEqual(len(self.client.get(URL).json()["records"]), 1)
        later = self.fact("later", "We offer you employment")
        self.command(invite, "undo")
        self.assertEqual(invite.application_id, separate)
        with owner_scope(self.owner.pk):
            self.assertEqual(
                Application.objects.get(pk=later.application_id).stage, "Offer Received"
            )
        self.assertEqual(len(self.client.get(URL).json()["records"]), 2)

    def test_review_edit_reject_and_replay(self):
        item = self.fact("first", "We received your application")
        other = self.fact("other", "We invite you to interview", identifier="")
        self.assertTrue(other.reason)
        self.command(
            other, "edit", target=str(item.application_id), corrected_stage="Assessment"
        )
        self.assertEqual(other.stage, "Assessment")
        reply = self.fact(
            "reply", "We invite you to interview", identifier="", thread="other"
        )
        self.assertEqual(reply.application_id, item.application_id)
        self.command(other, "undo")
        self.assertEqual(other.stage, "Interview")
        self.assertIsNone(other.application_id)
        self.command(other, "reject")
        self.assertTrue(other.dismissed)
        self.assertEqual(other.reason, "Rejected proposal")

    def test_source_links_and_stale_evidence(self):
        event = self.fact("a1b2c3", "We received your application")
        with owner_scope(self.owner.pk):
            Mailbox.objects.update(identity="google:synthetic")
        claim = self.client.get(URL).json()["claims"][0]
        self.assertEqual(claim["gmail"], "https://mail.google.com/mail/#all/a1b2c3")
        self.assertTrue(claim["available"])
        with owner_scope(self.owner.pk):
            Communication.objects.filter(pk=event.source_id).update(revision=2)
        stale = self.client.get(URL).json()["claims"][0]
        self.assertEqual(stale["gmail"], "")
        self.assertFalse(stale["available"])
        self.assertFalse(stale["body"])
        self.assertEqual(self.decide(stale, "unlink").status_code, 409)

    def test_batch_undo_detects_changed_dependent_event(self):
        first = self.fact("first", "We received your application")
        second = self.fact("two", "We shortlisted you")
        third = self.fact("three", "We invite you to interview")
        self.command(third, "split", selected=[str(second.pk)])
        with owner_scope(self.owner.pk):
            second.refresh_from_db()
            self.assertEqual(second.application_id, third.application_id)
        self.command(second, "unlink")
        claim = {"id": str(third.pk), "version": third.version}
        self.assertEqual(self.decide(claim, "undo").status_code, 409)
        with owner_scope(self.owner.pk):
            third.refresh_from_db()
            self.assertNotEqual(first.application_id, third.application_id)

    def test_foreign_target_and_conflicting_identifier_merge(self):
        a = self.fact("first", "We received your application")
        b = self.fact("second", "We received your application", identifier="A2")
        self.command(b, "create")
        claim = {"id": str(b.pk), "version": b.version}
        self.assertEqual(
            self.decide(claim, "merge", target=str(a.application_id)).status_code, 409
        )
        with owner_scope(self.other.pk):
            other = Application.objects.create(
                owner=self.other,
                company="Acme",
                role="Developer",
                demo=True,
                timeline_managed=True,
                stage="Applied",
            )
        self.assertEqual(
            self.decide(claim, "assign", target=str(other.pk)).status_code, 409
        )

    def test_subject_and_body_evidence_and_corrected_identity(self):
        source = self.source("notice")
        subject = "Application received \u2013 Platform Engineer at Northstar Labs"
        body = (
            "Hi Sam,\nWe have received your application.\nApplication number: NS-4812"
        )
        event = ingest(
            owner=self.owner,
            source_id=source.pk,
            revision=1,
            raw=message(subject, body).as_bytes(),
        )
        self.assertEqual(event.application.stage, "Acknowledged")
        for field in ("company", "role", "identifier"):
            part, start, end = event.spans[field]
            self.assertEqual(
                {"subject": subject, "body": body}[part][start:end],
                getattr(event, field),
            )
        item = self.client.get(URL).json()["records"][0]
        item["company"] = "Northstar"
        result = self.client.put(
            URL + item["id"] + "/", item, content_type="application/json"
        )
        self.assertEqual(result.status_code, 200)
        self.assertTrue(self.deliver(self.source("unexpected"), "invite").reason)
        with owner_scope(self.owner.pk):
            self.assertEqual(Application.objects.count(), 1)

    def test_historical_source_change_blocks_follow_up(self):
        earlier = self.fact("earlier", "We received your application")
        with owner_scope(self.owner.pk):
            Communication.objects.filter(pk=earlier.source_id).update(
                state="unavailable"
            )
        followup = self.fact("followup", "We invite you to interview")
        self.assertIsNone(followup.application_id)
        self.assertEqual(followup.reason, "Source evidence changed")

    def test_terminal_and_manual_transition_guards(self):
        for current, incoming, intent, expected in [
            ("Offer Received", "Negotiation", "primary", "Negotiation"),
            ("Negotiation", "Offer Received", "", "Offer Received"),
            ("Offer Received", "Hired", "", "Hired"),
            ("Closed", "Interview", "reopen", "Interview"),
            ("Withdrawn", "Hired", "", None),
            ("Interview", "Assessment", "", "Interview"),
            ("Interview", "Assessment", "primary", "Assessment"),
            ("New", "Interested", "sent", "Interested"),
            ("Interested", "Interview", "", "Interview"),
            ("Declined", "New", "", None),
        ]:
            self.assertEqual(transition(current, incoming, intent), expected)
