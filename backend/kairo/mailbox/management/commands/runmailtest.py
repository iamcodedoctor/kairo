import fcntl
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...mailbox_test.batch import batch, directory, tick


class Command(BaseCommand):
    help = "Process the local, explicitly authorized test mail batch."

    def handle(self, **options):
        if settings.DEBUG or not getattr(settings, "MAIL_TEST_OWNER", ""):
            raise CommandError("Use the mailbox test launcher.")
        with (directory() / "worker.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise CommandError("Sender already running.") from None
            with batch() as state:
                if state["status"] == "sending":
                    state["status"] = "uncertain"
            while True:
                time.sleep(tick())
