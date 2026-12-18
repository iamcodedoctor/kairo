"""Measure all examples, including malformed or unsupported outputs."""

import json
import math
import re
from collections import Counter
from statistics import median

from ..classifier import LABELS, guarded
from .dataset import digest


def rules(row):
    text = (row["subject"] + " " + row["body"]).casefold()
    for key, pattern in [
        ("candidate_reply", r"my application|i confirm my|my availability"),
        ("cancelled", r"cancell?ed"),
        ("rescheduled", r"reschedul|has been moved"),
        (
            "rejection",
            r"other candidate|another candidate|not (?:be )?(?:moving|proceed)|regret to inform",
        ),
        ("offer", r"offer you the|offer of employment"),
        ("assessment", r"assessment|coding test"),
        ("interview", r"invite you|interview (?:on|at|confirmation|invitation)"),
        ("application", r"application|applying|received your (?:résumé|resume)"),
        ("outreach", r"your profile"),
        ("unrelated", r"purchase|subscription|order"),
    ]:
        if re.search(pattern, text):
            return {"label": key, "supported": True}
    return {"label": "review", "supported": True}


def ratio(n, d):
    return round(n / d, 4) if d else None


def summarize(rows, items):
    counts = Counter()
    matrix = {}
    times = []
    relevant = 0
    retrieved = 0
    hits = 0
    errors = []
    fields = {k: Counter() for k in ("company", "role")}
    for row in rows:
        pred = items.get(row["id"])
        if pred is None:
            continue
        expected = row["expected"]
        label = pred.get("label", "invalid")
        actual = label if pred.get("supported") else "invalid"
        if expected != "review":
            is_job = expected != "unrelated"
            flagged = actual not in {"invalid", "review", "unrelated"}
            relevant += is_job
            retrieved += flagged
            hits += is_job and flagged
        matrix.setdefault(expected, Counter())[actual] += 1
        counts["raw_correct"] += label == expected
        counts["correct"] += actual == expected
        counts["invalid"] += label == "invalid"
        counts["unsupported"] += label != "invalid" and actual == "invalid"
        counts["review"] += actual == "review"
        counts["n"] += 1
        counts["unsafe_terminal"] += (
            actual in ("offer", "rejection") and actual != expected
        )
        if "seconds" in pred:
            times.append(pred["seconds"])
        for name, f in fields.items():
            value = row[name].strip()
            if (
                expected not in ("review", "unrelated")
                and value
                and any(value in row[k] for k in ("subject", "body"))
            ):
                f["total"] += 1
                f["correct"] += value == pred.get(name)
            f["unsupported"] += name in pred.get("unsupported_fields", [])
        if actual != expected or pred.get("unsupported_fields"):
            errors.append(
                {
                    "id": row["id"][:10],
                    "expected": expected,
                    "actual": actual,
                    "predicted": label,
                    "reason": pred.get("error"),
                    "evidence": pred.get("evidence", ""),
                    "subject": row["subject"],
                    "body": row["body"],
                    "fields": pred.get("unsupported_fields", []),
                }
            )
    per_class = {}
    for name in LABELS:
        tp = matrix.get(name, {}).get(name, 0)
        gold = sum(matrix.get(name, {}).values())
        proposed = sum(line[name] for line in matrix.values())
        if gold or proposed:
            per_class[name] = {
                "n": gold,
                "correct": tp,
                "precision": ratio(tp, proposed),
                "recall": ratio(tp, gold),
                "f1": ratio(2 * tp, gold + proposed),
            }
    times.sort()
    return {
        "counts": dict(counts),
        "detection": {
            "relevant": relevant,
            "predicted": retrieved,
            "hits": hits,
            "precision": ratio(hits, retrieved),
            "recall": ratio(hits, relevant),
        },
        "labels_digest": digest([(r["id"], r["expected"]) for r in rows]),
        "accuracy": ratio(counts["correct"], counts["n"]),
        "classes": per_class,
        "matrix": matrix,
        "entities": fields,
        "median": median(times) if times else None,
        "p95": times[math.ceil(0.95 * len(times)) - 1] if times else None,
        "errors": errors,
    }


def reports(folder, sets):
    output = []
    for suite, rows in sets.items():
        summary = summarize(rows, {r["id"]: rules(r) for r in rows})
        summary["entities"] = {}
        output.append(
            {
                "model": "rules",
                "suite": suite,
                "prompt": "baseline",
                "total": len(rows),
                **summary,
            }
        )
    for path in sorted((folder / "evaluation").glob("*.json")):
        data = json.loads(path.read_text())
        if data["suite"] not in sets:
            continue
        rows = sets[data["suite"]]
        if data["dataset"] != digest([r["id"] for r in rows]):
            continue
        items = data.pop("items")
        output.append({**data, "run_id": path.stem, **summarize(rows, items)})
        routed = {
            row["id"]: guarded(row, items[row["id"]])
            for row in rows
            if row["id"] in items
        }
        output.append(
            {
                **data,
                "prompt": data["prompt"] + " + rules",
                "run_id": path.stem + "-guarded",
                **summarize(rows, routed),
            }
        )
    return output
