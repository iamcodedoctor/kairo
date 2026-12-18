from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from types import MappingProxyType

from kairo.mailbox.interpretation import JOB_TYPE as INTERPRET
from kairo.mailbox.processing import execute as execute_mailbox

from .handlers import JobContext, handle_maintenance_test
from .models import Job, JobQueue, JobStatus

type JobHandler = Callable[[JobContext], None]


class UnknownJobTypeError(Exception):
    """No handler is registered for the requested job type."""


class JobQueueMismatchError(Exception):
    """The job belongs to an unexpected execution queue."""


@dataclass(frozen=True, slots=True)
class HandlerRegistration:
    """A registered job handler and its execution queue."""

    queue: JobQueue
    handler: JobHandler


HANDLERS: Mapping[str, HandlerRegistration] = MappingProxyType(
    {
        INTERPRET: HandlerRegistration(
            queue=JobQueue.INTERPRETATION, handler=execute_mailbox
        ),
        "mailbox.fetch": HandlerRegistration(
            queue=JobQueue.SYNC, handler=execute_mailbox
        ),
        "mailbox.sync": HandlerRegistration(
            queue=JobQueue.SYNC, handler=execute_mailbox
        ),
        "maintenance.test": HandlerRegistration(
            queue=JobQueue.MAINTENANCE,
            handler=handle_maintenance_test,
        ),
    }
)


def get_handler(
    *,
    job_type: str,
    queue: str,
) -> JobHandler:
    """Resolve an explicitly registered handler."""

    registration = HANDLERS.get(job_type)

    if registration is None:
        raise UnknownJobTypeError("No handler is registered for this job type.")

    if registration.queue != queue:
        raise JobQueueMismatchError("The job is assigned to an unexpected queue.")

    return registration.handler


def get_registered_job_types(*, queue: str) -> tuple[str, ...]:
    """Return the job types supported by a worker queue."""

    return tuple(
        job_type
        for job_type, registration in HANDLERS.items()
        if registration.queue == queue
    )


def execute_job(job: Job) -> None:
    """Execute the registered handler for a claimed job."""

    if job.status != JobStatus.RUNNING:
        raise ValueError("Only running jobs can be executed.")

    if job.lease_token is None or job.lease_expires_at is None:
        raise ValueError("A claimed job must have lease information.")

    handler = get_handler(
        job_type=job.job_type,
        queue=job.queue,
    )

    context = JobContext(
        job_id=job.pk,
        lease_token=job.lease_token,
        owner_id=job.owner_id,
        job_type=job.job_type,
        generation=job.generation,
        attempt=job.attempts,
        payload=MappingProxyType(deepcopy(job.payload)),
    )

    handler(context)
