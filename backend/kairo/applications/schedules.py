"""Local calendar interpretation. No network, executable properties or alarms."""

import re
from datetime import UTC, date, datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def region(name):
    # Reject ambiguous abbreviations, even those available as system tz aliases.
    if name != "UTC" and "/" not in name:
        raise ValueError
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, OSError) as exc:
        raise ValueError from exc


def instant(text, zone=""):
    """Return exact UTC, local date, or no value, plus any unresolved issue."""
    if not text:
        return None, ""
    try:
        if re.fullmatch(r"\d{4}-?\d\d-?\d\d", text):
            value = date.fromisoformat(text)
            if zone:
                region(zone)
            return value, "" if zone else "Deadline zone unknown"
        if not re.fullmatch(
            r"\d{4}-?\d\d-?\d\d[T ]\d\d:?\d\d(?::?\d\d)?(?:Z|[+-]\d\d:?\d\d)?", text
        ):
            raise ValueError
        wall = datetime.fromisoformat(text)
        if wall.tzinfo:
            if zone and wall.astimezone(region(zone)).replace(
                tzinfo=None
            ) != wall.replace(tzinfo=None):
                return None, "Offset conflicts with time zone"
            return wall.astimezone(UTC), ""
        tz = region(zone)
        options = {wall.replace(tzinfo=tz, fold=i).astimezone(UTC) for i in (0, 1)}
        valid = [t for t in options if t.astimezone(tz).replace(tzinfo=None) == wall]
        if not valid:
            return None, "Time falls in a daylight-saving gap"
        if len(valid) > 1:
            return None, "Ambiguous daylight-saving time"
        return valid[0], ""
    except (ValueError, OverflowError):
        return None, "Unknown time or time zone"


def safe_link(value):
    try:
        parts = urlsplit(value)
        return bool(
            parts.scheme == "https"
            and parts.hostname
            and (parts.port is None or parts.port > 0)
            and "%" not in parts.netloc
            and not parts.username
            and not parts.password
            and not re.search(r"[\s\\\x00-\x1f]", value)
        )
    except ValueError:
        return False


def calendar_entries(lines):
    """Read bounded, non-recurring VEVENTs. Ignore nested VALARMs and extensions."""
    stack = []
    event = None
    events = []
    method = ""
    for line in lines:
        field, _, value = line.partition(":")
        name, *params = field.split(";")
        name = name.upper()
        if name == "BEGIN":
            stack.append(value.upper())
            if len(stack) > 8:
                raise ValueError
            if stack in (["VCALENDAR", "VEVENT"], ["VEVENT"]):
                event = {}
        elif name == "END":
            if not stack or stack.pop() != value.upper():
                raise ValueError
            if value.upper() == "VEVENT" and event is not None:
                events.append(event)
                event = None
        elif name == "METHOD" and stack == ["VCALENDAR"]:
            if method and method != value:
                raise ValueError
            method = value.upper()
        elif event is not None and stack[-1] == "VEVENT":
            if (
                name in event
                or len(value) > 500
                or name in {"RRULE", "RDATE", "EXDATE"}
            ):
                raise ValueError
            event[name] = value
            if name in {"DTSTART", "DTEND", "RECURRENCE-ID"}:
                for p in params:
                    if p.upper().startswith("TZID="):
                        event[name + "_ZONE"] = p[5:].strip('"')
                    elif p.upper() not in {"VALUE=DATE", "VALUE=DATE-TIME"}:
                        raise ValueError
    if (
        stack
        or not 1 <= len(events) <= 12
        or method not in {"", "REQUEST", "PUBLISH", "CANCEL"}
    ):
        raise ValueError
    result = []
    for e in events:
        uid = e.get("UID", "")
        if (
            not uid
            or len(uid) > 200
            or not re.fullmatch(r"\d{1,9}", e.get("SEQUENCE", "0"))
        ):
            raise ValueError
        occurrence = e.get("RECURRENCE-ID", "")
        if occurrence:
            uid += "|" + e.get("RECURRENCE-ID_ZONE", "") + "|" + occurrence
        if len(uid) > 400:
            raise ValueError
        status = "Tentative"
        if method == "CANCEL" or e.get("STATUS") == "CANCELLED":
            status = "Canceled"
        elif e.get("STATUS") == "CONFIRMED":
            status = "Confirmed"
        result.append(
            {
                "kind": "appointment",
                "key": uid,
                "sequence": int(e.get("SEQUENCE", "0")),
                "title": e.get("SUMMARY", "Interview"),
                "status": status,
                "start": e.get("DTSTART", ""),
                "zone": e.get("DTSTART_ZONE", ""),
                "end": e.get("DTEND", ""),
                "end_zone": e.get("DTEND_ZONE", ""),
                "location": e.get("LOCATION", ""),
                "link": e.get("URL", ""),
                "round": e.get("X-ROUND", ""),
                "format": e.get("X-FORMAT", ""),
            }
        )
    return result
