"""One active batch and private completed manifests per development owner."""

import base64
import fcntl
import json
import os
import secrets
import tempfile
import time
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

from .. import google
from ..providers import Revoked, Throttled
from . import followups
from .generator import MODEL, TOTAL, generate, plan

SIZES = (TOTAL, 2 * TOTAL, 3 * TOTAL)
RECIPIENT = "theguywhotest@gmail.com"
SEND = "https://www.googleapis.com/auth/gmail.send"
ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    google.ProviderError,
    Revoked,
    Throttled,
    requests.RequestException,
)


def directory():
    folder = Path(settings.MAIL_TEST_DIR) / (
        settings.MAIL_TEST_OWNER or settings.SHADOW_OWNER
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


@contextmanager
def batch():
    folder = directory()
    path = folder / ("followups.json" if followups.enabled() else "batch.json")
    with (folder / "batch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = path.read_text() if path.exists() else ""
        state = json.loads(before) if before else {"status": "idle", "samples": []}
        yield state
        after = json.dumps(state, ensure_ascii=False, indent=2)
        if after != before and (before or state["status"] != "idle"):
            with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
                tmp.write(after)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)


def credential(state, token=None):
    cipher = AESGCM(Path(settings.MAIL_KEY_FILE).read_bytes())
    aad = (
        f"mail-test:{settings.MAIL_TEST_OWNER}:{state['id']}:{state['sender']}".encode()
    )
    if token is not None:
        nonce = secrets.token_bytes(12)
        state["grant"] = base64.b64encode(
            nonce + cipher.encrypt(nonce, token.encode(), aad)
        ).decode()
        return
    raw = base64.b64decode(state["grant"])
    return cipher.decrypt(raw[:12], raw[12:], aad).decode()


def start(sender, token, expires, *, previous=None, size=TOTAL, digest=None):
    with batch() as state:
        if followups.enabled():
            if (
                previous != state.get("id")
                or size != followups.COUNT
                or state["status"] not in ("idle", "reauthorize")
            ):
                raise ValueError("Invalid continuation consent")
            prepared = followups.prepare(directory(), RECIPIENT)
            if (
                prepared["sender"] != sender
                or digest != prepared["digest"]
                or state.get("digest", digest) != digest
            ):
                raise ValueError("Sender or dataset changed")
            if state["status"] == "idle":
                followups.initialize(state, prepared)
            credential(state, token)
            state.update(status="running", expires=expires)
            return
        if size not in SIZES or previous != state.get("id"):
            raise ValueError("Invalid size or stale consent")
        if state["status"] == "reauthorize":
            if state["sender"] != sender or size != len(state["plan"]):
                raise ValueError("Resume the existing sender and plan")
        elif state["status"] in ("idle", "complete"):
            archived = 0
            if state["status"] == "complete":
                # batch() replaces files atomically, so this link keeps the old
                # manifest intact even if saving the new batch fails.
                folder = directory()
                archive = folder / "completed"
                archive.mkdir(mode=0o700, exist_ok=True)
                target = archive / f"{previous}.json"
                if not target.exists():
                    os.link(folder / "batch.json", target)
                elif json.loads(target.read_text())["samples"] != state["samples"]:
                    raise ValueError("Conflicting archived batch")
                archived = state.get("archived", 0) + state["sent"]
            state.clear()
            state.update(
                id=secrets.token_hex(6),
                model=MODEL,
                sender=sender,
                plan=[kind for _ in range(size // TOTAL) for kind in plan()],
                sent=0,
                samples=[],
                archived=archived,
            )
        else:
            raise ValueError("Batch already running")
        credential(state, token)
        state.update(status="running", expires=expires)


def wire(sender, sample, refs=()):
    mail = EmailMessage()
    mail["From"] = sender
    mail["To"] = RECIPIENT
    mail["Subject"] = sample["subject"]
    if refs:
        mail["In-Reply-To"] = refs[-1]
        mail["References"] = " ".join(refs)
    mail.set_content(sample["body"] + "\n\n" + sample["marker"])
    return {"raw": base64.urlsafe_b64encode(mail.as_bytes()).decode()}


def tick():
    with batch() as state:
        if state["status"] != "running":
            return 1
        index = state["sent"]
        kind = state["plan"][index]
        needs_sample = len(state["samples"]) == index
    if needs_sample:
        for _ in range(3):
            try:
                item = generate(kind)
                break
            except ERRORS:
                with batch() as state:
                    if state["status"] != "running":
                        return 1
        else:
            with batch() as state:
                if state["status"] == "running":
                    state["status"] = "generation_failed"
            return 1
        with batch() as state:
            if state["status"] != "running" or len(state["samples"]) != index:
                return 1
            marker = f"[KAIRO-TEST {state['id']} {index + 1:03}]"
            state["samples"].append({**item, "scenario": kind, "marker": marker})
    with batch() as state:
        if state["status"] != "running" or state["sent"] != index:
            return 1
        if state["expires"] < time.time() + 30:
            state["status"] = "reauthorize"
            state.pop("grant", None)
            return 1
        sample = state["samples"][index]
        refs = followups.references(state, sample) if followups.enabled() else []
        if followups.enabled():
            state["waiting"] = not all(refs)
            if state["waiting"]:
                return 3
            sample["sent_at"] = time.time()
        body = wire(state["sender"], sample, refs)
        token = credential(state)
        # Commit this boundary before HTTP. A crash must never cause a blind resend.
        state["status"] = "sending"
    try:
        result = google.request(
            "POST", google.API + "messages/send", token=token, body=body
        )
        if not result.get("id"):
            raise google.ProviderError
    except Revoked:
        with batch() as state:
            state["status"] = "reauthorize"
            state.pop("grant", None)
    except ERRORS:
        with batch() as state:
            state["status"] = "uncertain"
    else:
        with batch() as state:
            state["samples"][index]["sender_message_id"] = result["id"]
            state["sent"] += 1
            state["status"] = "paused" if state.pop("pause", False) else "running"
            if state["sent"] == len(state["plan"]):
                state["status"] = "complete"
                state.pop("grant", None)
    return 5
