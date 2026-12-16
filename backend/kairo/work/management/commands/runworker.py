import signal
import uuid
from argparse import ArgumentParser
from threading import Event

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from kairo.accounts.models import User
from kairo.work.models import JobQueue
from kairo.work.recovery import RetryLater, fail, heartbeat, recover
from kairo.work.registry import execute_job, get_registered_job_types
from kairo.work.services import JobLeaseLostError, claim_job, complete_job


class Command(BaseCommand):
    help = "Run a Kairo background worker for one owner."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--queue", choices=JobQueue.values, required=True)
        parser.add_argument("--owner", type=uuid.UUID, required=True, help="Owner UUID")
        parser.add_argument(
            "--once", action="store_true", help="Process at most one job and exit."
        )
        parser.add_argument(
            "--poll-interval", type=int, default=3, help="Idle wait in seconds."
        )

    def handle(self, *args, **options) -> None:
        queue = JobQueue(options["queue"])
        once = options["once"]
        interval = options["poll_interval"]
        if interval < 1:
            raise CommandError("Poll interval must be positive.")

        job_types = get_registered_job_types(queue=queue)
        if not job_types:
            raise CommandError("No handlers are registered for this queue.")

        shutdown = Event()

        def request_shutdown(signum, frame):
            shutdown.set()

        previous = {
            sig: signal.signal(sig, request_shutdown)
            for sig in (signal.SIGINT, signal.SIGTERM)
        }
        try:
            self.stdout.write(f"Worker started for queue '{queue.value}'.")
            while not shutdown.is_set():
                close_old_connections()
                try:
                    owner = User.objects.only("id").get(
                        pk=options["owner"], is_active=True
                    )
                except User.DoesNotExist:
                    raise CommandError("The specified owner is unavailable.") from None

                recover(owner=owner)
                job = claim_job(owner=owner, queue=queue, job_types=job_types)
                if job is None:
                    if once:
                        self.stdout.write("No eligible jobs found.")
                        break
                    shutdown.wait(interval)
                    continue

                self.stdout.write(f"Processing job {job.id} (attempt {job.attempts}).")
                try:
                    try:
                        with heartbeat(owner, job):
                            execute_job(job)
                    except JobLeaseLostError:
                        raise
                    except Exception as exc:  # noqa: BLE001 - isolate handler failures
                        fail(
                            owner=owner,
                            job=job,
                            delay=exc.seconds if isinstance(exc, RetryLater) else 0,
                        )
                        if once:
                            raise CommandError("Job handler failed.") from None
                        self.stderr.write(f"Job {job.id} failed.")
                        continue
                    complete_job(
                        owner=owner,
                        job_id=job.id,
                        lease_token=job.lease_token,
                        generation=job.generation,
                    )
                except JobLeaseLostError:
                    if once:
                        raise CommandError("Job completion rejected.") from None
                    self.stderr.write(f"Lease lost for job {job.id}.")
                else:
                    self.stdout.write(f"Job {job.id} completed.")

                if once:
                    break
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            close_old_connections()
            self.stdout.write("Worker stopped.")
