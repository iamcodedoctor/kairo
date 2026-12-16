from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.db.models.functions import Now
from django.test import TransactionTestCase

from kairo.accounts.lifecycle import cleanup_work, freeze
from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope

from .delivery import submit_test, tick
from .models import CommandReceipt, Job, JobQueue, Outbox
from .recovery import fail, recover, renew, retry
from .services import JobConflictError, JobLeaseLostError, claim_job, complete_job


class WorkerTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user("one")
        self.other = User.objects.create_user("two")
        self.job, _ = submit_test(owner=self.owner, key="1")

    def claim(self):
        return claim_job(owner=self.owner, queue=JobQueue.MAINTENANCE)

    def complete(self, job):
        complete_job(
            owner=self.owner,
            job_id=job.pk,
            lease_token=job.lease_token,
            generation=job.generation,
        )

    def test_replay(self):
        self.assertEqual(submit_test(owner=self.owner, key="1"), (self.job, False))
        with self.assertRaises(JobConflictError):
            submit_test(owner=self.owner, key="1", delay=1)
        job = self.claim()
        self.complete(job)
        with self.assertRaises(JobLeaseLostError):
            self.complete(job)
        for _ in range(2):
            tick(self.owner, schedule_probe=True)
        with owner_scope(self.owner.pk):
            self.assertEqual(Job.objects.count(), 2)
            self.assertIsNotNone(Outbox.objects.get().delivered_at)
            self.assertIsNotNone(CommandReceipt.objects.get(key="1").completed_at)

    def test_isolation_and_composite_key(self):
        with owner_scope(self.owner.pk):
            self.assertTrue(Job.objects.exists())
        self.assertFalse(Job.objects.exists())
        with owner_scope(self.other.pk):
            self.assertFalse(Job.objects.exists())
        with self.assertRaises(IntegrityError), owner_scope(self.other.pk):
            Outbox.objects.create(owner=self.other, job_id=self.job.pk)

    def test_recovery(self):
        stale = self.claim()
        renew(owner=self.owner, job=stale)
        with owner_scope(self.owner.pk):
            Job.objects.update(lease_expires_at=Now() - timedelta(seconds=1))
        self.assertEqual(recover(owner=self.owner), 1)
        self.assertIsNone(self.claim())
        with owner_scope(self.owner.pk):
            Job.objects.update(available_at=Now())
        fresh = self.claim()
        with self.assertRaises(JobLeaseLostError):
            self.complete(stale)
        self.complete(fresh)

    def test_failure_and_manual_retry(self):
        with owner_scope(self.owner.pk):
            Job.objects.update(max_attempts=1)
        with (
            patch(
                "kairo.work.management.commands.runworker.execute_job",
                side_effect=ValueError,
            ),
            self.assertRaises(CommandError),
        ):
            call_command(
                "runworker",
                "--owner",
                str(self.owner.pk),
                "--queue",
                "maintenance",
                "--once",
            )
        self.assertTrue(retry(owner=self.owner, job_id=self.job.pk))
        fail(owner=self.owner, job=self.claim())
        with owner_scope(self.owner.pk):
            self.assertEqual(Job.objects.get().status, "failed")

    def test_freeze(self):
        stale = self.claim()
        freeze(self.owner.pk)
        with self.assertRaises(JobLeaseLostError):
            self.complete(stale)
        cleanup_work(self.owner.pk)
        with owner_scope(self.owner.pk):
            self.assertFalse(Job.objects.exists())

    def test_unsupported_type_filter(self):
        self.assertIsNone(
            claim_job(owner=self.owner, queue=JobQueue.MAINTENANCE, job_types=())
        )
