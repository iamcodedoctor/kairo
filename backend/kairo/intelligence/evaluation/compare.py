"""Compare local retrieval methods on a single isolated synthetic history set."""

import hashlib
import json
import math
import statistics
import time
from pathlib import Path

import requests

from ..models_local import CLASSIFIER, EMBEDDING, MATCHER
from ..ollama import URL
from .history import choose, metrics, retrieve


def embed(client, messages):
    vectors = {}
    for start in range(0, len(messages), 12):
        batch = messages[start : start + 12]
        response = client.post(
            URL + "/embed",
            json={
                "model": EMBEDDING,
                "input": [m["subject"] + "\n" + m["body"] for m in batch],
            },
            timeout=180,
        )
        response.raise_for_status()
        vectors.update(
            zip((m["id"] for m in batch), response.json()["embeddings"], strict=True)
        )
    return vectors


def text(m):
    return " ".join((m["subject"] + " " + m["body"]).casefold().split())


def evidence(m, histories):
    same = {
        k
        for k, h in histories.items()
        if m.get("thread") and any(a["thread"] == m["thread"] for a in h)
    }
    parts = m["subject"].split(" — ")[-1].casefold().split(" | ")
    matches = set()
    if len(parts) == 2 and all(p.strip() for p in parts):
        company, role = parts
        matches = {
            k
            for k, h in histories.items()
            if any(company in text(a) and role in text(a) for a in h)
        }
        if same and matches != same:
            return None, "Conflicting or incomplete identity"
    targets = same or matches
    if len(targets) == 1:
        return next(iter(targets)), "Existing thread" if same else "Employer and role"
    return None, "Needs confirmation"


def match(m, pool, vectors, method, client):
    calls = 0
    keys = retrieve(m, pool, len(pool))
    confirmed, reason = evidence(m, pool)
    if method not in ("Rules", "Keywords"):

        def similarity(k, query=vectors[m["id"]]):
            return max(math.sumprod(query, vectors[a["id"]]) for a in pool[k])

        dense = sorted(pool, key=similarity, reverse=True)
        rank = {k: 1 / (2 + i) + 1 / (2 + dense.index(k)) for i, k in enumerate(keys)}
        keys = (
            dense
            if method == "EmbeddingGemma"
            else sorted(keys, key=rank.get, reverse=True)
        )
    if method not in ("Keywords", "EmbeddingGemma") and confirmed:
        keys.remove(confirmed)
        keys.insert(0, confirmed)
    keys = keys[:4]
    selected = confirmed
    if method in ("Keywords", "EmbeddingGemma", "Hybrid"):
        selected = keys[0]
        reason = method + " rank"
    elif method != "Rules" and not confirmed:
        calls += 1
        n = choose(client, m, [pool[k] for k in keys], method)
        selected = keys[n - 1] if n else None
        reason = "Model suggestion" if n else "Needs confirmation"
    return {"selected": selected, "candidates": keys, "reason": reason}, calls


def run(messages, vectors, method, client):
    pool = {}
    results = {}
    durations = []
    calls = 0
    for m in sorted(messages, key=lambda a: a["at"]):
        if m["seed"]:
            pool[m["id"]] = [m]
            continue
        start = time.monotonic()
        decision, used = match(m, pool, vectors, method, client)
        calls += used
        selected = decision["selected"]
        if selected:
            pool[selected].append(m)
        results[m["id"]] = decision
        durations.append(time.monotonic() - start)
    return {
        "results": results,
        "calls": calls,
        "seconds": sum(durations),
        "median": statistics.median(durations),
    }


def compare(folder):
    raw = (folder / "messages.json").read_bytes()
    messages = json.loads(raw)
    gold = json.loads((folder / "gold.json").read_text())
    report = {"digest": hashlib.sha256(raw).hexdigest(), "runs": {}}
    with requests.Session() as client:
        client.trust_env = False
        start = time.monotonic()
        vectors = embed(client, messages)
        report["embedding_seconds"] = time.monotonic() - start
        for method in (
            "Rules",
            "Keywords",
            "EmbeddingGemma",
            "Hybrid",
            CLASSIFIER,
            MATCHER,
        ):
            result = run(messages, vectors, method, client)
            result["summary"] = metrics(result["results"], gold)
            print(
                method,
                result["summary"],
                result["calls"],
                round(result["seconds"], 2),
                flush=True,
            )
            report["runs"][method] = result
    tmp = folder / "comparison.tmp"
    tmp.write_text(json.dumps(report))
    tmp.replace(folder / "comparison.json")


if __name__ == "__main__":
    import sys

    compare(Path(sys.argv[1]))
