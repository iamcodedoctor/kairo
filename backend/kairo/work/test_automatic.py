from datetime import timedelta
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.mailbox.models import Communication, Mailbox

from .automatic import Supervisor, existing, plan
from .delivery import submit_test
from .models import Job, JobStatus


@override_settings(AUTO_WORKERS=True, SHADOW_OWNER="")
class AutomaticTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("local")
        self.uid = str(self.owner.pk)
        now = timezone.now()
        with owner_scope(self.owner.pk):
            self.box = Mailbox.objects.create(
                identity="google:local", owner=self.owner, start=now, created_at=now
            )

    def test_reuses_manual_worker_and_replaces_exited_process(self):
        args = ["runworker", "--queue", "sync", "--owner", self.uid]
        self.assertIn((self.uid, "sync"), existing([args])[0])
        manager = Supervisor()
        with (
            patch(
                "kairo.work.automatic.local_commands", return_value=[args]
            ) as commands,
            patch("subprocess.Popen") as spawn,
        ):
            spawn.return_value.poll.return_value = None
            manager.reconcile()
            self.assertEqual(spawn.call_count, 1)
            self.assertIn("runsubscriber", spawn.call_args.args[0])
            commands.return_value = []
            manager.reconcile()
            self.assertEqual(spawn.call_count, 2)
            self.assertIn("--until-idle", spawn.call_args.args[0])
            manager.reconcile()
            self.assertEqual(spawn.call_count, 2)
            spawn.return_value.terminate.assert_not_called()
            manager.children[("worker", self.uid, "sync")] = Mock()
            manager.children[("worker", self.uid, "sync")].poll.return_value = 0
            manager.reconcile()
            self.assertEqual(spawn.call_count, 3)

    def test_tracking_covers_import_and_arrivals_once(self):
        now = timezone.now()
        with owner_scope(self.owner.pk):
            for i in [-3, -1, 1]:
                Communication.objects.create(
                    owner=self.owner,
                    mailbox=self.box,
                    received_at=now + timedelta(minutes=i),
                    message_id=str(i),
                    thread_id=str(i),
                    state="ready",
                )
        self.assertEqual(plan(self.owner, False), (True, {"sync"}))
        with owner_scope(self.owner.pk):
            Mailbox.objects.filter(pk=self.box.pk).update(
                tracking_since=now, start=now - timedelta(minutes=2)
            )
        for _ in range(2):
            self.assertEqual(
                plan(self.owner, False), (True, {"sync", "interpretation"})
            )
        with owner_scope(self.owner.pk):
            self.assertEqual(Job.objects.filter(queue="interpretation").count(), 2)
            self.assertIsNone(Communication.objects.get(message_id="-3").shadow)
            self.assertEqual(
                Communication.objects.get(message_id="-1").shadow["tracking"],
                now.isoformat(),
            )
            Mailbox.objects.filter(pk=self.box.pk).update(automation_paused=True)
        self.assertEqual(plan(self.owner, False), (True, {"sync"}))
        with owner_scope(self.owner.pk):
            Mailbox.objects.filter(pk=self.box.pk).update(state="paused")
        self.assertEqual(plan(self.owner, False), (False, set()))

    def test_backfill_drains_multiple_batches_and_keeps_completed_results(self):
        now = timezone.now()
        with owner_scope(self.owner.pk):
            Mailbox.objects.filter(pk=self.box.pk).update(
                tracking_since=now, start=now - timedelta(days=1)
            )
            for i in range(27):
                Communication.objects.create(
                    owner=self.owner,
                    mailbox=self.box,
                    received_at=now - timedelta(minutes=30 - i),
                    message_id=str(i),
                    thread_id=str(i),
                    state="ready",
                    shadow={"state": "done", "label": "application"}
                    if i == 0
                    else None,
                )
            done = Communication.objects.create(
                owner=self.owner,
                mailbox=self.box,
                received_at=now,
                message_id="done",
                thread_id="done",
                state="ready",
                shadow={
                    "state": "done",
                    "label": "application",
                    "tracking": "Recorded",
                },
            )
        for expected in [25, 27, 27]:
            plan(self.owner, False)
            with owner_scope(self.owner.pk):
                self.assertEqual(
                    Job.objects.filter(queue="interpretation").count(), expected
                )
                self.assertEqual(
                    Communication.objects.get(message_id="0").shadow["tracking"],
                    now.isoformat(),
                )
                done.refresh_from_db()
                self.assertEqual(done.shadow["state"], "done")

    def test_maintenance_trigger_and_idle_exit(self):
        submit_test(owner=self.owner, key="test")
        self.assertIn("maintenance", plan(self.owner, False)[1])
        call_command(
            "runworker", "--until-idle", "--owner", self.uid, "--queue", "maintenance"
        )
        with owner_scope(self.owner.pk):
            self.assertEqual(
                Job.objects.get(queue="maintenance").status, JobStatus.SUCCEEDED
            )
