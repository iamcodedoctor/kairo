from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.applications.examples import EXAMPLES, EXTENDED, commitment_examples
from kairo.applications.timeline import IDENTITY, ingest
from kairo.mailbox.fakes import message
from kairo.mailbox.models import Communication, Mailbox


class Command(BaseCommand):
    help = "Populate the tracker demo with replayable synthetic email events."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--extended", action="store_true")
        parser.add_argument("--commitments", action="store_true")

    def handle(self, *args, **options):
        owner = User.objects.get(username=options["username"], is_active=True)
        with owner_scope(owner.pk):
            User.objects.select_for_update().get(pk=owner.pk)
            now = timezone.now()
            box, _ = Mailbox.objects.get_or_create(
                owner=owner,
                identity=IDENTITY,
                defaults={
                    "state": Mailbox.State.DISCONNECTED,
                    "created_at": now,
                    "start": now - timedelta(days=7),
                },
            )
            for i, (key, subject, body) in enumerate(
                EXAMPLES + (EXTENDED if options["extended"] else [])
            ):
                source, _ = Communication.objects.get_or_create(
                    owner=owner,
                    mailbox=box,
                    message_id=key,
                    defaults={
                        "thread_id": "outreach" if key == "interest" else key,
                        "sent": key == "interest",
                        "received_at": box.created_at - timedelta(days=4 - i)
                        if i < 4
                        else box.created_at - timedelta(hours=9 - i),
                        "state": Communication.State.READY,
                    },
                )
                event = ingest(
                    owner=owner,
                    source_id=source.pk,
                    revision=source.revision,
                    raw=message(subject, body).as_bytes(),
                )
                self.stdout.write(f"{key} · {event.reason or event.stage}")

            if options["commitments"]:
                for index, (key, body, calendar) in enumerate(
                    commitment_examples(box.created_at)
                ):
                    source, _ = Communication.objects.get_or_create(
                        owner=owner,
                        mailbox=box,
                        message_id=key,
                        defaults={
                            "thread_id": "willow",
                            "received_at": box.created_at
                            - timedelta(minutes=10 - index),
                            "state": Communication.State.READY,
                        },
                    )
                    mail = message("Willow Works update", body)
                    if calendar:
                        mail.add_attachment(calendar, subtype="calendar")
                    event = ingest(
                        owner=owner,
                        source_id=source.pk,
                        revision=source.revision,
                        raw=mail.as_bytes(),
                    )
                    self.stdout.write(f"{key} · {event.reason or event.stage}")
