"""Offline end-to-end check under the isolated stack's non-owner application role."""

from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.mailbox.models import Communication, Mailbox
from kairo.work.models import Job

if settings.DATABASES["default"]["NAME"] != "kairo_check":
    raise RuntimeError("Requires a disposable verification database.")

user = User.objects.get(username="test_one")
other = User.objects.get(username="test_two")
args = ["--owner", str(user.pk)]
call_command("mailbox_demo", "connect", *args)
for _ in range(9):
    call_command("runworker", "--queue", "sync", "--once", *args)
call_command("mailbox_demo", "sync", *args)
call_command("runworker", "--queue", "sync", "--once", *args)
call_command("mailbox_demo", "status", *args)
sample = "application\nassessment\nsent\ninvitation\noffer\nnewsletter\nforward\nuntrusted"
with patch("sys.stdin", StringIO(sample)):
    call_command("mailbox_coverage", *args)
with owner_scope(user.pk):
    assert Mailbox.objects.get().last_success
    assert Communication.objects.filter(state="ready").count() == 7
    assert Communication.objects.filter(state="unrelated").count() == 1
    assert Job.objects.filter(job_type="mailbox.fetch", status="succeeded").count() == 8
    assert not Job.objects.filter(queue="sync").exclude(status="succeeded").exists()
with owner_scope(other.pk):
    assert not Mailbox.objects.exists()
    assert not Communication.objects.exists()
print("PASS offline mailbox through runtime role, repeat sync, owner isolation")
