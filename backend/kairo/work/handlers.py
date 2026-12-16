import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class JobContext:
    """Execution information available to a job handler."""

    job_id: uuid.UUID
    lease_token: uuid.UUID = field(repr=False)
    owner_id: uuid.UUID
    job_type: str
    generation: int
    attempt: int
    payload: Mapping[str, Any]


def handle_maintenance_test(context: JobContext) -> None:
    """Execute a harmless maintenance test job."""

    if context.attempt < 1:
        raise ValueError("A job must be claimed before execution.")
