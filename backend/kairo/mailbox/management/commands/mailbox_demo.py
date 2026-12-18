import uuid

from django.core.management.base import BaseCommand, CommandError

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope

from ...models import Communication, Mailbox, SyncRun
from ...scheduling import schedule
from ...sync import connect_fake, suspend


class Command(BaseCommand):
    help = "Manage the offline mailbox on a dedicated synthetic test account."

    def add_arguments(self, parser):
        parser.add_argument("--owner", type=uuid.UUID, required=True)
        parser.add_argument(
            "action", choices=["connect", "sync", "status", "pause", "disconnect"]
        )

    def handle(self, *args, **options):
        owner = User.objects.get(pk=options["owner"], is_active=True)
        action = options["action"]
        if action == "connect":
            connect_fake(owner=owner, identity="fake:demo")
        with owner_scope(owner.pk):
            box = Mailbox.objects.filter(owner=owner, identity="fake:demo").first()
            if not box:
                raise CommandError("Connect a demo mailbox first.")
            if action in ("pause", "disconnect"):
                suspend(
                    owner=owner, mailbox_id=box.pk, disconnect=action == "disconnect"
                )
                box.refresh_from_db()
            if action in ("sync", "connect") and not schedule(owner=owner, force=True):
                raise CommandError("Mailbox inactive.")
            sources = Communication.objects.filter(mailbox=box)
            run = SyncRun.objects.filter(mailbox=box).order_by("-end").first()
            self.stdout.write(
                f"{box.state} | last sync: {box.last_success} | stage: {run.stage if run else 'queued'}"
            )
            if run:
                self.stdout.write(
                    f"Interval: {run.start} to {run.end} | pages: {run.pages} | error: {run.error or 'none'}"
                )
            for state in Communication.State:
                self.stdout.write(f"{state}: {sources.filter(state=state).count()}")
