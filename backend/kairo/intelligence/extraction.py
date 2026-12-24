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


# Independent agreement between subject and authored content. No sender allowlist.
INVITE_SUBJECT = re.compile(
    r"Interview (?:Invitation|Confirmation)\s*(?:[:\u2013-]|with\b|at\b)\s*(?P<company>[\w .&'-]{1,100}?)(?:\s+Candidate\s*:.+)?",
    re.IGNORECASE,
)
DISCUSSION = re.compile(
    r"\b(?:your interview (?:is|has been) (?:confirmed|scheduled)|confirmation (?:for|of) (?:a |an |the )?(?:(?:Microsoft )?Teams |Zoom |video )?(?:discussion|interview))\b",
    re.IGNORECASE,
)
SCREEN_SUBJECT = re.compile(
    r"(?P<company>[\w .&'-]{1,100}):\s*(?P<role>[\w .+#'-]{1,120}?)(?: Application)?\s*[-\u2013\u2014:]\s*(?:Initial )?Screening Questions",
    re.IGNORECASE,
)
RECEIPT = re.compile(
    r"\bthank you for applying for the (?P<role>[\w +#'-]{1,120}?) (?:position|role) at (?P<company>[\w &'-]{1,100})[.!\n]",
    re.IGNORECASE,
)


CONTRADICTION = re.compile(
    r"\b(?:cancel\w*|reschedul\w*|withdraw\w*|reject\w*|declined|instead|on hold|"
    r"no longer|unable|unsuccessful|will not|regret|other candidates|rescinded|"
    r"cannot confirm|won.t proceed|not (?:be )?(?:proceed\w*|mov\w* forward|"
    r"confirmed|selected|scheduled|invited|an invitation|a confirmation|a job))\b",
    re.IGNORECASE,
)


def confirmed_notice(mail):
    """Only infer an event from corroborating, non-conflicting statements."""
    row = {"subject": mail.subject, "body": mail.authored}
    if (
        mail.forwarded
        or mail.bulk_promotion
        or multiple_roles(row)
        or CONTRADICTION.search(mail.subject + " " + mail.authored)
    ):
        return None
    subject = INVITE_SUBJECT.fullmatch(mail.subject)
    if subject:
        if re.search(r"\b(?:and|or|candidate)\b", subject["company"], re.IGNORECASE):
            return None
        evidence = DISCUSSION.search(mail.authored)
        if evidence and re.search(
            r"\b(?:if|not|might|may|never|possibly|no|without|pending)\b",
            re.split(r"[.!?\n]", mail.authored[: evidence.start()])[-1],
            re.IGNORECASE,
        ):
            return None
        if not evidence or not re.search(
            r"\b" + re.escape(subject["company"]) + r"\b", mail.authored, re.IGNORECASE
        ):
            return None
        label = "interview"
    else:
        subject = SCREEN_SUBJECT.fullmatch(mail.subject)
        if not subject or re.search(r"\b(?:and|or)\b", subject["role"], re.IGNORECASE):
            return None
        receipts = list(RECEIPT.finditer(mail.authored))
        if len(receipts) != 1:
            return None
        evidence = receipts[0]
        if any(
            "".join(subject[k].casefold().split())
            != "".join(evidence[k].casefold().split())
            for k in ("role", "company")
        ):
            return None
        label = "application"
    spans = {k: ["subject", *subject.span(k)] for k in subject.groupdict()}
    spans["evidence"] = ["body", *evidence.span()]
    return {"label": label, "spans": spans, "method": "confirmed_notice"}
