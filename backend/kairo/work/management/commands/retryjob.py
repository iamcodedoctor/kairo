import uuid

from django.core.management.base import BaseCommand, CommandError

from kairo.accounts.models import User
from kairo.work.recovery import retry


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--owner", type=uuid.UUID, required=True)
        parser.add_argument("job", type=uuid.UUID)

    def handle(self, *args, **options):
        owner = User.objects.filter(pk=options["owner"], is_active=True).first()
        if not owner or not retry(owner=owner, job_id=options["job"]):
            raise CommandError("No matching failed job.")
        self.stdout.write("Retry queued.")
