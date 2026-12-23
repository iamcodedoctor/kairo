"""Convert untrusted MIME into bounded text for a future interpretation step."""

import re
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser

MAX_BYTES = 1_000_000
MAX_TEXT = 100_000
MAX_PARTS = 64
MAX_DEPTH = 8


class Unsupported(Exception):
    """The input cannot be safely normalized within current limits."""


@dataclass(frozen=True, slots=True)
class Normalized:
    subject: str
    author: str
    authored: str
    quoted: str
    forwarded: str
    signature: str
    calendar: tuple[str, ...]
    unsupported_attachment: bool
    bulk_promotion: bool


class VisibleText(HTMLParser):
    """Extract text only. No browser, remote resources or active markup."""

    def __init__(self):
        super().__init__()
        self.lines = []
        self.hidden = 0
        self.quote = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "head", "template"}:
            self.hidden += 1
        if tag in {"br", "p", "div", "li", "blockquote", "tr"}:
            self.lines.append("\n")
        if tag == "blockquote":
            self.quote += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "head", "template"}:
            self.hidden = max(0, self.hidden - 1)
        if tag == "blockquote":
            self.quote = max(0, self.quote - 1)
            self.lines.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.lines.append("\n> " + " ".join(data.split()) if self.quote else data)


def split_body(text):
    sections = {key: [] for key in ("authored", "quoted", "forwarded", "signature")}
    mode = "authored"
    for line in text.splitlines():
        value = line.strip()
        if re.match(r"(?i)^(?:-+\s*|begin )forwarded message", value):
            mode = "forwarded"
        elif mode != "forwarded" and (
            re.match(r"(?i)^on .*wrote:$", value)
            or "-----Original Message-----" in value
        ):
            mode = "quoted"
        elif mode == "authored" and value == "--":
            mode = "signature"
        target = "quoted" if value.startswith(">") and mode != "forwarded" else mode
        sections[target].append(line)
    return {key: "\n".join(lines).strip() for key, lines in sections.items()}


def normalize(raw: bytes) -> Normalized:
    if len(raw) > MAX_BYTES:
        raise Unsupported
    text = []
    calendars = []
    attached = False
    count = 0
    size = 0

    def visit(part, depth):
        nonlocal attached, count, size
        count += 1
        if count > MAX_PARTS or depth > MAX_DEPTH:
            raise Unsupported
        kind = part.get_content_type()
        if kind == "message/rfc822" or (
            kind != "text/calendar" and (part.is_attachment() or part.get_filename())
        ):
            attached = True
            return
        if part.is_multipart():
            children = list(part.iter_parts())
            if kind == "multipart/alternative" and any(
                p.get_content_type() == "text/plain" and not p.is_attachment()
                for p in children
            ):
                children = [
                    p
                    for p in children
                    if p.get_content_type() != "text/html" or p.is_attachment()
                ]
            for child in children:
                visit(child, depth + 1)
            return
        if kind not in {"text/plain", "text/html", "text/calendar"}:
            attached = True
            return
        content = part.get_content()
        size += len(content)
        if size > MAX_TEXT:
            raise Unsupported
        if kind == "text/calendar":
            # Preserve supported text and timing only. Never follow URLs or attachments.
            lines = re.sub(r"\r?\n[ \t]", "", content).splitlines()
            calendars.extend(
                line
                for line in lines
                if re.match(
                    r"(?i)^(BEGIN|END|METHOD|UID|SUMMARY|DTSTART|DTEND|STATUS|SEQUENCE|RECURRENCE-ID|RRULE|RDATE|EXDATE|LOCATION|URL|X-ROUND|X-FORMAT)[:;]",
                    line,
                )
            )
        elif kind == "text/html":
            parser = VisibleText()
            parser.feed(content)
            parser.close()
            text.append("".join(parser.lines))
        else:
            text.append(content)

    try:
        message = BytesParser(policy=policy.default).parsebytes(raw)
        visit(message, 0)
        if not any(part.strip() for part in text) and not calendars and not attached:
            raise Unsupported
        return Normalized(
            subject=str(message.get("Subject", "")),
            author=str(message.get("From", "")),
            **split_body("\n".join(text)),
            calendar=tuple(calendars),
            unsupported_attachment=attached,
            bulk_promotion=bool(
                message.get("List-Unsubscribe")
                and re.search(
                    r"(?i)\b(discounts?|specials|coupon|sale)\b",
                    str(message.get("Subject", "")),
                )
                and not re.search(
                    r"(?i)\b(job|career|application|offer|interview|recruitment|assessment|position|hiring)\b",
                    str(message.get("Subject", "")) + " " + " ".join(text),
                )
                and "unsubscribe" in " ".join(text).lower()
                and not calendars
                and not attached
            ),
        )
    except (LookupError, ValueError, RecursionError, TypeError) as exc:
        raise Unsupported from exc
