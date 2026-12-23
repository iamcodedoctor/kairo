from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from django.core.management import call_command
from django.db import connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.mailbox.fakes import message
from kairo.mailbox.google import Gmail
from kairo.mailbox.models import Communication, Mailbox
from kairo.mailbox.providers import Reference, Watch
from kairo.mailbox.sync import step

from .automatic import plan
from .events import channel, listen, notify
from .models import Job, JobStatus


@override_settings(AUTO_WORKERS=True, SHADOW_OWNER="")
class PipelineTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("pipeline")
        now = timezone.now()
        with owner_scope(self.owner.pk):
            self.box = Mailbox.objects.create(
                owner=self.owner,
                identity="google:pipeline",
                start=now - timedelta(days=1),
                created_at=now,
                tracking_since=now,
            )
        self.provider = Gmail(self.owner, self.box)
        self.provider.watch = lambda: Watch("anchor", now + timedelta(days=1))
        self.ref = Reference("fast", "thread", now - timedelta(minutes=1))
        self.provider.call = lambda *args, **kwargs: {
            "messages": [{"id": "slow"}, {"id": "fast"}]
        }

    def advance(self):
        try:
            step(owner=self.owner, mailbox_id=self.box.pk, provider=self.provider)
        finally:
            connections.close_all()

    def test_ai_finishes_while_another_reference_is_still_in_flight(self):
        slow = Event()
        release = Event()

        def metadata(item):
            if item["id"] == "slow":
                slow.set()
                self.assertTrue(release.wait(15))
                return Reference("slow", "another", self.ref.received_at)
            self.assertTrue(slow.wait(5))
            return self.ref

        self.provider.metadata = metadata
        self.provider.fetch = lambda key: (
            self.ref,
            message("Weekly update", "Hello there").as_bytes(),
        )
        self.advance()
        with (
            ThreadPoolExecutor(max_workers=1) as pool,
            patch("kairo.mailbox.processing.Gmail", return_value=self.provider),
            patch(
                "kairo.mailbox.processing.interpret",
                return_value={"label": "unrelated"},
            ),
        ):
            listing = pool.submit(self.advance)
            try:
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with owner_scope(self.owner.pk):
                        if Job.objects.filter(job_type="mailbox.fetch").exists():
                            break
                    sleep(0.02)
                self.assertIn("parse", plan(self.owner, True)[1])
                for queue in ("parse", "interpretation"):
                    call_command(
                        "runworker",
                        "--owner",
                        str(self.owner.pk),
                        "--queue",
                        queue,
                        "--once",
                    )
                self.assertFalse(listing.done())
                with owner_scope(self.owner.pk):
                    self.assertEqual(
                        Communication.objects.get().shadow["state"], "done"
                    )
                    self.assertEqual(
                        Job.objects.filter(status=JobStatus.SUCCEEDED).count(), 2
                    )
            finally:
                release.set()
            listing.result()
        with owner_scope(self.owner.pk):
            self.assertEqual(Communication.objects.count(), 2)

    def test_committed_events_only_and_session_required(self):
        self.assertEqual(self.client.get("/api/v1/mailbox/events/").status_code, 403)
        with listen(channel(self.owner.pk)) as listener:
            with transaction.atomic():
                notify(self.owner.pk, "rolled-back")
                transaction.set_rollback(True)
            notify(User.objects.create_user("other").pk, "foreign")
            notify(self.owner.pk, "results")
            self.assertEqual(
                next(listener.notifies(timeout=1, stop_after=1)).payload, "results"
            )

    def test_browser_stream_receives_committed_result(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            "/api/v1/mailbox/events/", HTTP_ACCEPT="text/event-stream"
        )
        self.assertEqual(response.status_code, 200)
        self.addCleanup(response.close)
        events = iter(response.streaming_content)
        self.assertIn(b"data: refresh", next(events))
        notify(self.owner.pk, "results")
        self.assertEqual(next(events), b"data: results\n\n")

    def test_page_replay_cannot_duplicate_already_published_jobs(self):
        self.advance()
        self.provider.metadata = lambda item: Reference(
            item["id"], "thread", self.ref.received_at
        )
        with (
            patch("kairo.mailbox.sync.commit_page", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.advance()
        self.advance()
        with owner_scope(self.owner.pk):
            self.assertEqual(Job.objects.filter(job_type="mailbox.fetch").count(), 2)
            self.assertEqual(Communication.objects.count(), 2)

    def test_parser_pool_reads_three_messages_concurrently(self):
        from threading import Barrier

        from kairo.mailbox.sync import queue_source

        barrier = Barrier(3, timeout=6)

        def fetch(key):
            barrier.wait()
            return Reference(key, "thread", self.ref.received_at), message(
                "Hello", "Example"
            ).as_bytes()

        self.provider.fetch = fetch
        with owner_scope(self.owner.pk):
            for i in range(3):
                row = Communication.objects.create(
                    owner=self.owner,
                    mailbox=self.box,
                    message_id=str(i),
                    thread_id="thread",
                    received_at=self.ref.received_at,
                )
                queue_source(self.owner, self.box, row)
        with patch("kairo.mailbox.processing.Gmail", return_value=self.provider):
            call_command(
                "runworker",
                "--queue",
                "parse",
                "--until-idle",
                "--owner",
                str(self.owner.pk),
            )
        with owner_scope(self.owner.pk):
            self.assertEqual(Communication.objects.filter(state="ready").count(), 3)
            self.assertEqual(Job.objects.filter(queue="interpretation").count(), 3)

    def test_model_requests_share_a_single_slot(self):
        from threading import Barrier, Lock

        from kairo.intelligence.ollama import local_client

        gate = Barrier(3, timeout=5)
        lock = Lock()
        active = peak = 0

        def send(*args, **kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(active, peak)
            sleep(0.05)
            with lock:
                active -= 1

        def request():
            with local_client() as client:
                gate.wait()
                client.send(None)

        with (
            patch("requests.Session.send", side_effect=send) as transport,
            ThreadPoolExecutor(max_workers=3) as pool,
        ):
            for future in [pool.submit(request) for _ in range(3)]:
                future.result()
        self.assertEqual(transport.call_count, 3)
        self.assertEqual(peak, 1)
