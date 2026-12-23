"""Owner-local synthetic replay. Human decisions never change benchmark labels."""

import fcntl
import hashlib
import json
import re

from rest_framework.exceptions import ValidationError

from ..models_local import MATCHER as DEFAULT


def describe(message):
    if message["seed"]:
        return "Original email"
    body = message["body"].casefold()
    for pattern, label in (
        ("signing the contract|onboarding will", "Onboarding"),
        ("employment agreement|your teaching assistant contract", "Contract"),
        ("annual base salary", "Offer received"),
        (
            "not to proceed|pursue other candidates|move forward with other candidates",
            "Rejected",
        ),
        ("reopened", "Reopened"),
        ("references", "References requested"),
        ("reschedule|revised slot|move your interview", "Rescheduled"),
        ("confirmed:", "Interview confirmed"),
        ("final panel", "Final interview"),
        ("technical interview", "Technical interview"),
        ("video interview:", "Interview"),
    ):
        if re.search(pattern, body):
            return label
    return "Follow-up"


def board(folder, change=None):
    raw = (folder / "messages.json").read_bytes()
    messages = json.loads(raw)
    report = json.loads((folder / "comparison.json").read_bytes())
    digest = hashlib.sha256(raw).hexdigest()
    if report["digest"] != digest:
        raise ValueError("Stale history comparison")
    cards = json.loads((folder / "cards.json").read_bytes())
    runs = report["runs"]
    model = runs[DEFAULT]["results"]
    if set(cards) != {m["id"] for m in messages if m["seed"]} or set(model) != {
        m["id"] for m in messages if not m["seed"]
    }:
        raise ValueError("Incomplete history")
    return present(folder, messages, cards, report, digest, change)


def present(folder, messages, cards, report, digest, change):
    runs = report["runs"]
    model = runs[DEFAULT]["results"]
    path = folder / f"review-{digest}.json"
    with (folder / ".review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = (
            json.loads(path.read_bytes())
            if path.exists()
            else {"version": 0, "links": {}}
        )
        links = state["links"]
        if change is not None:
            if (
                not isinstance(change, dict)
                or not isinstance(change.get("message"), str)
                or change["message"] not in model
                or "target" not in change
            ):
                raise ValidationError("Select a follow-up.")
            target = change["target"]
            if target is not None and (
                not isinstance(target, str) or target not in cards
            ):
                raise ValidationError("Unknown application.")
            if (
                change.get("version") != state["version"]
                or change.get("digest") != digest
            ):
                return None
            key = change["message"]
            if target == model[key]["selected"]:
                links.pop(key, None)
            else:
                links[key] = target
            state["version"] += 1
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state))
            tmp.replace(path)
    rows = []
    for msg in sorted(messages, key=lambda m: m["at"]):
        key = msg["id"]
        pick = model.get(
            key, {"selected": key, "reason": "Original email", "candidates": []}
        )
        rows.append(
            {
                **{
                    field: msg[field]
                    for field in ("id", "at", "subject", "body", "seed", "thread")
                },
                "event": describe(msg),
                "label": msg.get("label"),
                "assigned": links.get(key, pick["selected"]),
                "manual": key in links,
                **pick,
            }
        )
    return {
        "cards": {
            k: {"company": v["company"], "role": v["role"]} for k, v in cards.items()
        },
        "messages": rows,
        "version": state["version"],
        "digest": digest,
        "model": DEFAULT,
        "embedding_seconds": report["embedding_seconds"],
        "scores": {
            name: {**r["summary"], "seconds": r["seconds"], "calls": r["calls"]}
            for name, r in runs.items()
        },
    }
