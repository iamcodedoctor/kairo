"""Rebuild shareable aggregate reports from owner-private cached predictions."""

import argparse
import json
from pathlib import Path

from .audit import audit
from .dataset import load
from .metrics import reports
from .runner import OPTIONS, PROMPTS, SCHEMA


def aggregate(folder):
    output = []
    for r in reports(folder, load(folder)):
        if r["counts"]["n"] != r["total"]:
            continue
        r.pop("errors")
        output.append(r)
    return {
        "audit": audit(folder),
        "options": OPTIONS,
        "prompts": PROMPTS,
        "schema": SCHEMA,
        "reports": output,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(aggregate(parser.parse_args().folder), sort_keys=True, indent=2))
