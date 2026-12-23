"""Transport-neutral types. Provider identities and history cursors are opaque."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class HistoryExpired(Exception):
    pass


class InvalidPage(Exception):
    pass


class Revoked(Exception):
    pass


class Missing(Exception):
    pass


class Throttled(Exception):
    def __init__(self, seconds: int):
        self.seconds = seconds


@dataclass(frozen=True, slots=True)
class Reference:
    message_id: str
    thread_id: str
    received_at: datetime
    labels: frozenset[str] = frozenset()
    removed: bool = False


@dataclass(frozen=True, slots=True)
class Page:
    items: tuple[Reference, ...]
    next_token: str = ""
    cursor: str = ""
    stream: Iterable[Reference] | None = None


@dataclass(frozen=True, slots=True)
class Watch:
    anchor: str
    expires: datetime


class MailProvider(Protocol):
    identity: str

    def watch(self) -> Watch: ...
    def listing(self, start: datetime, end: datetime, token: str) -> Page: ...
    def history(self, anchor: str, token: str) -> Page: ...
    def fetch(self, message_id: str) -> tuple[Reference, bytes]: ...


@dataclass(frozen=True, slots=True)
class Hint:
    identity: str
    ack_id: str


class Subscription(Protocol):
    def pull(self) -> Hint | None: ...
    def acknowledge(self, ack_id: str) -> None: ...
