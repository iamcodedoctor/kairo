"""Offline end-to-end check under the isolated stack's non-owner application role."""

from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.applications.corrections import correct
from kairo.applications.models import (
    Application,
    CommitmentRevision,
    Correction,
    MailEvent,
    ReminderIntent,
)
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
sample = (
    "application\nassessment\nsent\ninvitation\noffer\nnewsletter\nforward\nuntrusted"
)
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

call_command("timeline_demo", user.username)
with owner_scope(user.pk):
    assert Application.objects.count() == 2
    assert MailEvent.objects.count() == 4
    pending = MailEvent.objects.get(application=None)
correct(owner=user, event_id=pending.pk, version=1, action="dismiss", versions={})
call_command("timeline_demo", user.username)
with owner_scope(user.pk):
    assert MailEvent.objects.filter(dismissed=True).count() == 1
    assert Correction.objects.count() == 1
for model in (Application, MailEvent, Correction):
    assert not model.objects.exists()
    with owner_scope(other.pk):
        assert not model.objects.exists()
print("PASS timeline replay, correction and runtime role isolation")

call_command("timeline_demo", user.username, "--commitments")
call_command("timeline_demo", user.username, "--commitments")
with owner_scope(user.pk):
    assert CommitmentRevision.objects.count() == 8
    assert ReminderIntent.objects.filter(active=True).count() == 6
for model in (CommitmentRevision, ReminderIntent):
    assert not model.objects.exists()
    with owner_scope(other.pk):
        assert not model.objects.exists()
print("PASS commitment revisions, reminders and runtime owner isolation")
