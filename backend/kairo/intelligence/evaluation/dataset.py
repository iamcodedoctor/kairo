"""Only synthetic content enters the dataset. No sender metadata or credentials."""

import hashlib
import json
import re
from pathlib import Path

from ..classifier import LABELS

SPLITS = ("development", "validation", "test")


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def read(folder):
    files = [folder / "batch.json", *sorted((folder / "completed").glob("*.json"))]
    rows = []
    seen = set()
    for file in files:
        batch = json.loads(file.read_text())
        if batch["status"] != "complete":
            continue
        if batch["sent"] != len(batch["samples"]):
            raise ValueError("Incomplete manifest")
        for sample in batch["samples"]:
            key = digest([sample["subject"], sample["body"]])
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "id": key,
                    **{
                        k: sample[k]
                        for k in ("subject", "body", "scenario", "company", "role")
                    },
                }
            )
    return rows


def groups(rows):
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    def norm(s):
        return " ".join(re.findall("[a-z]+", s.casefold()))

    shingles = []
    for i, row in enumerate(rows):
        company = norm(row["company"])
        body = norm(row["body"])
        for k in ("role", "company"):
            if norm(row[k]):
                body = re.sub(r"\b" + re.escape(norm(row[k])) + r"\b", k, body)
        words = body.split()
        grams = set(zip(words, words[1:], words[2:], strict=False))
        for j, other in enumerate(shingles):
            if (company and company == norm(rows[j]["company"])) or (
                grams and len(grams & other) >= 0.65 * len(grams | other)
            ):
                parent[root(j)] = root(i)
        shingles.append(grams)
    result = {}
    for i, row in enumerate(rows):
        result.setdefault(root(i), []).append(row)
    return sorted(result.values(), key=lambda g: (-len(g), g[0]["id"]))


def split(rows):
    bins = {s: [] for s in SPLITS}
    sizes = [len(rows) - 2 * (len(rows) // 4), len(rows) // 4, len(rows) // 4]
    for group in groups(rows):
        s = max(
            SPLITS,
            key=lambda x: (
                (sizes[SPLITS.index(x)] - len(bins[x])) / max(1, sizes[SPLITS.index(x)])
            ),
        )
        bins[s].extend(group)
    for part in bins.values():
        part.sort(key=lambda r: r["id"])
    return bins


def load(folder):
    answers = json.loads(Path(__file__).with_name("labels.json").read_text())
    by_id = {row["id"]: row for row in read(folder)}
    sets = {}
    used = set()
    for suite in SPLITS:
        part = []
        for key, label in answers[suite].items():
            if key in used or label not in LABELS or key not in by_id:
                raise ValueError("Invalid frozen dataset")
            used.add(key)
            part.append({**by_id[key], "expected": label})
        sets[suite] = sorted(part, key=lambda r: r["id"])
    return sets
