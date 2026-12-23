import signal
import uuid
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event
from time import monotonic

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, connections

from kairo.accounts.models import User
from kairo.work.models import JobQueue
from kairo.work.recovery import RetryLater, fail, heartbeat, recover
from kairo.work.registry import execute_job, get_registered_job_types
from kairo.work.services import JobLeaseLostError, claim_job, complete_job


class Command(BaseCommand):
    help = "Run a Kairo background worker for one owner."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--until-idle",
            action="store_true",
            help="Exit when the queue has no eligible jobs.",
        )
        parser.add_argument(
            "--queue", choices=[*JobQueue.values, "parse"], required=True
        )
        parser.add_argument("--discovery-only", action="store_true")
        parser.add_argument("--owner", type=uuid.UUID, required=True, help="Owner UUID")
        parser.add_argument(
            "--once", action="store_true", help="Process at most one job and exit."
        )
        parser.add_argument(
            "--poll-interval", type=int, default=3, help="Idle wait in seconds."
        )

    def handle(self, *args, **options) -> None:
        parse = options["queue"] == "parse"
        queue = JobQueue.SYNC if parse else JobQueue(options["queue"])
        once = options["once"]
        interval = options["poll_interval"]
        if options["discovery_only"] and options["queue"] != JobQueue.SYNC:
            raise CommandError("Discovery requires the sync queue.")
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

            def drain(types):
                try:
                    self.drain(queue, types, options, shutdown)
                except BaseException:
                    shutdown.set()
                    raise
                finally:
                    if not once:
                        connections.close_all()

            if queue != JobQueue.SYNC or once or options["discovery_only"]:
                drain(
                    ("mailbox.fetch",)
                    if parse
                    else ("mailbox.sync",)
                    if options["discovery_only"]
                    else job_types
                )
            else:
                # Standalone sync workers also run parsers. The supervisor can
                # launch just the parsing pool alongside an existing worker.
                lanes = [("mailbox.fetch",)] * 3
                if not parse:
                    lanes.append(("mailbox.sync",))
                with ThreadPoolExecutor(max_workers=len(lanes)) as pool:
                    for task in as_completed(
                        [pool.submit(drain, lane) for lane in lanes]
                    ):
                        task.result()
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            close_old_connections()
            self.stdout.write("Worker stopped.")

    def drain(self, queue, job_types, options, shutdown):
        once = options["once"]
        interval = options["poll_interval"]
        last_work = monotonic()
        while not shutdown.is_set():
            close_old_connections()
            try:
                owner = User.objects.only("id").get(pk=options["owner"], is_active=True)
            except User.DoesNotExist:
                raise CommandError("The specified owner is unavailable.") from None
            recover(owner=owner)
            job = claim_job(owner=owner, queue=queue, job_types=job_types)
            if job is None:
                if once or (
                    options["until_idle"]
                    and (queue != JobQueue.SYNC or monotonic() - last_work >= 2)
                ):
                    self.stdout.write("No eligible jobs found.")
                    break
                shutdown.wait(0.25 if options["until_idle"] else interval)
                continue
            last_work = monotonic()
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
