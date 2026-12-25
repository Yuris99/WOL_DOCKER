"""Offline checks of the deployment plans and both generations of HTTPS cookies."""
from datetime import datetime
from hashlib import sha256
import json
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from scripts.https_update import remote
from scripts.https_update.verify_public import check_login, check_http


# Independent of the release tool. Only the 14 December tag was present on the NAS.
WAKE_TAG = "pc-startup-web:weekday-4dae536-f6ac6e01"
WAKE_ID = "sha256:64d16d0b1553b3c7a4b6786e4081492bb4b7f693076d6f8568fb4dc1e2be014e"
GOOGLE_TAG = "pc-startup:google-test"
GOOGLE_ID = "sha256:" + "1" * 64


class ReleaseTests(SimpleTestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 21, 8, tzinfo=remote.KST)
        self.images = {WAKE_TAG: WAKE_ID, GOOGLE_TAG: GOOGLE_ID}
        self.live_id = WAKE_ID
        self.overlay = remote.HERE / "compose.wake.4dae536.yml"
        image, = [line.strip().removeprefix("image: ") for line in self.overlay.read_text(encoding="utf8").splitlines()
                  if line.strip().startswith("image: ")]
        self.service = {
            "image": image, "network_mode": "host", "command": remote.COMMAND,
            "environment": {"WOL_HTTPS": "1", "WOL_DATA_DIR": "/data", "WOL_ALLOWED_HOSTS": remote.DOMAIN,
                            "WOL_TRUSTED_ORIGINS": "https://" + remote.DOMAIN},
            "volumes": [{"target": "/data", "type": "bind", "source": str(remote.ROOT / "data")}],
        }
        self.read = self.enterContext(patch.object(remote, "read", side_effect=self.docker_response))

    def docker_response(self, args):
        # Exercise the real image_id() lookup. Never return an ID just by call order.
        if args[:-1] == ["docker", "image", "inspect", "--format", "{{.Id}}"]:
            if args[-1] not in self.images:
                raise RuntimeError("No such local image")
            return self.images[args[-1]]
        if args == ["docker", "inspect", "pc-startup-web-1"]:
            return json.dumps([{"State": {"Running": True}, "Image": self.live_id,
                                "Config": {"Cmd": remote.COMMAND},
                                "Mounts": [{"Destination": "/data", "Source": str(remote.ROOT / "data"), "RW": True}]}])
        self.assertEqual(args[:2], ["docker", "compose"])
        self.assertEqual(args[-3:], ["config", "--format", "json"])
        self.assertIn(str(self.overlay), args)
        web = self.service
        if str(remote.HERE / "compose.google.yml") in args:
            web = {**web, "image": GOOGLE_TAG, "environment": {**web["environment"], "WOL_PASSWORD_LOGIN": "1"}}
        return json.dumps({"services": {"web": web}})

    def test_rollback_always_keeps_historical_scheduler_and_proxy_overlay(self):
        self.assertEqual(sha256(self.overlay.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                         "436e389b33587a9726651ded441973dea024ba952b6c66284c8c0fd8bb074e3d")
        self.assertEqual(self.service["image"], WAKE_TAG)
        self.assertEqual(remote.IMAGE_ID, WAKE_ID)
        command = remote.plan("4dae536", False, self.now)
        self.assertIn("compose.nas.yml", command)
        self.assertIn("compose.wake.4dae536.yml", command)
        self.assertNotIn("compose.google.yml", command)
        self.assertTrue(command.endswith("up -d --no-deps --no-build --pull never web"))
        self.read.assert_any_call(["docker", "image", "inspect", "--format", "{{.Id}}", WAKE_TAG])

    @patch.dict("os.environ", WOL_GOOGLE_IMAGE_ID=GOOGLE_ID)
    def test_december_14_image_deploy_and_rollback(self):
        check = self.enterContext(patch.object(remote, "check_http"))
        self.enterContext(patch.object(remote, "HTTPConnection"))
        remote.plan("4dae536", True, self.now)
        deploy = remote.plan("google", False, self.now)
        self.assertLess(deploy.index("compose.nas.yml"), deploy.index("compose.wake.4dae536.yml"))
        self.assertLess(deploy.index("compose.wake.4dae536.yml"), deploy.index("compose.google.yml"))
        self.assertTrue(deploy.endswith("up -d --no-deps --no-build --pull never web"))
        self.live_id = self.images[GOOGLE_TAG]
        remote.plan("google", True, self.now)
        rollback = remote.plan("4dae536", False, self.now)
        self.assertIn("compose.wake.4dae536.yml", rollback)
        self.assertNotIn("compose.google.yml", rollback)
        self.live_id = self.images[self.service["image"]]
        remote.plan("4dae536", True, self.now)
        self.assertEqual([c.args[0] for c in check.call_args_list], ["4dae536", "google", "4dae536"])

    def test_missing_recorded_tag_stops_deployment_and_rollback_even_with_same_id(self):
        self.images["pc-startup:unrelated"] = self.images.pop(WAKE_TAG)
        for target in ("google", "4dae536"):
            with self.subTest(target=target), self.assertRaisesRegex(RuntimeError, "No such local image"):
                remote.plan(target, False, self.now)

    def test_reject_wrong_image_command_volume_or_wake_window(self):
        for change in [{"image": "pc-startup:demo"}, {"command": ["waitress-serve"]},
                       {"volumes": []}, {"environment": {"WOL_HTTPS": "0"}}]:
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                remote.validate({"services": {"web": self.service | change}}, "4dae536")
        for hour, minute in [(6, 55), (7, 0), (7, 5)]:
            with self.assertRaises(RuntimeError):
                remote.plan("4dae536", False, self.now.replace(hour=hour, minute=minute))
        self.images[WAKE_TAG] = GOOGLE_ID
        for target in ("google", "4dae536"):
            with self.assertRaisesRegex(RuntimeError, "Missing or changed 4dae536"):
                remote.plan(target, False, self.now)

    def test_cookie_names_and_google_only_form(self):
        token = b'<input name="csrfmiddlewaretoken">'
        google = b'<form action="/login/google/">' + token
        password = b'<input name="password">' + token
        new = "__Host-wol-csrf=test; Secure; Path=/"
        old = "csrftoken=test; Secure; Path=/"
        check_login("google", 200, [new], google)
        check_login("google", 200, [new], google + password)
        check_login("4dae536", 200, [old], password)
        for target, cookie, body in [
            ("google", old, google), ("4dae536", new, password), ("google", new, password),
            ("google", new.replace("Secure;", ""), google), ("google", new + "; Domain=invalid", google),
        ]:
            with self.subTest(target=target, cookie=cookie), self.assertRaises(RuntimeError):
                check_login(target, 200, [cookie], body)
        connection = Mock()
        page = Mock(status=200)
        page.headers.get_all.return_value = [new]
        page.read.return_value = google
        connection.getresponse.side_effect = [page, Mock(status=401)]
        check_http("google", connection)
        self.assertEqual([c.args for c in connection.request.call_args_list],
                         [("GET", "/login/"), ("GET", "/api/state/")])
