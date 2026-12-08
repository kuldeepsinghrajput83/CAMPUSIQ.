from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User

from .base import PASSWORD, BaseAPITest, make_student

LOGIN, REFRESH, LOGOUT = "/api/v1/auth/login/", "/api/v1/auth/refresh/", "/api/v1/auth/logout/"
PWD, ME = "/api/v1/auth/password/change/", "/api/v1/auth/me/"


class AuthTests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.student = make_student(self.w, 1)
        self.c = APIClient()

    def login(self, username="EN0001", password=PASSWORD, **extra):
        return self.c.post(LOGIN, {"username": username, "password": password, **extra}, format="json")

    def test_login_all_roles(self):
        for username in ("EN0001", "EMP001", "admin1"):
            r = self.login(username)
            self.assertEqual(r.status_code, 200, r.content)
            self.assertIn("access", r.data)
            self.assertIn("refresh", r.data)
            self.assertEqual(r.data["user"]["username"], username)

    def test_passwords_are_hashed(self):
        pw = User.objects.get(username="EN0001").password
        self.assertNotEqual(pw, PASSWORD)
        self.assertIn("$", pw)  # "<algorithm>$..." hash format, never plaintext

    def test_wrong_password_and_unknown_user(self):
        self.assertEqual(self.login(password="nope").status_code, 401)
        self.assertEqual(self.login(username="ghost").status_code, 401)

    def test_role_mismatch_rejected(self):
        self.assertEqual(self.login(role="ADMIN").status_code, 401)
        self.assertEqual(self.login(role="STUDENT").status_code, 200)

    def test_inactive_user_cannot_login(self):
        User.objects.filter(username="EN0001").update(is_active=False)
        self.assertEqual(self.login().status_code, 401)

    def test_refresh_rotates_and_old_token_is_blacklisted(self):
        old = self.login().data["refresh"]
        r = self.c.post(REFRESH, {"refresh": old}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(r.data["refresh"], old)
        self.assertEqual(self.c.post(REFRESH, {"refresh": old}, format="json").status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        data = self.login().data
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
        self.assertEqual(self.c.post(LOGOUT, {"refresh": data["refresh"]}, format="json").status_code, 204)
        self.assertEqual(self.c.post(REFRESH, {"refresh": data["refresh"]}, format="json").status_code, 401)
        self.assertEqual(self.c.post(LOGOUT, {"refresh": data["refresh"]}, format="json").status_code, 400)

    def test_logout_with_someone_elses_token_forbidden(self):
        other = APIClient().post(LOGIN, {"username": "EMP001", "password": PASSWORD}, format="json").data["refresh"]
        mine = self.login().data
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {mine['access']}")
        self.assertEqual(self.c.post(LOGOUT, {"refresh": other}, format="json").status_code, 403)

    def test_logout_requires_auth(self):
        self.assertEqual(APIClient().post(LOGOUT, {"refresh": "x"}, format="json").status_code, 401)

    def _authed(self):
        d = self.login().data
        self.c.credentials(HTTP_AUTHORIZATION=f"Bearer {d['access']}")
        return d

    def test_password_change_success_revokes_tokens(self):
        d = self._authed()
        new = "An0ther!Strong#Pass9"
        r = self.c.post(PWD, {"old_password": PASSWORD, "new_password": new, "confirm_password": new}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.c.post(REFRESH, {"refresh": d["refresh"]}, format="json").status_code, 401)
        fresh = APIClient()
        self.assertEqual(fresh.post(LOGIN, {"username": "EN0001", "password": PASSWORD}, format="json").status_code, 401)
        self.assertEqual(fresh.post(LOGIN, {"username": "EN0001", "password": new}, format="json").status_code, 200)

    def test_password_change_validation(self):
        self._authed()
        bad = [
            {"old_password": "wrong", "new_password": "An0ther!Strong#Pass9", "confirm_password": "An0ther!Strong#Pass9"},
            {"old_password": PASSWORD, "new_password": "An0ther!Strong#Pass9", "confirm_password": "different"},
            {"old_password": PASSWORD, "new_password": "12345678", "confirm_password": "12345678"},
            {"old_password": PASSWORD, "new_password": PASSWORD, "confirm_password": PASSWORD},
        ]
        for payload in bad:
            self.assertEqual(self.c.post(PWD, payload, format="json").status_code, 400, payload)

    def test_me(self):
        self.assertEqual(self.c.get(ME).status_code, 401)
        self._authed()
        r = self.c.get(ME)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["role"], "STUDENT")
        self.assertEqual(r.data["profile"]["enrollment_no"], "EN0001")

    def test_me_patch_cannot_change_role(self):
        self._authed()
        r = self.c.patch(ME, {"first_name": "New", "role": "ADMIN"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["role"], "STUDENT")
        self.assertEqual(r.data["first_name"], "New")

    def test_login_is_throttled(self):
        codes = [self.login(password="bad").status_code for _ in range(12)]
        self.assertIn(429, codes)
