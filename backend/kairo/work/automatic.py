"""Local runserver supervision. Only children started here are ever signalled."""

import atexit
import fcntl
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from django.db import DatabaseError, close_old_connections, connections
from django.db.models import F
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.mailbox import interpretation
from kairo.mailbox.models import Mailbox
from kairo.mailbox.scheduling import schedule

from .delivery import tick
from .events import listen
from .models import Job, JobQueue, JobStatus

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def local_commands():
    """Recognize existing workers from this Linux checkout, including pre-upgrade ones."""
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if entry.stat().st_uid != os.getuid() or (entry / "cwd").resolve() != ROOT:
                continue
            args = (entry / "cmdline").read_bytes().decode().rstrip("\0").split("\0")
        except (OSError, UnicodeError):
            continue
        for i, arg in enumerate(args):
            if Path(arg).name == "manage.py":
                yield args[i + 1 :]
                break


def options(args, name):
    for i, arg in enumerate(args):
        if arg == name and i + 1 < len(args):
            yield args[i + 1]
        elif arg.startswith(name + "="):
            yield arg.split("=", 1)[1]


def existing(commands):
    workers, schedulers, subscribers = set(), set(), set()
    for args in commands:
        if not args or "--once" in args:
            continue
        owners = set(options(args, "--owner"))
        if args[0] == "runworker":
            workers.update(
                (owner, q) for owner in owners for q in options(args, "--queue")
            )
        elif args[0] == "runscheduler":
            schedulers.update(owners)
        elif args[0] == "runsubscriber":
            subscribers.update(owners)
    return workers, schedulers, subscribers


def plan(owner, scheduled):
    """Check one account under its RLS context. Never hold locks during startup."""
    with owner_scope(owner.pk):
        connected = Mailbox.objects.filter(
            owner=owner, state=Mailbox.State.ACTIVE, identity__startswith="google:"
        ).exists()
    if not scheduled:
        tick(owner)
        if connected:
            schedule(owner=owner)
    with owner_scope(owner.pk):
        box = None
        if connected:
            User.objects.select_for_update().get(pk=owner.pk)
            box = (
                Mailbox.objects.select_for_update()
                .filter(
                    owner=owner,
                    state=Mailbox.State.ACTIVE,
                    identity__startswith="google:",
                )
                .first()
            )
            if box:
                interpretation.catch_up(owner, box)
        pending = Job.objects.filter(
            owner=owner,
            status=JobStatus.PENDING,
            available_at__lte=timezone.now(),
            attempts__lt=F("max_attempts"),
        )
        queues = {
            "parse" if kind == "mailbox.fetch" else queue
            for queue, kind in pending.values_list("queue", "job_type").distinct()
        }
        allowed = {JobQueue.MAINTENANCE}
        if box:
            allowed.update({JobQueue.SYNC, "parse"})
            if not box.automation_paused:
                allowed.add(JobQueue.INTERPRETATION)
        return bool(box), queues & allowed


class Supervisor:
    def __init__(self):
        self.children = {}
        self.retry_at = {}
        self.stop = threading.Event()

    def launch(self, key, *args):
        if (
            self.stop.is_set()
            or key in self.children
            or time.monotonic() < self.retry_at.get(key, 0)
        ):
            return
        self.children[key] = subprocess.Popen(
            [sys.executable, "manage.py", *args],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            start_new_session=True,
            env={**os.environ, "DJANGO_DEBUG": "False"},
        )

    def reconcile(self):
        for key, child in list(self.children.items()):
            result = child.poll()
            if result is not None:
                del self.children[key]
                if result:
                    self.retry_at[key] = time.monotonic() + 30
                    logger.warning("Local %s exited. Retrying in 30 seconds.", key[0])
        workers, schedulers, subscribers = existing(local_commands())
        active = set()
        for owner in User.objects.filter(is_active=True).only("id"):
            uid = str(owner.pk)
            try:
                connected, queues = plan(owner, uid in schedulers)
            except (DatabaseError, User.DoesNotExist):
                logger.warning("Could not schedule a local account. Will retry.")
                continue
            if connected:
                active.add(uid)
            for queue in queues:
                if (uid, queue) not in workers:
                    self.launch(
                        ("worker", uid, queue),
                        "runworker",
                        "--owner",
                        uid,
                        "--queue",
                        queue,
                        "--until-idle",
                        *(["--discovery-only"] if queue == JobQueue.SYNC else []),
                    )
        # A single subscription routes hints across owners. Refresh only our own listener.
        current = next((key for key in self.children if key[0] == "subscriber"), None)
        if current:
            # Include every active owner so hints stay routable if another listener exits.
            if current[1] != active:
                self.children[current].terminate()
            return
        if active - subscribers:
            self.launch(
                ("subscriber", frozenset(active)),
                "runsubscriber",
                *(arg for uid in sorted(active) for arg in ("--owner", uid)),
            )

    def run(self):
        try:
            with open(__file__) as lock:
                while not self.stop.is_set():
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        self.stop.wait(5)
                        continue
                    try:
                        with listen("kairo_work") as listener:
                            while not self.stop.is_set():
                                close_old_connections()
                                self.reconcile()
                                # Coalesce bursts without delaying recovery of expired leases.
                                if self.stop.wait(0.3):
                                    break
                                for _ in range(5):
                                    if self.stop.is_set() or next(
                                        listener.notifies(timeout=1, stop_after=1), None
                                    ):
                                        break
                    except Exception:
                        logger.exception("Local worker supervision failed. Will retry.")
                        self.stop.wait(3)
        finally:
            for child in self.children.values():
                if child.poll() is None:
                    child.terminate()
            connections.close_all()


def start():
    supervisor = Supervisor()
    thread = threading.Thread(target=supervisor.run, daemon=True, name="kairo-workers")
    thread.start()

    def shutdown():
        supervisor.stop.set()
        thread.join(timeout=5)

    atexit.register(shutdown)
