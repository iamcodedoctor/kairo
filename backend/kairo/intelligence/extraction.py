"""Conservative shadow proposals. Coordinates refer to normalized authored text."""

import re

# Start with a single explicit invitation format. Unknown surrounding clauses
# could change the outcome, so require the whole authored message to match.
INVITATION = re.compile(
    r"We invite you to (?P<stage>interview) for the "
    r"(?P<role>[\w +#-]{1,160}?) (?:role|position) at "
    r"(?P<company>[\w &'-]{1,160}?)\."
    r"(?:\s+Application ID:\s*(?P<application_id>[A-Za-z0-9][A-Za-z0-9_-]{0,63})\.?)?\s*",
    re.IGNORECASE,
)
ROLE_WORD = re.compile(
    r"\b(?:engineer|developer|designer|analyst|manager|scientist|architect|specialist)\b",
    re.IGNORECASE,
)


def multiple_roles(row):
    # Supplement the frozen classifier's body-only rules, including subject conflicts.
    titles = set()
    for text in row.values():
        if re.search(r"\b(?:roles|positions|applications)\b", text, re.IGNORECASE):
            return True
        for match in ROLE_WORD.finditer(text):
            prefix = text[: match.start()].split()
            modifier = prefix[-1].lower() if prefix else ""
            titles.add((modifier, match.group().lower()))
    return len(titles) > 1


def invitation_spans(row, prediction):
    """Require independent agreement on the stage and both named entities."""
    if row["subject"].casefold() not in ("interview", "interview invitation"):
        return None
    match = INVITATION.fullmatch(row["body"])
    if not match or re.search(r"\b(?:and|or)\b", match["role"], re.IGNORECASE):
        return None
    for field in ("company", "role"):
        if not match[field].strip() or match[field] != prediction[field]:
            return None
    return {
        field: ["body", *match.span(field)]
        for field, value in match.groupdict().items()
        if value
    }
