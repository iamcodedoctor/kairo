import time
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from kairo.accounts.models import User
from kairo.mailbox.scheduling import schedule
from kairo.work.delivery import tick


class Command(BaseCommand):
    help = "Recover leases and deliver completion events for one owner."

    def add_arguments(self, parser):
        parser.add_argument("--owner", type=uuid.UUID, required=True)
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--hourly-probe", action="store_true")

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            owner = User.objects.filter(pk=options["owner"], is_active=True).first()
            if owner is None:
                raise CommandError("Owner unavailable.")
            tick(owner, schedule_probe=options["hourly_probe"])
            schedule(owner=owner)
            if options["once"]:
                break
            time.sleep(5)
