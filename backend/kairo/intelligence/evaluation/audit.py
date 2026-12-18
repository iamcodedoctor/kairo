"""Offline corpus audit. Export counts only, never messages or account metadata."""

import argparse
import calendar
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from .dataset import groups, load, read

WEEKDAYS = tuple(calendar.day_name)
MONTHS = {
    name: i
    for i, pair in enumerate(zip(calendar.month_name, calendar.month_abbr, strict=True))
    for name in pair
    if name
}
DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
MONTH = r"(?P<month>" + "|".join(MONTHS) + r")"
YEAR = r"(?P<year>20\d\d)"
DATES = [
    re.compile(r"\b" + pattern + r"\b")
    for pattern in (
        YEAR + r"-(?P<number>\d\d)-(?P<day>\d\d)",
        MONTH + " " + DAY + r",? " + YEAR,
        DAY + " " + MONTH + r",? " + YEAR,
    )
]
CLOCK = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?: (?:[ap]\.?m\.?|[AP]M))?")
ZONE = re.compile(r"\b(?:[ECMP][DS]T|CET|CEST|IST|GMT|UTC(?:[+-]\d{1,2}(?::\d\d)?)?)\b")


def schedule(text):
    """Inspect explicit dates only. Do not infer timezones or reminder instants."""
    text = (
        " ".join(text.split())
        .replace("\u2011", "-")
        .replace("\u2013", "-")
        .replace("\u2212", "-")
    )
    dates = []
    warnings = []
    for pattern in DATES:
        for m in pattern.finditer(text):
            fields = m.groupdict()
            month = (
                int(fields["number"]) if "number" in fields else MONTHS[fields["month"]]
            )
            try:
                day = date(int(m["year"]), month, int(m["day"]))
            except ValueError:
                warnings.append("invalid date")
                continue
            dates.append(day.isoformat())
            prefix = text[: m.start()].rstrip(" ,").split()
            if (
                prefix
                and prefix[-1] in WEEKDAYS
                and prefix[-1] != WEEKDAYS[day.weekday()]
            ):
                warnings.append("weekday mismatch")
    return {
        "dates": dates,
        "times": CLOCK.findall(text),
        "zones": ZONE.findall(text),
        "warnings": warnings,
    }


def audit(folder):
    sets = load(folder)
    rows = [r for part in sets.values() for r in part]
    wanted = {r["id"] for r in rows}
    original = [r for r in read(folder) if r["id"] in wanted]
    intended = {
        "mixed": "review",
        "ambiguous": "review",
        "rejection_after_interview": "rejection",
    }
    activities = [schedule(r["body"]) for r in rows]
    return {
        "examples": len(rows),
        "groups": len(groups(original)),
        "distinct_bodies": len({r["body"] for r in rows}),
        "scenario_mismatches": sum(
            intended.get(r["scenario"], r["scenario"]) != r["expected"] for r in rows
        ),
        "categories": Counter(r["expected"] for r in rows),
        "split_sizes": {k: len(v) for k, v in sets.items()},
        "schedule_mentions": {
            key: sum(bool(a[key]) for a in activities)
            for key in ("dates", "times", "zones")
        },
        "schedule_warnings": Counter(w for a in activities for w in set(a["warnings"])),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(audit(parser.parse_args().folder), indent=2))
