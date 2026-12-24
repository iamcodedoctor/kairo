"""Classify in memory. Retain only bounded decisions and exact source coordinates."""

import re

import requests
from django.conf import settings

from kairo.work.recovery import RetryLater

from .classifier import guarded, predict
from .extraction import confirmed_notice, invitation_spans, multiple_roles
from .models_local import CLASSIFIER as MODEL
from .models_local import MATCHER, PROMPT
from .ollama import fields, local_client, review_reason


def interpret(mail, *, sent):
    meta = {"model": MODEL, "prompt": PROMPT}

    def review(reason):
        return {**meta, "label": "review", "reason": reason}

    reason = review_reason(fields(mail, sent))
    if reason:
        return review(reason)
    if not mail.authored or (
        mail.unsupported_attachment
        and re.fullmatch(
            r"(?:please )?(?:see |find )?(?:(?:terms|details|offer|document|file) )?(?:attached|attachment)[.! ]*",
            mail.authored,
            re.IGNORECASE,
        )
    ):
        return review("incomplete_text")
    if not sent and not mail.bulk_promotion and (notice := confirmed_notice(mail)):
        return notice
    row = {"subject": mail.subject, "body": mail.authored}
    try:
        with local_client() as client:
            raw = predict(client, MODEL, PROMPT, row)
            prediction = guarded(row, raw)
            meta["primary_label"] = raw["label"]
            meta["unsupported_fields"] = raw["unsupported_fields"]
            meta["evidence_supported"] = raw["supported"]
            if (
                getattr(settings, "CLASSIFIER_FALLBACK", False)
                and not sent
                and raw["label"] == prediction["label"]
                and not multiple_roles(row)
                and (
                    raw["label"] == "review"
                    or not raw["supported"]
                    or raw["unsupported_fields"]
                )
            ):
                try:
                    second = guarded(row, predict(client, MATCHER, PROMPT, row))
                    meta["second_label"] = second["label"]
                    if (
                        second["label"] in {"application", "interview", "assessment"}
                        and raw["label"] in {"review", second["label"]}
                        and second["supported"]
                        and not second["unsupported_fields"]
                    ):
                        prediction = second
                        meta["model"] = MATCHER
                except (requests.RequestException, ValueError, TypeError, KeyError):
                    meta["fallback_unavailable"] = True
    except (ValueError, TypeError, KeyError) as exc:
        return review("oversize" if str(exc) == "oversize" else "invalid_response")
    except requests.RequestException:
        raise RetryLater(30) from None
    label = prediction["label"]
    if sent and label not in ("candidate_reply", "unrelated", "review"):
        return review("sent_direction")
    if prediction["unsupported_fields"]:
        return review("unsupported_fields")
    if not prediction["supported"]:
        return review("unsupported_evidence")
    if label == "review":
        return review("model_review" if label == raw["label"] else "guard_review")
    if label == "unrelated":
        return {**meta, "label": label}
    if multiple_roles(row):
        return review("multiple_roles")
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
    result = {**meta, "label": label, "spans": spans}
    if label == "interview":
        facts = invitation_spans(row, prediction)
        if facts:
            spans.update(facts)
            result["proposal"] = {"stage": "Interview", "extractor": "invitation-v1"}
    return result
