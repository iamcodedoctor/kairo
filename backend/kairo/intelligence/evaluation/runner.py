"""Resumable local predictions. No labels, scenarios or routing metadata in prompts."""

import argparse
import fcntl
import json
import os
import time
from pathlib import Path

import requests

from ..classifier import MODELS, OPTIONS, PROMPTS, SCHEMA, predict
from ..ollama import URL, local_client
from .dataset import SPLITS, digest, load


def run(folder, model, suite, prompt="v1", limit=None):
    dest = folder / "evaluation"
    dest.mkdir(mode=0o700, exist_ok=True)
    with (dest / "lock").open("a") as lock, local_client() as client:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = load(folder)[suite]
        tags = client.get(URL + "/tags", timeout=5, allow_redirects=False).json()[
            "models"
        ]
        tag = next(t["digest"] for t in tags if t["name"] == model)
        meta = {
            "model": model,
            "model_digest": tag,
            "suite": suite,
            "prompt": prompt,
            "config": digest([PROMPTS[prompt], OPTIONS, SCHEMA]),
            "dataset": digest([r["id"] for r in rows]),
            "total": len(rows),
        }
        path = dest / (digest(meta) + ".json")
        report = (
            json.loads(path.read_text()) if path.exists() else {**meta, "items": {}}
        )
        for i, row in enumerate(rows[:limit]):
            key = row["id"]
            if key in report["items"] and "error" not in report["items"][key]:
                continue
            start = time.monotonic()
            try:
                p = predict(client, model, prompt, row)
            except (ValueError, KeyError, TypeError, requests.RequestException) as e:
                p = {
                    "error": str(e)
                    if str(e) in ("oversize", "truncated", "schema")
                    else type(e).__name__
                }
            p["seconds"] = round(time.monotonic() - start, 3)
            report["items"][key] = p
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(report))
            os.replace(temp, path)
            if i % 20 == 0:
                print(model, suite, i + 1, flush=True)
            if p.get("error") in ("ConnectionError", "HTTPError", "ReadTimeout"):
                raise RuntimeError("Ollama unavailable")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("suite", choices=SPLITS)
    parser.add_argument("--prompt", choices=PROMPTS, default="v1")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    run(**vars(args))
