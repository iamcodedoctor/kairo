from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.test import TransactionTestCase

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.mailbox.fakes import message
from kairo.mailbox.models import Communication, Mailbox

from .commitments import projection
from .corrections import correct
from .models import Application, CommitmentRevision, ReminderIntent
from .schedules import instant, safe_link
from .timeline import IDENTITY, ingest

NOW = datetime(2027, 1, 1, 10, tzinfo=UTC)
INVITE = "We invite you to interview"
UPDATE = "We updated the arrangements"
RECEIPT = "We received your application"
TASKS = "Please confirm availability [reply] by 2027-01-03T10:00Z.\nPlease complete assessment [test] by 2027-01-04T12:00Z."


def calendar(sequence=0, start="20270105T140000Z", status="CONFIRMED", uid="first"):
    return f"""BEGIN:VCALENDAR
METHOD:REQUEST
BEGIN:VEVENT
UID:{uid}
SEQUENCE:{sequence}
DTSTART:{start}
STATUS:{status}
SUMMARY:Technical interview
X-ROUND:2
LOCATION:Remote
URL:https://example.org/meeting
END:VEVENT
END:VCALENDAR"""


class CommitmentTests(TransactionTestCase):
    def setUp(self):
        self.now = NOW
        self.enterContext(
            patch("django.utils.timezone.now", side_effect=lambda: self.now)
        )
        self.user = User.objects.create_user("commitments")
        self.other = User.objects.create_user("other")
        self.client.force_login(self.user)
        with owner_scope(self.user.pk):
            self.box = Mailbox.objects.create(
                owner=self.user,
                identity=IDENTITY,
                state="disconnected",
                start=NOW,
                created_at=NOW,
            )
        self.index = 0

    def mail(
        self,
        phrase=UPDATE,
        details="",
        cal="",
        sent=False,
        attachment=False,
        thread=None,
        role="Developer",
        identifier="A1",
    ):
        self.index += 1
        with owner_scope(self.user.pk):
            source = Communication.objects.create(
                owner=self.user,
                mailbox=self.box,
                message_id=str(self.index),
                thread_id=thread or str(self.index),
                received_at=NOW - timedelta(hours=1) + timedelta(seconds=self.index),
                sent=sent,
                state="ready",
            )
        text = (
            f"{phrase} for the {role} role at Acme. Application ID: {identifier}."
            if phrase
            else ""
        )
        if details:
            text += "\n" + details
        msg = message("Offer" if attachment else "Update", text, sent=sent)
        if cal:
            msg.add_attachment(cal, subtype="calendar")
        if attachment:
            msg.add_attachment(b"unsupported", maintype="application", subtype="pdf")
        event = ingest(
            owner=self.user, source_id=source.pk, revision=1, raw=msg.as_bytes()
        )
        self.assertIsNotNone(event)
        if event.application_id:
            self.app = event.application_id
        return event

    def entries(self, app=None):
        with owner_scope(self.user.pk):
            item = Application.objects.get(pk=app or self.app)
            return {e["key"]: e for e in projection(item, self.now)}

    def active(self, app=None):
        with owner_scope(self.user.pk):
            return list(
                ReminderIntent.objects.filter(
                    application_id=app or self.app, active=True
                ).values_list("revision_id", flat=True)
            )

    def api(self, payload=None):
        path = f"/api/v1/applications/{self.app}/commitments/"
        return (
            self.client.get(path)
            if payload is None
            else self.client.post(path, payload, content_type="application/json")
        )

    def edit(self, entry, **values):
        data = {**entry["data"], **values}
        result = self.api(
            {
                "revision": str(entry["revision"].pk),
                "version": self.api().json()["version"],
                "commit": True,
                "data": data,
            }
        )
        self.assertEqual(result.status_code, 200, result.content)

    def move(self, event, action, target=None):
        kwargs = {
            "owner": self.user,
            "event_id": event.pk,
            "version": event.version,
            "action": action,
            "target": target,
        }
        impact = correct(**kwargs)
        self.assertTrue(any("reminders" in line for line in impact["changes"]))
        correct(**kwargs, versions=impact["versions"])
        with owner_scope(self.user.pk):
            event.refresh_from_db()

    def test_reschedule_replay_conflict_cancel(self):
        first = self.mail(INVITE, cal=calendar())
        original = self.active()
        self.assertEqual(len(original), 2)
        self.mail("", cal=calendar(1, "20270106T120000Z"))
        latest = self.active()
        self.assertEqual(len(latest), 2)
        self.assertNotEqual(original, latest)
        ingest(owner=self.user, source_id=first.source_id, revision=1, raw=b"replay")
        self.mail(INVITE, cal=calendar())
        self.assertEqual(self.active(), latest)
        current = self.entries()["first"]
        self.assertEqual(current["instant"].day, 6)
        self.assertEqual(current["data"]["round"], "2")
        self.assertEqual(len(current["history"]), 3)
        self.mail("", cal=calendar(1, "20270106T130000Z"))
        self.assertEqual(self.entries()["first"]["status"], "Review")
        self.assertFalse(self.active())
        self.mail("", cal=calendar(2, status="CANCELLED"))
        self.assertEqual(self.entries()["first"]["status"], "Canceled")
        self.assertFalse(self.active())
        with owner_scope(self.user.pk):
            self.assertEqual(Application.objects.get().stage, "Interview")

    def test_slots_dst_and_elapsed(self):
        self.mail(
            INVITE,
            "Proposed times [slots]: Friday 11 or Monday 12",
            cal=calendar(start="20261225T120000Z"),
        )
        self.assertEqual(self.entries()["first"]["status"], "Elapsed")
        self.assertEqual(len(self.entries()["slots"]["data"]["alternatives"]), 2)
        self.assertFalse(self.active())
        for wall, zone in [
            ("2027-03-14T02:15", "America/New_York"),
            ("2027-11-07T01:15", "America/New_York"),
            ("2027-03-14T08:00", "IST"),
            ("2027-03-14T08:00", "Bad/Zone"),
        ]:
            self.assertIsNone(instant(wall, zone)[0])
        self.assertEqual(
            instant("2027-11-07T01:15-04:00", "America/New_York")[0].hour, 5
        )
        self.assertFalse(safe_link("javascript:alert(1)"))
        self.mail(
            "",
            cal=calendar(1, "20270108T120000").replace("DTSTART:", "DTSTART;TZID=IST:"),
        )
        self.assertEqual(self.entries()["first"]["status"], "Review")
        self.assertFalse(self.active())

    def test_tasks_deadline_fulfillment_and_terminal(self):
        self.mail(INVITE, TASKS)
        self.assertEqual(len(self.active()), 4)
        self.mail(
            UPDATE,
            "Revised deadline to complete assessment [test] by 2027-01-05T12:00Z.",
        )
        self.assertEqual(len(self.entries()["test"]["history"]), 2)
        self.mail(
            "I confirm the requested action",
            "I confirm my availability [reply].",
            sent=True,
        )
        self.assertEqual(self.entries()["reply"]["status"], "Completed")
        self.assertEqual(len(self.active()), 2)
        self.now = NOW + timedelta(days=5)
        self.assertEqual(self.entries()["test"]["status"], "Overdue")
        with owner_scope(self.user.pk):
            self.assertEqual(Application.objects.get().stage, "Interview")
        self.mail(
            UPDATE,
            "Please submit documents [docs] by 2027-02-01T12:00Z even after closure.",
        )
        self.mail("We confirm your hiring")
        self.assertEqual(self.entries()["test"]["status"], "Canceled")
        self.assertEqual(self.entries()["docs"]["status"], "Outstanding")
        self.assertEqual(len(self.active()), 2)

    def test_date_only_and_dismissal(self):
        self.mail(
            INVITE,
            "Please reply [day] by 2027-01-01 Asia/Kolkata.\nPlease submit CV [cv] by 2027-01-02.",
        )
        self.assertFalse(self.active())
        self.assertEqual(self.entries()["cv"]["status"], "Review")
        self.assertEqual(self.entries()["day"]["status"], "Outstanding")
        self.now = NOW + timedelta(hours=10)
        self.assertEqual(self.entries()["day"]["status"], "Overdue")
        for status in ["Dismissed", "Outstanding", "Completed"]:
            self.edit(self.entries()["day"], status=status)
            self.assertEqual(
                self.entries()["day"]["status"],
                "Overdue" if status == "Outstanding" else status,
            )
            self.now += timedelta(seconds=1)

    def test_terms_and_attachment(self):
        self.mail(
            "We offer you employment",
            "Offer base: USD 90000-110000 per year; gross, subject to checks",
        )
        offer = self.entries()["Offer-base"]
        self.assertEqual(offer["data"]["high"], "110000")
        self.assertEqual(offer["data"]["conditions"], "gross, subject to checks")
        counter = self.mail(
            "I propose a counteroffer",
            "Counteroffer base: USD 120000 per year",
            sent=True,
        )
        self.assertEqual(counter.application.stage, "Negotiation")
        self.mail("We amended the offer", "Amended offer base: USD 115000 per year")
        self.assertEqual(len(self.entries()["Offer-base"]["history"]), 2)
        accepted = self.mail("I accept the offer", sent=True)
        self.assertEqual(accepted.application.stage, "Offer Received")
        self.assertEqual(self.entries()["acceptance"]["status"], "Accepted")
        missing = self.mail("", attachment=True)
        self.assertIsNone(missing.application_id)
        self.assertIn("unsupported", missing.reason)
        self.assertEqual(self.mail("We confirm your hiring").application.stage, "Hired")

    def test_manual_preview_staleness_and_isolation(self):
        self.mail(RECEIPT)
        data = {
            "version": 1,
            "data": {
                "kind": "appointment",
                "title": "Panel",
                "start": "2027-01-06T10:00",
                "zone": "Europe/London",
                "status": "Confirmed",
            },
        }
        self.assertEqual(len(self.api(data).json()["entries"]), 1)
        self.assertFalse(self.entries())
        self.assertFalse(self.active())
        data["commit"] = True
        self.assertEqual(self.api(data).status_code, 200)
        self.assertEqual(len(self.active()), 2)
        self.assertEqual(self.api(data).status_code, 409)
        self.client.force_login(self.other)
        self.assertEqual(self.api().status_code, 404)
        self.assertEqual(self.api(data).status_code, 404)
        with owner_scope(self.other.pk):
            self.assertFalse(CommitmentRevision.objects.exists())
            self.assertFalse(ReminderIntent.objects.exists())

    def test_dependent_moves_and_undo(self):
        receipt = self.mail(RECEIPT)
        invitation = self.mail(
            INVITE, TASKS + "\nBudget base: EUR 60000 per year", cal=calendar()
        )
        self.mail("", cal=calendar(1, "20270107T120000Z"))
        other = self.mail(RECEIPT, role="Designer", identifier="B")
        origin = receipt.application_id
        self.move(invitation, "assign", other.application_id)
        self.assertFalse(self.entries(origin))
        self.assertEqual(len(self.entries()), 4)
        self.assertEqual(len(self.active()), 6)
        self.move(invitation, "undo")
        self.assertEqual(len(self.entries(origin)), 4)
        self.assertFalse(self.active())
        self.move(invitation, "split")
        separate = invitation.application_id
        self.assertEqual(len(self.entries(separate)), 4)
        self.move(invitation, "merge", origin)
        self.assertEqual(len(self.active(origin)), 6)
        self.move(invitation, "undo")
        self.assertEqual(len(self.active(separate)), 6)
        self.assertFalse(self.active(origin))

    def test_clock_reminder_windows_and_reopening(self):
        self.mail(INVITE, cal=calendar())
        self.now = datetime(2027, 1, 5, 13, 30, tzinfo=UTC)
        self.assertEqual(len(self.api().json()["entries"][0]["reminders"]), 1)
        self.now += timedelta(hours=1)
        entry = self.api().json()["entries"][0]
        self.assertFalse(entry["reminders"])
        self.assertEqual(entry["status"], "Elapsed")
        self.now = NOW
        self.mail("We rejected your application")
        self.assertFalse(self.active())
        self.mail("We reopened your application and invite you to interview")
        self.assertEqual(self.entries()["first"]["status"], "Canceled")
        self.assertFalse(self.active())

    def test_stale_source_and_calendar_controls(self):
        event = self.mail(
            INVITE,
            cal=calendar().replace(
                "END:VEVENT",
                "BEGIN:VALARM\nURL:https://example.org/ignored\nEND:VALARM\nEND:VEVENT",
            ),
        )
        self.assertEqual(
            self.entries()["first"]["data"]["link"], "https://example.org/meeting"
        )
        with owner_scope(self.user.pk):
            Communication.objects.filter(pk=event.source_id).update(revision=2)
        current = self.api().json()["entries"][0]
        self.assertEqual(current["status"], "Review")
        self.assertFalse(current["reminders"])
        invalid = self.mail(
            "", cal=calendar().replace("END:VEVENT", "RRULE:FREQ=WEEKLY\nEND:VEVENT")
        )
        self.assertTrue(invalid.reason)
        self.assertIsNone(invalid.application_id)

    def test_conflicting_pay_and_manual_resolution(self):
        self.mail("We offer you employment", "Offer base: USD 120000 per year")
        self.mail(UPDATE, "Offer base: USD 100000 per year")
        self.assertEqual(self.entries()["Offer-base"]["status"], "Review")
        self.edit(self.entries()["Offer-base"], low="110000")
        self.assertEqual(self.entries()["Offer-base"]["status"], "Offer")
        self.assertEqual(len(self.entries()["Offer-base"]["history"]), 3)

    def test_duplicate_dismissed_task_and_renewal(self):
        self.mail(RECEIPT, "Please submit ID [id].")
        self.edit(self.entries()["id"], status="Dismissed")
        self.now += timedelta(minutes=2)
        self.index = 4000
        self.mail(UPDATE, "Please submit ID [id].")
        self.assertEqual(self.entries()["id"]["status"], "Dismissed")
        self.mail(UPDATE, "Please again submit ID [id].")
        self.assertEqual(self.entries()["id"]["status"], "Outstanding")
        self.assertFalse(self.active())

    def test_sent_reply_requires_unique_same_thread_request(self):
        self.mail(INVITE, TASKS, thread="discussion")
        text = "I confirm my availability [reply]."
        unrelated = self.mail("", text, sent=True, thread="other")
        self.assertIsNone(unrelated.application_id)
        self.assertEqual(self.entries()["reply"]["status"], "Outstanding")
        self.mail("", text, sent=True, thread="discussion")
        self.assertEqual(self.entries()["reply"]["status"], "Completed")
        self.assertEqual(self.entries()["test"]["status"], "Outstanding")
