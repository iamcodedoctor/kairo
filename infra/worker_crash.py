"""Only run in the disposable stack launched by check.sh."""

import signal
import subprocess
import sys
import time
import uuid

from django.conf import settings
from django.db import connection

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.work.delivery import submit_test, tick
from kairo.work.models import CommandReceipt, Job, Outbox
from kairo.work.recovery import recover

if settings.DATABASES["default"]["NAME"] != "kairo_check":
    raise RuntimeError("Requires a disposable verification database.")

a = User.objects.get(username="test_two")
b = User.objects.get(username="test_one")
with connection.cursor() as c:
    c.execute(
        "SELECT current_user, rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
    )
    assert c.fetchone() == ("kairo_runtime", False, False)
key = str(uuid.uuid4())
job, _ = submit_test(owner=a, key=key)
assert not Job.objects.exists()
with owner_scope(b.pk):
    assert not Job.objects.filter(pk=job.pk).exists()
with owner_scope(a.pk):
    assert Job.objects.filter(pk=job.pk).exists()
print("PASS runtime role denies missing and foreign context")
code = f"""
import os,signal
from django.core.management import call_command
from kairo.work import recovery
from kairo.work.management.commands import runworker
def crash(job):
    os.kill(os.getpid(), signal.SIGKILL)
recovery.DEFAULT_LEASE_SECONDS=2
runworker.execute_job=crash
call_command('runworker','--owner','{a.pk}','--queue','maintenance','--once')
"""
p = subprocess.run(
    [sys.executable, "manage.py", "shell", "-c", code], timeout=10, check=False
)
assert p.returncode == -signal.SIGKILL
with owner_scope(a.pk):
    job.refresh_from_db()
    assert job.status == "running" and job.attempts == 1
time.sleep(2.2)
assert recover(owner=a) == 1
time.sleep(5.2)
subprocess.run(
    [
        sys.executable,
        "manage.py",
        "runworker",
        "--once",
        "--queue",
        "maintenance",
        "--owner",
        str(a.pk),
    ],
    timeout=10,
    check=True,
)
tick(a)
tick(a)
assert not submit_test(owner=a, key=key)[1]
with owner_scope(a.pk):
    job.refresh_from_db()
    assert job.status == "succeeded" and job.attempts == 2
    assert Outbox.objects.filter(job=job, delivered_at__isnull=False).count() == 1
    assert CommandReceipt.objects.get(job=job).completed_at
print("PASS SIGKILL, real expiry, restart, one delivered event and completed receipt")
