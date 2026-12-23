import uuid

from django.test import Client, TransactionTestCase, override_settings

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


@override_settings(SIGNUP_ENABLED=True)
class SignupTests(TransactionTestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        session = self.client.get("/api/v1/session/").json()
        self.assertTrue(session["signupEnabled"])
        self.headers = {
            "HTTP_X_CSRFTOKEN": session["csrfToken"],
            "content_type": "application/json",
        }
        password = uuid.uuid4().hex
        self.data = {
            "username": "newuser",
            "password1": password,
            "password2": password,
        }
        self.url = "/api/v1/signup/"

    def test_registration(self):
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        response = self.client.post(
            self.url, {**self.data, "is_staff": True}, **self.headers
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn(self.data["password1"], response.content.decode())
        user = User.objects.get(username="newuser")
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertFalse(self.client.get("/api/v1/session/").json()["authenticated"])
        self.assertEqual(
            self.client.post(self.url, self.data, **self.headers).status_code, 400
        )
        login = self.client.post(
            "/api/v1/session/",
            {"username": user.username, "password": self.data["password1"]},
            **self.headers,
        )
        self.assertTrue(login.json()["authenticated"])

    def test_password_validation(self):
        for changes in (
            {"password2": "mismatch"},
            {"password1": "123", "password2": "123"},
        ):
            response = self.client.post(
                self.url, {**self.data, **changes}, **self.headers
            )
            self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="newuser").exists())

    def test_disabled(self):
        with override_settings(SIGNUP_ENABLED=False):
            self.assertEqual(
                self.client.post(self.url, self.data, **self.headers).status_code, 403
            )
