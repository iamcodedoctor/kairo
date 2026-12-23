EXAMPLES = [
    (
        "receipt",
        "Application received",
        "We received your application for the Platform Engineer role at Northstar Labs. Application ID: NS-4812.",
    ),
    (
        "designer",
        "Application received",
        "We received your application for the Product Designer role at Northstar Labs. Application ID: NS-9123.",
    ),
    (
        "invite",
        "Interview invitation",
        "We invite you to interview for the Platform Engineer role at Northstar Labs. Application ID: NS-4812.",
    ),
    ("unknown", "Application update", "We will not proceed with your application."),
]


MESSAGES = {key: (subject, body) for key, subject, body in EXAMPLES}

# Optional scenarios keep the original four-message regression unchanged.
EXTENDED = [
    (
        "outreach",
        "Recruiter introduction",
        "I would like to discuss your profile for the Data Analyst role at Cedar Systems. Agency: Summit Search. Recruiter: dana@example.org.",
    ),
    (
        "interest",
        "Re: Recruiter introduction",
        "I am interested for the Data Analyst role at Cedar Systems. Agency: Summit Search. Recruiter: dana@example.org.",
    ),
    (
        "lead",
        "Recruiter introduction",
        "I would like to discuss your profile for the UX Designer role at Ridge Studio. Agency: Summit Search. Recruiter: lee@example.org.",
    ),
    (
        "selection",
        "Interview confirmation",
        "Your selection interview is confirmed for the UX Designer role at Ridge Studio. Application ID: RS-501. Agency: Summit Search. Recruiter: lee@example.org.",
    ),
    (
        "updates",
        "Application update",
        "Thank you for applying for the Software Engineer role at River Tools. Application ID: RT-70.\nWe shortlisted you for the Software Engineer role at River Tools. Application ID: RT-70.",
    ),
]


def commitment_examples(now):
    """Use the mailbox's fixed creation time for repeatable relative deadlines."""
    from datetime import timedelta

    def stamp(days):
        return (now + timedelta(days=days)).strftime("%Y%m%dT%H%M00Z")

    def calendar(sequence, days):
        return f"""BEGIN:VCALENDAR
METHOD:REQUEST
BEGIN:VEVENT
UID:phase4-panel
SEQUENCE:{sequence}
DTSTART:{stamp(days)}
STATUS:CONFIRMED
SUMMARY:Engineering panel
LOCATION:Remote
X-ROUND:2
X-FORMAT:Video call
URL:https://example.org/interview
END:VEVENT
END:VCALENDAR"""

    def text(phrase):
        return f"{phrase} for the Backend Engineer role at Willow Works. Application ID: WW-404."

    return [
        ("panel", text("We invite you to interview"), calendar(0, 4)),
        ("moved", text("We updated the arrangements"), calendar(1, 6)),
        (
            "requests",
            text("We updated the arrangements")
            + f"\nPlease confirm availability [reply] by {stamp(2)}.\nPlease complete assessment [exercise] by {stamp(3)}.\nPlease submit references [references] by 20270131T120000 IST.",
            None,
        ),
        (
            "package",
            text("We offer you employment")
            + "\nOffer base: USD 90000-110000 per year; gross, conditional on references\nOffer bonus: USD 5000 per year",
            None,
        ),
        (
            "amendment",
            text("We amended the offer")
            + "\nAmended offer base: USD 115000 per year; gross",
            None,
        ),
    ]
