"""Check a private sample against stored references without contacting Gmail."""

import sys
import uuid

from django.core.management.base import BaseCommand, CommandError

from kairo.accounts.scope import owner_scope

from ...models import Communication, Mailbox, SyncRun


class Command(BaseCommand):
    help = "Check known message IDs from stdin, one per line. Output uses line numbers."

    def add_arguments(self, parser):
        parser.add_argument("--owner", type=uuid.UUID, required=True)

    def handle(self, *args, **options):
        sample = {}
        for index, line in enumerate(sys.stdin, 1):
            mid = line.strip()
            if not mid:
                continue
            if len(mid) > 128 or not mid.isprintable() or len(mid.split()) != 1:
                raise CommandError(f"Invalid message ID on line {index}.")
            if mid in sample:
                raise CommandError(f"Repeated message ID on line {index}.")
            sample[mid] = index
            if len(sample) > 1000:
                raise CommandError("Use at most 1000 IDs per sample.")
        if not sample:
            raise CommandError("Provide at least one known message ID.")

        owner = options["owner"]
        with owner_scope(owner):
            box = Mailbox.objects.filter(
                owner_id=owner, owner__is_active=True, state=Mailbox.State.ACTIVE
            ).first()
            if not box:
                raise CommandError("No active mailbox for this owner.")
            run = (
                SyncRun.objects.filter(
                    mailbox=box, stage=SyncRun.Stage.DONE, generation=box.generation
                )
                .order_by("-completed_at")
                .first()
            )
            if not run or not box.cursor:
                raise CommandError(
                    "Wait for discovery or history recovery to complete."
                )
            sources = {
                row.message_id: row
                for row in Communication.objects.filter(
                    mailbox=box, message_id__in=sample
                )
            }

        self.stdout.write(
            f"Discovery window [{run.start.isoformat()}, {run.end.isoformat()})"
        )
        self.stdout.write(f"Completed {run.completed_at.isoformat()}")
        passed = 0
        for mid, index in sample.items():
            source = sources.get(mid)
            if source is None:
                result = "missing"
            elif not run.start <= source.received_at < run.end:
                result = "outside window"
            else:
                result = source.state
                if result in (Communication.State.READY, Communication.State.UNRELATED):
                    passed += 1
            self.stdout.write(f"Line {index}: {result}")
        self.stdout.write(f"{passed}/{len(sample)} parsed in window")
        if passed != len(sample):
            raise CommandError("Sample incomplete. Check the lines above.")
