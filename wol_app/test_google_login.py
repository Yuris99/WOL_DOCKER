"""Exercise signed ID tokens locally. No live Google, agent or power requests."""
import base64
import hashlib
import json
import time
from datetime import datetime, time as local_time, timedelta, timezone as dt_timezone
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command, CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from google.auth import crypt, jwt

from .auth import GOOGLE_ORIGIN
from .login import AUTHORIZE_URL, TOKEN_URL
from .models import Device, Preset, Run, WakeSchedule
from .services import token_digest


def response(data):
    reply = requests.Response()
    reply.status_code = 200
    reply._content = json.dumps(data).encode()
    return reply


@override_settings(
    DEBUG=False, ALLOWED_HOSTS=["wol.yuris.io", "testserver"], SESSION_COOKIE_SECURE=True,
    CSRF_COOKIE_SECURE=True, WOL_PASSWORD_LOGIN=False, WOL_GOOGLE_CLIENT_ID="unit-test-client",
    WOL_GOOGLE_CLIENT_SECRET="dummy-for-test", WOL_GOOGLE_ALLOWED_ACCOUNTS={"owner@example.invalid": "subject-1"},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class GoogleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_superuser("operator", password="test-only-password")
        cls.pc = Device.objects.create(name="Test PC", mac_address="02:00:00:00:00:01",
                                       broadcast_address="192.0.2.255", token_hash=token_digest("mock-device"))
        cls.pc.default_preset = Preset.objects.create(device=cls.pc, name="Default")
        cls.pc.save()
        cls.history = Run.objects.create(device=cls.pc, status=Run.Status.SUCCEEDED, expires_at=timezone.now())
        WakeSchedule.objects.create(device=cls.pc, weekdays=[0], local_time=local_time(7), enabled=True)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.signer = crypt.RSASigner(key, key_id="test")
        cls.public = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
        cls.wrong_signer = crypt.RSASigner(rsa.generate_private_key(public_exponent=65537, key_size=2048),
                                          key_id="test")

    def setUp(self):
        self.enterContext(self.settings(WOL_OWNER_ID=str(self.owner.pk)))
        self.client = Client(HTTP_HOST="wol.yuris.io")
        self.http = self.enterContext(patch("requests.Session.request", side_effect=AssertionError("network")))
        self.packet = self.enterContext(patch("wol_app.services.send_magic_packet", side_effect=AssertionError("WOL")))

    def begin(self, target="/"):
        result = self.client.post(reverse("google_start"), {"next": target}, secure=True)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.url.split("?")[0], AUTHORIZE_URL)
        self.params = {k: v[0] for k, v in parse_qs(urlsplit(result.url).query).items()}
        self.callback = {"code": "mock-code", "state": self.params["state"]}
        return result

    def complete(self, signer=None, **overrides):
        now = int(time.time())
        claims = {"iss": "https://accounts.google.com", "aud": settings.WOL_GOOGLE_CLIENT_ID,
                  "iat": now, "exp": now + 300, "sub": "subject-1", "nonce": self.params["nonce"],
                  "email": "Owner@example.invalid", "email_verified": True} | overrides
        token = jwt.encode(signer or self.signer, claims).decode()
        self.http.side_effect = [response({"id_token": token, "access_token": "not-used"}),
                                 response({"test": self.public})]
        return self.client.get(reverse("google_callback"), self.callback, secure=True)

    def assert_locked(self):
        self.assertEqual(self.client.get(reverse("state"), secure=True).status_code, 401)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(self.client.get("/admin/", secure=True).status_code, 302)

    def test_pkce_callback_and_original_data(self):
        result = self.begin("//example.invalid/")
        cookie = result.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(cookie["httponly"] and cookie["secure"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertLessEqual(int(cookie["max-age"]), 300)
        self.assertEqual(self.params["redirect_uri"], GOOGLE_ORIGIN + "/login/google/callback/")
        self.assertEqual(self.params["scope"], "openid email")
        self.assertEqual(self.params["code_challenge_method"], "S256")
        self.assertNotIn("code_verifier", self.params)
        self.assertNotIn(settings.WOL_GOOGLE_CLIENT_SECRET, result.url)
        pending = self.client.session.session_key
        success = self.complete()
        self.assertEqual(success.url, "/")
        self.assertIn("no-store", success["Cache-Control"])
        self.assertEqual(success["Referrer-Policy"], "no-referrer")
        self.assertNotEqual(pending, self.client.session.session_key)
        self.assertFalse(Session.objects.filter(pk=pending).exists())
        self.assertEqual(self.client.session[SESSION_KEY], str(self.owner.pk))
        self.assertEqual(get_user_model().objects.count(), 1)
        first, cert = self.http.call_args_list
        self.assertEqual(first.args, ("POST", TOKEN_URL))
        self.assertFalse(first.kwargs["allow_redirects"])
        self.assertFalse(cert.kwargs["allow_redirects"])
        sent = first.kwargs["data"]
        self.assertEqual(sent["redirect_uri"], self.params["redirect_uri"])
        self.assertEqual(sent["client_secret"], settings.WOL_GOOGLE_CLIENT_SECRET)
        verifier = sent["code_verifier"]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(self.params["code_challenge"], challenge)
        for value in [verifier, "not-used", self.params["nonce"], self.params["state"], "owner@example.invalid"]:
            self.assertNotIn(value, str(dict(self.client.session)))
        device, = self.client.get(reverse("state"), secure=True).json()["devices"]
        self.assertEqual(device["id"], str(self.pc.pk))
        self.assertEqual(device["default_preset_id"], self.pc.default_preset_id)
        self.assertTrue(device["wake_schedule"]["enabled"])
        self.assertEqual(device["runs"][0]["id"], str(self.history.pk))
        self.packet.assert_not_called()

    def test_google_clock_skew_boundaries(self):
        # Freeze the verifier clock only. Keep signature, issuer, nonce and audience checks real.
        now = int(time.time())
        fixed = datetime.fromtimestamp(now, dt_timezone.utc).replace(tzinfo=None)
        with patch("google.auth._helpers.utcnow", return_value=fixed):
            for seconds, status in [(1, 302), (9, 302), (10, 302), (11, 403), (30, 403)]:
                for claims in ({"iat": now + seconds}, {"iat": now - 300, "exp": now - seconds}):
                    with self.subTest(seconds=seconds, claims=claims):
                        self.begin()
                        result = self.complete(**claims)
                        self.assertEqual(result.status_code, status)
                        if status == 302:
                            self.assertEqual(self.client.session[SESSION_KEY], str(self.owner.pk))
                            self.client.post("/logout/", secure=True)
                        self.assert_locked()

    def test_bad_signatures_claims_and_account_pairs(self):
        for claim in [
            {"email": "other@example.invalid"}, {"sub": "other"}, {"sub": ""}, {"email": None},
            {"email_verified": False}, {"email_verified": "true"}, {"email_verified": 1},
            {"nonce": "wrong"}, {"iss": "other"}, {"aud": "wrong"}, {"azp": "wrong"},
            {"exp": 1}, {"iat": int(time.time()) + 300}, {"signer": self.wrong_signer},
        ]:
            with self.subTest(claim=claim):
                self.begin()
                result = self.complete(**claim)
                self.assertEqual(result.status_code, 403)
                self.assertNotIn(b"mock-code", result.content)
                self.assert_locked()
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_state_missing_forged_duplicated_or_from_another_browser(self):
        self.begin()
        url = reverse("google_callback")
        for state in [None, "wrong", "가짜", [self.callback["state"]] * 2]:
            query = {"code": "mock-code"}
            if state is not None:
                query["state"] = state
            self.assertEqual(self.client.get(url, query, secure=True).status_code, 403)
        other = Client(HTTP_HOST="wol.yuris.io")
        self.assertEqual(other.get(url, self.callback, secure=True).status_code, 403)
        self.http.assert_not_called()
        self.assert_locked()

    def test_one_use_after_denial_or_success(self):
        url = reverse("google_callback")
        for error in [{"error": "access_denied"}, {"code": ""}, {"code": ["first", "second"]}]:
            self.begin()
            self.assertEqual(self.client.get(url, self.callback | error, secure=True).status_code, 403)
            self.assertEqual(self.client.get(url, self.callback, secure=True).status_code, 403)
        self.http.assert_not_called()
        self.begin()
        self.assertEqual(self.complete().status_code, 302)
        self.assertEqual(self.client.get(url, self.callback, secure=True).status_code, 403)
        self.assertEqual(self.http.call_count, 2)

    def test_google_outage_never_enables_password_or_discloses_detail(self):
        for error in [requests.Timeout("private-detail"), response({}), response({"id_token": None})]:
            self.begin()
            self.http.side_effect = [error]
            result = self.client.get(reverse("google_callback"), self.callback, secure=True)
            self.assertEqual(result.status_code, 403)
            self.assertNotIn(b"private-detail", result.content)
            self.assert_locked()
            self.assertNotContains(self.client.get("/login/", secure=True), 'name="password"')

    def test_expired_challenge_and_expired_session(self):
        def expire():
            Session.objects.filter(pk=self.client.session.session_key).update(expire_date=timezone.now() - timedelta(1))
        self.begin()
        expire()
        self.assertEqual(self.client.get(reverse("google_callback"), self.callback, secure=True).status_code, 403)
        self.http.assert_not_called()
        self.begin()
        login = self.complete()
        self.assertLessEqual(int(login.cookies[settings.SESSION_COOKIE_NAME]["max-age"]), 8 * 3600)
        expire()
        self.assert_locked()

    def test_csrf_and_logout(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="wol.yuris.io")
        self.assertEqual(self.client.get(reverse("google_start"), secure=True).status_code, 405)
        self.assertEqual(self.client.post(reverse("google_start"), secure=True).status_code, 403)
        self.client.get("/login/", secure=True)
        self.client.defaults.update(HTTP_ORIGIN=GOOGLE_ORIGIN,
                                    HTTP_X_CSRFTOKEN=self.client.cookies[settings.CSRF_COOKIE_NAME].value)
        self.begin()
        self.assertEqual(self.complete().status_code, 302)
        self.assertEqual(self.client.get("/logout/", secure=True).status_code, 405)
        self.assertEqual(self.client.post("/logout/", secure=True).status_code, 403)
        self.client.defaults["HTTP_X_CSRFTOKEN"] = self.client.cookies[settings.CSRF_COOKIE_NAME].value
        self.assertEqual(self.client.post("/logout/", secure=True).status_code, 302)
        self.assert_locked()

    def test_admin_uses_same_login_and_requires_existing_staff_rights(self):
        self.assertEqual(self.client.get("/admin/", secure=True).status_code, 302)
        for path in ["/login/", reverse("admin:login")]:
            page = self.client.get(path, secure=True)
            self.assertContains(page, "Google로 로그인")
            self.assertNotContains(page, 'name="password"')
            form = {"username": self.owner.username, "password": "test-only-password"}
            self.assertEqual(self.client.post(path, form, secure=True).status_code, 403)
        self.begin("/admin/")
        self.assertEqual(self.complete().url, "/admin/")
        self.assertEqual(self.client.get("/admin/", secure=True).status_code, 200)
        self.assertEqual(self.client.post(reverse("admin:logout"), secure=True).status_code, 302)
        self.assert_locked()
        self.owner.is_staff = self.owner.is_superuser = False
        self.owner.save()
        self.begin("/admin/")
        self.assertEqual(self.complete().url, "/")
        self.assertEqual(self.client.get("/admin/", secure=True).status_code, 302)
        self.assertEqual(self.client.get(reverse("state"), secure=True).status_code, 200)

    def test_disabled_owner_missing_owner_and_reactivated_guest(self):
        guest = get_user_model().objects.create_superuser("GueST", password="test-only-password")
        self.owner.is_active = False
        self.owner.save()
        for pk in [self.owner.pk, guest.pk, 12345]:
            with self.subTest(pk=pk), self.settings(WOL_OWNER_ID=str(pk)):
                self.begin()
                self.assertEqual(self.complete().status_code, 403)
                self.assert_locked()

    def test_new_allowlist_revokes_session_and_device_writes(self):
        self.begin()
        self.complete()
        with self.settings(WOL_GOOGLE_ALLOWED_ACCOUNTS={"owner@example.invalid": "changed"}):
            url = reverse("wake", args=[self.pc.pk])
            result = self.client.post(url, {"action_ids": []}, content_type="application/json", secure=True)
            self.assertEqual(result.status_code, 401)
            self.assert_locked()
        self.assert_locked()
        self.packet.assert_not_called()
        self.assertEqual(Run.objects.count(), 1)

    def test_old_django_sessions_and_other_admin_are_denied(self):
        stranger = get_user_model().objects.create_superuser("other", password="test-only-password")
        for user in [stranger, self.owner]:
            self.client.force_login(user)
            self.assert_locked()
        with self.settings(WOL_PASSWORD_LOGIN=True):
            result = self.client.post("/admin/login/", {"username": "other", "password": "test-only-password"},
                                      secure=True)
            self.assertEqual(result.status_code, 200)
            self.assert_locked()

    def test_password_transition_and_session_revocation(self):
        with self.settings(WOL_PASSWORD_LOGIN=True):
            self.assertContains(self.client.get("/login/", secure=True), 'name="password"')
            data = {"username": self.owner.username, "password": "test-only-password"}
            self.assertEqual(self.client.post("/login/", data).status_code, 403)
            self.assertEqual(self.client.post("/login/", data, secure=True).status_code, 302)
            self.assertEqual(self.client.get("/admin/", secure=True).status_code, 200)
        self.assert_locked()
        with self.settings(WOL_PASSWORD_LOGIN=True):
            self.assert_locked()

    def test_disabled_wrong_host_and_missing_config(self):
        url = reverse("google_start")
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.post(url, secure=True, HTTP_HOST="testserver").status_code, 403)
        for config in [{"WOL_OWNER_ID": ""}, {"WOL_GOOGLE_CLIENT_SECRET": ""}, {"DEBUG": True},
                       {"WOL_GOOGLE_ALLOWED_ACCOUNTS": {}}, {"WOL_GOOGLE_ALLOWED_ACCOUNTS": ["*"]},
                       {"WOL_GOOGLE_CLIENT_ID": ""}, {"SESSION_COOKIE_SECURE": False}]:
            with self.subTest(config=config), self.settings(**config):
                self.assertEqual(self.client.post(url, secure=True).status_code, 403)
        self.http.assert_not_called()

    def test_google_owner_can_toggle_schedule_without_changing_key_or_history(self):
        self.begin()
        self.assertEqual(self.complete().status_code, 302)
        url = reverse("save_wake_schedule", args=[self.pc.pk])
        for enabled in (False, True):
            data = {"enabled": enabled, "weekdays": [0], "local_time": "07:00"}
            reply = self.client.post(url, data, secure=True, content_type="application/json")
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(WakeSchedule.objects.get(device=self.pc).enabled, enabled)
        self.pc.refresh_from_db()
        self.assertEqual(self.pc.token_hash, token_digest("mock-device"))
        self.assertEqual(self.pc.runs.get().pk, self.history.pk)
        self.packet.assert_not_called()

    def test_ownership_change_and_removed_staff_access(self):
        self.begin()
        self.assertEqual(self.complete().status_code, 302)
        self.owner.is_staff = False
        self.owner.save()
        self.assertEqual(self.client.get("/admin/", secure=True).status_code, 302)
        self.assertEqual(self.client.get(reverse("state"), secure=True).status_code, 200)
        with self.settings(WOL_OWNER_ID="12345"):
            self.assert_locked()
        self.assert_locked()

    def test_agent_bearer_independent_of_google_and_session(self):
        self.begin()
        self.complete()
        url = reverse("agent_claim", args=[self.pc.pk])
        payload = {"startup_id": "a" * 32, "actions": [], "startup": False}
        self.assertEqual(self.client.post(url, payload, content_type="application/json", secure=True).status_code, 401)
        with self.settings(WOL_OWNER_ID="", WOL_GOOGLE_ALLOWED_ACCOUNTS={}):
            agent = Client(enforce_csrf_checks=True)
            reply = agent.post(url, payload, content_type="application/json", HTTP_AUTHORIZATION="Bearer mock-device")
            self.assertEqual(reply.status_code, 200)
            self.assertIsNone(reply.json()["run"])
            self.assertEqual(agent.get(reverse("state"), HTTP_AUTHORIZATION="Bearer mock-device").status_code, 401)

    @patch("wol_app.management.commands.wol_recovery.serve")
    def test_private_recovery_socket_only_and_deadline(self, serve):
        module = "wol_app.management.commands.wol_recovery"
        def inspect(app, **kwargs):
            self.assertEqual(set(kwargs), {"unix_socket", "unix_socket_perms", "threads"})
            self.assertEqual(kwargs["unix_socket_perms"], "600")
            self.assertTrue(Path(kwargs["unix_socket"]).parent.is_dir())
            self.assertEqual(settings.ALLOWED_HOSTS, ["localhost"])
            browser = Client(HTTP_HOST="localhost", REMOTE_ADDR="localhost")
            self.assertContains(browser.get("/login/"), 'name="password"')
            self.assertNotContains(browser.get("/login/"), "Google로 로그인")
            data = {"username": self.owner.username, "password": "test-only-password"}
            self.assertEqual(browser.post("/login/", data).status_code, 302)
            self.assertEqual(browser.get(reverse("state")).status_code, 200)
            self.recovery_cookie = browser.session.session_key
            start_response = Mock()
            with patch(module + ".monotonic", return_value=float("inf")):
                self.assertEqual(app({}, start_response), [b""])
            self.assertEqual(start_response.call_args.args[0], "403 Forbidden")

        serve.side_effect = inspect
        with patch(module + ".os", name="posix-os") as platform, patch(module + ".socket") as sockets:
            platform.name = "posix"
            del sockets.AF_UNIX
            with self.assertRaises(CommandError):
                call_command("wol_recovery", stdout=StringIO())
            serve.assert_not_called()
            sockets.AF_UNIX = 1
            call_command("wol_recovery", stdout=StringIO())
        serve.assert_called_once()
        self.assertFalse(settings.WOL_PASSWORD_LOGIN)
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.recovery_cookie
        self.assert_locked()
