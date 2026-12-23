from unittest.mock import patch
from uuid import uuid4

from django.test import TransactionTestCase

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope

from .models import Application

URL = "/api/v1/applications/"
DATA = {
    "company": "Example",
    "role": "Designer",
    "stage": "Applied",
    "notes": "",
    "archived": False,
    "applied": None,
    "demo": False,
}


class TrackerTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user("tracker")
        self.other = User.objects.create_user("outsider")
        self.client.force_login(self.user)

    def test_versions_archive_restore_and_isolation(self):
        result = self.client.post(URL, DATA, content_type="application/json")
        self.assertEqual(result.status_code, 201)
        item = result.json()
        detail = URL + item["id"] + "/"
        item.update(stage="Interview", notes="Panel", archived=True)
        updated = self.client.put(detail, item, content_type="application/json").json()
        self.assertEqual(updated["version"], 2)
        self.assertEqual(len(updated["history"]), 2)
        self.assertEqual(
            self.client.put(detail, item, content_type="application/json").status_code,
            409,
        )
        updated["archived"] = False
        self.assertFalse(
            self.client.put(detail, updated, content_type="application/json").json()[
                "archived"
            ]
        )
        self.client.force_login(self.other)
        self.assertFalse(self.client.get(URL).json()["records"])
        self.assertEqual(
            self.client.put(detail, item, content_type="application/json").status_code,
            404,
        )
        with owner_scope(self.other.pk):
            self.assertFalse(Application.objects.exists())

    def test_demo_is_virtual_until_edited(self):
        key = uuid4()
        row = dict(DATA, subject="Update", body="Two roles", expected="review")
        with patch("kairo.applications.views.samples", return_value={key: row}):
            record = self.client.get(URL).json()["records"][0]
            self.assertEqual(record["stage"], "Review")
            self.assertNotIn("scenario", record["evidence"])
            with owner_scope(self.user.pk):
                self.assertFalse(Application.objects.exists())
            record.update(stage="Offer Received", demo=False)
            path = URL + str(key) + "/"
            response = self.client.put(path, record, content_type="application/json")
            self.assertTrue(response.json()["demo"])
            self.assertEqual(
                self.client.put(
                    path, record, content_type="application/json"
                ).status_code,
                409,
            )
            self.assertEqual(len(self.client.get(URL).json()["records"]), 1)

    def test_empty_and_invalid(self):
        self.assertEqual(self.client.get(URL).json()["records"], [])
        self.assertEqual(
            self.client.post(
                URL,
                {**DATA, "role": "", "company": ""},
                content_type="application/json",
            ).status_code,
            400,
        )
        for key in ("role", "company"):
            partial = self.client.post(
                URL, {**DATA, key: ""}, content_type="application/json"
            )
            self.assertEqual(partial.status_code, 201)
            self.assertEqual(partial.json()[key], "")
        self.client.logout()
        self.assertEqual(self.client.get(URL).status_code, 403)
