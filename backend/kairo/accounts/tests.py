import uuid

from django.test import Client, TransactionTestCase

from .models import User


class IsolationTests(TransactionTestCase):
    def test_sessions(self):
        password = uuid.uuid4().hex
        user = User.objects.create_user("owner", password=password)
        other = User.objects.create_user("other")
        a = Client(enforce_csrf_checks=True)
        b = Client()
        b.force_login(other)
        url = "/api/v1/session/"
        csrf = a.get(url).json()["csrfToken"]
        credentials = {"username": user.username, "password": password}
        self.assertEqual(a.post(url, credentials).status_code, 403)
        login = a.post(url, credentials, HTTP_X_CSRFTOKEN=csrf)
        token = login.json()["csrfToken"]
        self.assertNotEqual(token, csrf)
        options = {"content_type": "application/json", "HTTP_X_CSRFTOKEN": token}
        self.assertEqual(
            a.patch(
                "/api/v1/settings/", {"time_zone": "Asia/Kathmandu"}, **options
            ).status_code,
            200,
        )
        self.assertEqual(b.get("/api/v1/settings/").json()["time_zone"], "UTC")
        options["HTTP_IDEMPOTENCY_KEY"] = str(uuid.uuid4())
        test = "/api/v1/jobs/test/"
        response = a.post(test, {}, **options)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), a.post(test, {}, **options).json())
        self.assertEqual(a.post(test, {"delay": 3}, **options).status_code, 409)
        self.assertEqual(b.get(response["Location"]).status_code, 404)
        self.assertEqual(b.get("/api/v1/metrics/").json(), [])
        self.assertNotIn("lease_token", response.json())
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(a.delete(url, HTTP_X_CSRFTOKEN=token).status_code, 200)
        self.assertEqual(a.get(response["Location"]).status_code, 403)
