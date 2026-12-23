"""A fixed, single-use continuation of the verified synthetic inbox."""

import hashlib
import json
import secrets
import time
from email.utils import parseaddr

from django.conf import settings

COUNT = 78


def enabled():
    return getattr(settings, "FOLLOWUP_TEST", False)


def uid(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def prepare(folder, recipient):
    source = json.loads((folder / "batch.json").read_bytes())
    sender = source["sender"]
    roots = json.loads((folder / "history-roots.json").read_bytes())
    path = folder / "history-v1"
    raw = (path / "messages.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if (
        source["status"] != "complete"
        or json.loads((path / "comparison.json").read_bytes())["digest"] != digest
    ):
        raise ValueError("Stale test history")
    messages = json.loads(raw)
    gold = json.loads((path / "gold.json").read_bytes())
    cards = json.loads((path / "cards.json").read_bytes())
    seeds = {m["id"]: m for m in messages if m["seed"]}
    if (
        len(roots) != 25
        or {uid(r["gmail"]) for r in roots} != set(seeds)
        or set(cards) != set(seeds)
    ):
        raise ValueError("Invalid seeds")
    threads = {}
    for r in roots:
        if (
            parseaddr(r["sender"])[1].lower() != sender
            or parseaddr(r["recipient"])[1].lower() != recipient
            or not r["message_id"]
        ):
            raise ValueError("Unexpected test account")
        key = uid(r["gmail"])
        threads[seeds[key]["thread"]] = [r["message_id"]]
        seeds[key]["thread"] = r["thread"]
    samples = []
    for m in sorted(messages, key=lambda x: x["at"]):
        if m["seed"]:
            continue
        refs = threads.setdefault(m["thread"], [])
        samples.append(
            {
                "id": m["id"],
                "subject": m["subject"],
                "body": m["body"],
                "refs": list(refs),
                "expected": gold[m["id"]],
            }
        )
        refs.append(len(samples) - 1)
    if (
        len(samples) != COUNT
        or len(gold) != COUNT
        or {x["id"] for x in samples} != set(gold)
        or set(gold.values()) != set(cards)
    ):
        raise ValueError("Invalid follow-up set")
    return {
        "digest": digest,
        "sender": sender,
        "samples": samples,
        "seeds": seeds,
        "titles": {k: v["company"] + " · " + v["role"] for k, v in cards.items()},
    }


def initialize(state, prepared):
    run = secrets.token_hex(6)
    state.update(
        **prepared,
        id=run,
        status="running",
        plan=["followup"] * COUNT,
        sent=0,
        started=time.time(),
        seen=[],
        duplicates=0,
    )
    for i, sample in enumerate(state["samples"]):
        sample["marker"] = f"[KAIRO-FOLLOWUP {run} {i + 1:03}]"


def references(state, sample):
    return [
        state["samples"][r].get("rfc_id") if isinstance(r, int) else r
        for r in sample["refs"]
    ]


def summary(state):
    samples = state["samples"]
    rows = []
    for i, s in enumerate(samples):
        result = s.get("decision")
        verdict = "Queued"
        if i < state.get("sent", 0):
            verdict = "Sent"
        if s.get("rfc_id"):
            verdict = "Received"
        if result:
            verdict = (
                "Review"
                if not result["selected"]
                else "Correct"
                if result["selected"] == s["expected"]
                else "Incorrect"
            )
        rows.append(
            {
                "subject": s["subject"],
                "body": s["body"],
                "expected": state["titles"][s["expected"]],
                "actual": state["titles"].get(result["selected"], "") if result else "",
                "label": s.get("label"),
                "reason": result["reason"] if result else "",
                "verdict": verdict,
                "reply": bool(s["refs"]),
                "seconds": s.get("seconds"),
            }
        )
    return {
        "rows": rows,
        "duplicates": state.get("duplicates", 0),
        "waiting": state.get("waiting", False),
        "issue": state.get("issue", ""),
    }
