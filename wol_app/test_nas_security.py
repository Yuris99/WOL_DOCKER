from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from waitress.adjustments import Adjustments

from .models import Device, Run, WakeSchedule


class GuestTests(TestCase):
    def setUp(self):
        # Even a mistakenly reactivated account must not have access.
        self.guest = get_user_model().objects.create_user("GuEsT", password="test-only-password")
        self.enterContext(self.settings(WOL_OWNER_ID=str(self.guest.pk), WOL_PASSWORD_LOGIN=True,
                                        SESSION_COOKIE_SECURE=False, ALLOWED_HOSTS=["localhost"]))
        self.client.defaults["HTTP_HOST"] = "localhost"
        self.pc = Device.objects.create(name="Test PC", mac_address="02:00:00:00:00:01",
                                        broadcast_address="192.0.2.255")

    def test_login_and_session_restore_denied(self):
        response = self.client.post(reverse("login"), {
            "username": self.guest.username, "password": "test-only-password",
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.force_login(self.guest)
        self.assertEqual(self.client.get(reverse("state")).status_code, 401)
        self.assertEqual(self.client.get("/").status_code, 302)

    @patch("wol_app.services.send_magic_packet")
    def test_guest_cannot_wake_or_schedule(self, packet):
        for backend, status in [("wol_app.auth.OperatorBackend", 401),
                                ("django.contrib.auth.backends.ModelBackend", 403)]:
            with self.subTest(backend=backend), override_settings(AUTHENTICATION_BACKENDS=[backend]):
                self.client.force_login(self.guest)
                self.assertEqual(self.client.get(reverse("state")).status_code, status)
                self.assertEqual(self.client.get(reverse("state")).status_code, 401)
                for view, args, data in [
                    ("register_device", [], {}),
                    ("wake", [self.pc.pk], {"action_ids": []}),
                    ("save_wake_schedule", [self.pc.pk],
                     {"weekdays": [0, 1, 2, 3, 4], "local_time": "07:00", "enabled": True}),
                ]:
                    self.client.force_login(self.guest)
                    response = self.client.post(reverse(view, args=args), data, content_type="application/json")
                    self.assertEqual(response.status_code, status)
        packet.assert_not_called()
        self.assertFalse(Run.objects.exists())
        self.assertFalse(WakeSchedule.objects.exists())


class GuestUpgradeTests(TransactionTestCase):
    def test_upgrade_keeps_guest_and_only_disables_that_account(self):
        users = get_user_model().objects
        guest = users.create_user("GUEST")
        operator = users.create_user("operator")
        before = list(users.order_by("pk").values())
        for row in before:
            if row["id"] == guest.pk:
                row["is_active"] = False
        executor = MigrationExecutor(connection)
        try:
            executor.migrate([("wol_app", "0004_required_default_preset")])
            MigrationExecutor(connection).migrate([("wol_app", "0006_disable_guest")])
            self.assertEqual(list(users.order_by("pk").values()), before)
            self.assertTrue(users.get(pk=operator.pk).is_active)
            self.assertFalse(WakeSchedule.objects.exists())
        finally:
            MigrationExecutor(connection).migrate(executor.loader.graph.leaf_nodes())


class NasProxyTests(TestCase):
    @patch("wol_app.management.commands.serve_wol.Thread")
    @patch("wol_app.management.commands.serve_wol.serve")
    def test_scheduler_preserves_single_https_proxy(self, serve, thread):
        call_command("serve_wol", "--listen=192.168.219.122:5050", "--trusted-proxy=192.168.219.122",
                     "--trusted-proxy-headers=x-forwarded-proto")
        thread.return_value.start.assert_called_once()
        options = serve.call_args.kwargs.copy()
        self.assertEqual(options.pop("listen"), "192.168.219.122:5050")
        config = Adjustments(**options)
        self.assertEqual(config.trusted_proxy, "192.168.219.122")
        self.assertEqual(config.trusted_proxy_headers, {"x-forwarded-proto"})
        self.assertTrue(config.clear_untrusted_proxy_headers)
        call_command("serve_wol")
        self.assertEqual(serve.call_args.kwargs, {"listen": "127.0.0.1:5050"})

    def test_partial_or_wildcard_proxy_rejected(self):
        for args in [("--trusted-proxy=192.0.2.1",), ("--trusted-proxy-headers=x-forwarded-proto",),
                     ("--trusted-proxy=*", "--trusted-proxy-headers=x-forwarded-proto"),
                     ("--trusted-proxy=192.0.2.1", "--trusted-proxy-headers=x-forwarded-host")]:
            with self.subTest(args=args), self.assertRaises(CommandError):
                call_command("serve_wol", *args)
