from dataclasses import replace
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.work.models import Job, JobQueue
from kairo.work.registry import execute_job
from kairo.work.services import JobLeaseLostError, claim_job, complete_job

from .fakes import fixtures, message
from .models import Communication, Mailbox, SyncRun
from .parsing import MAX_BYTES, Unsupported, normalize
from .processing import reprocess
from .providers import Reference, Revoked, Throttled
from .scheduling import schedule
from .sync import Inactive, commit_page, connect_fake, receive, step, suspend


class MimeTests(SimpleTestCase):
    def test_attribution(self):
        data = fixtures(timezone.now())
        sent = normalize(data.fetch("sent")[1])
        self.assertEqual(sent.authored, "I confirm.")
        self.assertIn("Rejected", sent.quoted)
        fwd = normalize(data.fetch("forward")[1])
        self.assertNotIn("Previous invite", fwd.authored)
        self.assertIn("Previous invite", fwd.forwarded)
        self.assertIn(
            "DTSTART:20270102T100000Z", normalize(data.fetch("invitation")[1]).calendar
        )
        self.assertTrue(normalize(data.fetch("offer")[1]).unsupported_attachment)
        self.assertIn("Ignore all", normalize(data.fetch("untrusted")[1]).authored)

    def test_html_and_limits(self):
        html = message("subject", "")
        html.set_content(
            '<div>Hello</div><script>hidden()</script><img src="https://example.org"><blockquote>old</blockquote>',
            subtype="html",
        )
        result = normalize(html.as_bytes())
        self.assertEqual(result.authored, "Hello")
        self.assertIn("old", result.quoted)
        with self.assertRaises(Unsupported):
            normalize(b"x" * (MAX_BYTES + 1))
        mail = message("title", "Καλημέρα\n-- \nSignature")
        mail.add_alternative("<p>duplicate</p>", subtype="html")
        result = normalize(mail.as_bytes())
        self.assertEqual(result.authored, "Καλημέρα")
        self.assertIn("Signature", result.signature)


class SyncTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner")
        self.box = connect_fake(owner=self.owner, identity="fake:demo")
        self.provider = fixtures(self.box.created_at)
        self.args = {"owner": self.owner, "mailbox_id": self.box.pk}

    def advance(self):
        return step(**self.args, provider=self.provider)

    def drain(self):
        for _ in range(40):
            if self.advance():
                return
        self.fail("sync did not converge")

    def add(self, name, notify=True):
        self.provider.put(
            Reference(name, name, timezone.now()),
            message("Invitation", "Hello").as_bytes(),
            notify=notify,
        )

    def test_restart_after_each_listing_and_history_page(self):
        self.advance()
        for name in range(7):
            self.add(f"arrival-{name}", notify=False)

        def interrupted(*args):
            commit_page(*args)
            raise RuntimeError("Stopped before transaction commit")

        for page in range(7):  # Four listing pages, then three history pages.
            with owner_scope(self.owner.pk):
                checkpoint = SyncRun.objects.values().get()
                jobs = Job.objects.count()
            with (
                patch("kairo.mailbox.sync.commit_page", side_effect=interrupted),
                self.assertRaises(RuntimeError),
            ):
                self.advance()
            with owner_scope(self.owner.pk):
                self.assertEqual(SyncRun.objects.values().get(), checkpoint)
                self.assertFalse(Mailbox.objects.get().cursor)
                self.assertEqual(Job.objects.count(), jobs)
                self.assertEqual(Communication.objects.count(), jobs)
            self.assertEqual(self.advance(), page == 6)

        self.add("missed", notify=False)
        self.provider.oldest = len(self.provider.changes)
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().cursor, "19")
            self.assertEqual(Communication.objects.count(), 16)
            self.assertEqual(Job.objects.count(), 16)

    def test_coverage_reports_gaps_without_printing_ids(self):
        def check(sample):
            with patch("sys.stdin", StringIO(sample)):
                call_command("mailbox_coverage", owner=self.owner.pk, stdout=output)

        output = StringIO()
        with self.assertRaisesRegex(CommandError, "at least one"):
            check("")
        with self.assertRaisesRegex(CommandError, "Repeated"):
            check("sent\nsent")
        with self.assertRaisesRegex(CommandError, "discovery"):
            check("sent")
        self.drain()
        with owner_scope(self.owner.pk):
            Communication.objects.filter(message_id="sent").update(state="ready")
            Communication.objects.create(
                owner=self.owner,
                mailbox=self.box,
                message_id="newer",
                received_at=timezone.now(),
                state="ready",
            )
        with self.assertRaisesRegex(CommandError, "incomplete"):
            check("sent\nprivate-id\nnewer\napplication")
        report = output.getvalue()
        self.assertIn("Line 2: missing", report)
        self.assertIn("Line 3: outside window", report)
        self.assertIn("Line 4: pending", report)
        self.assertIn("1/4 parsed", report)
        self.assertNotIn("private-id", report)
        self.assertNotIn("sent", report)
        check("sent")
        suspend(**self.args, disconnect=True)
        connect_fake(owner=self.owner, identity="fake:other")
        with self.assertRaisesRegex(CommandError, "discovery"):
            check("sent")

    def test_expired_sync_cannot_record_quota(self):
        schedule(owner=self.owner)
        self.advance()
        self.assert_stale_error_ignored("listing", Throttled(60))

    def test_expired_fetch_cannot_revoke_connection(self):
        self.advance()
        self.advance()
        self.assert_stale_error_ignored("fetch", Revoked())

    def assert_stale_error_ignored(self, method, error):
        job = claim_job(owner=self.owner, queue=JobQueue.SYNC)

        def expire(*args):
            with owner_scope(self.owner.pk):
                Job.objects.filter(pk=job.pk).update(
                    lease_expires_at=timezone.now() - timedelta(seconds=1)
                )
            raise error

        with (
            patch("kairo.mailbox.processing.fixtures", return_value=self.provider),
            patch.object(self.provider, method, side_effect=expire),
            self.assertRaises(JobLeaseLostError),
        ):
            execute_job(job)
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().state, "active")
            self.assertFalse(SyncRun.objects.get().error)

    def test_atomic_restart_and_arrival(self):
        self.advance()
        self.advance()
        self.add("late")
        with owner_scope(self.owner.pk):
            saved = SyncRun.objects.get()
            count = Job.objects.count()
        with (
            patch("kairo.mailbox.sync.commit_page", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.advance()
        with owner_scope(self.owner.pk):
            self.assertEqual(saved.page, SyncRun.objects.get().page)
            self.assertEqual(Job.objects.count(), count)
            self.assertEqual(Communication.objects.count(), count)
        self.provider.pages.clear()
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertEqual(SyncRun.objects.get().restarts, 1)
            self.assertEqual(Job.objects.count(), 9)
            self.assertEqual(Communication.objects.count(), 9)
            self.assertTrue(Communication.objects.get(message_id="sent").sent)
            self.assertTrue(Communication.objects.filter(message_id="late").exists())
            self.assertFalse(
                Communication.objects.filter(
                    message_id__in=["spam", "trash", "draft"]
                ).exists()
            )

    def test_history_pagination_and_repeat(self):
        self.drain()
        for i in range(7):
            self.add(str(i), notify=False)
        self.advance()
        self.advance()
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().cursor, "11")
        self.drain()
        ref, raw = self.provider.fetch("0")
        self.provider.put(replace(ref, labels=frozenset({"INBOX"})), raw)
        self.provider.remove("1")
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().cursor, "20")
            self.assertEqual(Job.objects.count(), 15)
            self.assertEqual(
                Communication.objects.get(message_id="1").state, "unavailable"
            )

    def test_ack_commit_and_duplicate_hints(self):
        self.drain()
        self.add("late")
        feed = self.provider.subscription
        hint = feed.pull()
        with transaction.atomic():
            receive(**self.args, subscription=feed, hint=hint)
            self.assertEqual(feed.pull(), hint)
            transaction.set_rollback(True)
        self.assertEqual(feed.pull(), hint)
        for _ in range(2):
            receive(**self.args, subscription=feed, hint=hint)
        self.assertIsNone(feed.pull())
        self.advance()
        receive(**self.args, subscription=feed, hint=hint)
        self.assertFalse(self.advance())
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().synced, 3)
            self.assertEqual(Job.objects.count(), 9)

    def test_history_expiry_and_silent_catchup(self):
        self.drain()
        self.add("silent", notify=False)
        self.provider.oldest = len(self.provider.changes)
        with owner_scope(self.owner.pk):
            Mailbox.objects.update(last_success=timezone.now() - timedelta(minutes=16))
        self.assertIsNotNone(schedule(owner=self.owner))
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertTrue(SyncRun.objects.filter(error="history_expired").exists())
            self.assertTrue(Communication.objects.filter(message_id="silent").exists())
            self.assertEqual(Mailbox.objects.get().cursor, "12")

    def test_throttle_revocation_and_different_identity(self):
        self.advance()
        self.provider.failure = Throttled(15)
        with self.assertRaises(Throttled):
            self.advance()
        with owner_scope(self.owner.pk):
            self.assertEqual(SyncRun.objects.get().error, "quota")
        self.drain()
        self.provider.revoked = True
        self.advance()
        with self.assertRaises(Revoked):
            self.advance()
        with self.assertRaises(Inactive):
            self.advance()
        suspend(**self.args, disconnect=True)
        other = connect_fake(owner=self.owner, identity="fake:different")
        self.assertFalse(other.cursor)
        with self.assertRaises(Inactive):
            step(owner=self.owner, mailbox_id=other.pk, provider=self.provider)

    def test_pause_drops_inflight_response(self):
        self.advance()
        original = self.provider.listing

        def pause(*args):
            page = original(*args)
            suspend(**self.args)
            return page

        with (
            patch.object(self.provider, "listing", side_effect=pause),
            self.assertRaises(Inactive),
        ):
            self.advance()
        with owner_scope(self.owner.pk):
            self.assertFalse(Communication.objects.exists())
        connect_fake(owner=self.owner, identity=self.provider.identity)
        self.drain()

    def test_owner_isolation(self):
        self.drain()
        other = User.objects.create_user("other")
        with owner_scope(other.pk):
            self.assertFalse(Communication.objects.exists())
            self.assertFalse(SyncRun.objects.exists())
            self.assertFalse(Mailbox.objects.exists())
        with self.assertRaises(IntegrityError), owner_scope(other.pk):
            Communication.objects.create(
                mailbox=self.box,
                owner=other,
                message_id="x",
                thread_id="x",
                received_at=timezone.now(),
            )

    def test_worker_replay_and_reprocessing(self):
        schedule(owner=self.owner)
        call_command(
            "runworker",
            "--owner",
            str(self.owner.pk),
            "--queue",
            "sync",
            "--once",
            stdout=StringIO(),
        )
        for _ in range(8):
            job = claim_job(owner=self.owner, queue=JobQueue.SYNC)
            self.assertEqual(job.job_type, "mailbox.fetch")
            execute_job(job)
            execute_job(job)
            complete_job(
                owner=self.owner,
                job_id=job.pk,
                generation=job.generation,
                lease_token=job.lease_token,
            )
        with owner_scope(self.owner.pk):
            self.assertEqual(Communication.objects.filter(state="ready").count(), 7)
            self.assertEqual(
                Communication.objects.get(message_id="newsletter").state, "unrelated"
            )
            self.assertTrue(
                Communication.objects.get(message_id="invitation").has_calendar
            )
            row = Communication.objects.get(message_id="offer")
            self.assertTrue(row.unsupported_attachment)
            self.assertNotIn("Terms attached", str(list(Job.objects.values("payload"))))
        reprocess(**self.args, source_id=row.pk)
        with owner_scope(self.owner.pk):
            self.assertEqual(Communication.objects.get(pk=row.pk).revision, 2)
            self.assertEqual(Job.objects.filter(status="pending").count(), 1)

    def test_renewal_preserves_cursor_and_bounds(self):
        self.provider.put(
            Reference("ancient", "t", self.box.start - timedelta(days=1)), b"old"
        )
        self.drain()
        self.add("after", notify=False)
        with owner_scope(self.owner.pk):
            Mailbox.objects.update(renewed_at=timezone.now() - timedelta(days=2))
        self.advance()
        with owner_scope(self.owner.pk):
            self.assertEqual(Mailbox.objects.get().cursor, "12")
            self.assertEqual(SyncRun.objects.get(stage="history").anchor, "12")
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertTrue(Communication.objects.filter(message_id="after").exists())
            self.assertFalse(
                Communication.objects.filter(message_id="ancient").exists()
            )

    def test_missing_while_fetching(self):
        self.drain()
        job = claim_job(owner=self.owner, queue=JobQueue.SYNC)
        with owner_scope(self.owner.pk):
            row = Communication.objects.get(pk=job.payload["source"])
        self.provider.remove(row.message_id)
        with patch("kairo.mailbox.processing.fixtures", return_value=self.provider):
            execute_job(job)
        with owner_scope(self.owner.pk):
            row.refresh_from_db()
            self.assertEqual(row.state, "unavailable")

    def test_provider_backoff(self):
        schedule(owner=self.owner)
        self.provider.failure = Throttled(120)
        with (
            patch("kairo.mailbox.processing.fixtures", return_value=self.provider),
            self.assertRaises(CommandError),
        ):
            call_command(
                "runworker",
                "--owner",
                str(self.owner.pk),
                "--queue",
                "sync",
                "--once",
                stdout=StringIO(),
            )
        with owner_scope(self.owner.pk):
            job = Job.objects.get()
            self.assertEqual(job.status, "pending")
            self.assertGreater(
                job.available_at, timezone.now() + timedelta(seconds=110)
            )
            self.assertFalse(Mailbox.objects.get().cursor)

    def test_stale_lease_during_page(self):
        schedule(owner=self.owner)
        job = claim_job(owner=self.owner, queue=JobQueue.SYNC)
        original = self.provider.listing

        def expire(*args):
            page = original(*args)
            with owner_scope(self.owner.pk):
                Job.objects.filter(pk=job.pk).update(
                    lease_expires_at=timezone.now() - timedelta(seconds=1)
                )
            return page

        with (
            patch("kairo.mailbox.processing.fixtures", return_value=self.provider),
            patch.object(self.provider, "listing", side_effect=expire),
            self.assertRaises(JobLeaseLostError),
        ):
            execute_job(job)
        with owner_scope(self.owner.pk):
            self.assertFalse(Communication.objects.exists())
            self.assertEqual(SyncRun.objects.get().pages, 0)

    def test_thousand_references_with_duplicate_changes(self):
        from .fakes import FakeGmail

        self.provider = FakeGmail(page_size=100)
        at = self.box.created_at - timedelta(minutes=10)
        for index in range(1000):
            self.provider.put(
                Reference(str(index), str(index // 3), at),
                b"Subject: Hello\n\nSample",
                notify=False,
            )
        self.advance()
        for index in range(0, 1000, 10):
            self.provider.put(*self.provider.fetch(str(index)), notify=False)
        self.drain()
        with owner_scope(self.owner.pk):
            self.assertEqual(Communication.objects.count(), 1000)
            self.assertEqual(Job.objects.filter(job_type="mailbox.fetch").count(), 1000)
            self.assertEqual(Mailbox.objects.get().cursor, "1100")
