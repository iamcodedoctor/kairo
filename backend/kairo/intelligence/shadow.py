"""Classify in memory. Retain only bounded decisions and exact source coordinates."""

import requests

from kairo.work.recovery import RetryLater

from .classifier import guarded, predict
from .ollama import fields, local_client, review_reason

MODEL = "qwen3:8b"
PROMPT = "v2"


def interpret(mail, *, sent):
    meta = {"model": MODEL, "prompt": PROMPT}

    def review(reason):
        return {**meta, "label": "review", "reason": reason}

    reason = review_reason(fields(mail, sent))
    if reason:
        return review(reason)
    if mail.unsupported_attachment or not mail.authored:
        return review("incomplete_text")
    row = {"subject": mail.subject, "body": mail.authored}
    try:
        with local_client() as client:
            prediction = guarded(row, predict(client, MODEL, PROMPT, row))
    except (ValueError, TypeError, KeyError) as exc:
        return review("oversize" if str(exc) == "oversize" else "invalid_response")
    except requests.RequestException:
        raise RetryLater(30) from None
    label = prediction["label"]
    if sent and label not in ("candidate_reply", "unrelated", "review"):
        return review("sent_direction")
    if (
        label == "review"
        or prediction["unsupported_fields"]
        or not prediction["supported"]
    ):
        return review("ambiguous_or_unsupported")
    if label == "unrelated":
        return {**meta, "label": label}
    spans = {}
    for key in ("company", "role", "evidence"):
        value = prediction[key]
        if not value:
            continue
        for part, text in row.items():
            start = text.find(value)
            if start >= 0:
                spans[key] = [part, start, start + len(value)]
                break
    return {**meta, "label": label, "spans": spans}
