from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from .models import Device, Preset, Run, WakeOccurrence, WakeSchedule
from .services import claim_run, queue_wake
from .wake_scheduler import dispatch_due


MONDAY = datetime(2026, 12, 7, 7, tzinfo=ZoneInfo("Asia/Seoul"))
WEEKDAYS = [0, 1, 2, 3, 4]


def make_device(name="Test PC"):
    return Device.objects.create(name=name, mac_address="02:00:00:00:00:01",
                                 broadcast_address="192.0.2.255")


class ScheduleApiTests(TestCase):
    def test_operator_saves_and_disables_the_selected_pc_only(self):
        user = get_user_model().objects.create_user("schedule-operator", password="test-only-password")
        self.enterContext(self.settings(WOL_OWNER_ID=str(user.pk), WOL_PASSWORD_LOGIN=True,
                                        SESSION_COOKIE_SECURE=False, ALLOWED_HOSTS=["localhost", "testserver"]))
        target, other = make_device(), make_device("Other")
        url = reverse("save_wake_schedule", args=[target.pk])
        payload = {"weekdays": WEEKDAYS, "local_time": "07:00", "enabled": True}

        def save(client, data, **headers):
            return client.post(url, data, content_type="application/json", **headers)

        self.assertEqual(save(self.client, payload).status_code, 401)
        browser = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        browser.get(reverse("login"))
        browser.post(reverse("login"), {"username": user.username, "password": "test-only-password",
                                         "csrfmiddlewaretoken": browser.cookies[settings.CSRF_COOKIE_NAME].value})
        self.assertEqual(save(browser, payload).status_code, 403)
        browser.get("/")
        csrf = {"HTTP_X_CSRFTOKEN": browser.cookies[settings.CSRF_COOKIE_NAME].value}
        for invalid in [{"weekdays": []}, {"weekdays": [False]}, {"weekdays": [1, 1]}, {"weekdays": [7]},
                        {"local_time": "24:00"}, {"local_time": "07:00:15"}, {"enabled": "true"}]:
            with self.subTest(invalid=invalid):
                self.assertEqual(save(browser, payload | invalid, **csrf).status_code, 400)
        self.assertEqual(save(browser, payload, **csrf).json(), payload | {"last_occurrence": None})
        saved = {row["id"]: row["wake_schedule"] for row in browser.get(reverse("state")).json()["devices"]}
        self.assertIsNone(saved[str(other.pk)])
        self.assertTrue(saved[str(target.pk)]["enabled"])
        self.assertFalse(save(browser, payload | {"enabled": False}, **csrf).json()["enabled"])
        self.assertEqual(WakeSchedule.objects.count(), 1)


class ScheduleDispatchTests(TransactionTestCase):
    def setUp(self):
        self.device = make_device()
        self.schedule = WakeSchedule.objects.create(device=self.device, weekdays=WEEKDAYS,
                                                    local_time=time(7), enabled=True)
        WakeSchedule.objects.filter(pk=self.schedule.pk).update(updated_at=MONDAY - timedelta(days=1))
        clock = patch("wol_app.wake_scheduler.timezone.now", return_value=MONDAY)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    @patch("wol_app.services.send_magic_packet", return_value=True)
    def test_seoul_weekdays_current_minute_only(self, packet):
        for days in range(7):
            for offset in (-1, 4, 15, 60, 3600):
                self.clock.return_value = MONDAY + timedelta(days=days, seconds=offset)
                dispatch_due()
        self.assertEqual(packet.call_count, 5)
        packet.assert_called_with("02:00:00:00:00:01", "192.0.2.255", 9)
        occurrences = WakeOccurrence.objects.order_by("scheduled_for")
        self.assertEqual(list(occurrences.values_list("scheduled_for", flat=True)),
                         [MONDAY + timedelta(days=day) for day in WEEKDAYS])
        self.assertEqual(set(occurrences.values_list("status", flat=True)), {WakeOccurrence.Status.SENT})
        self.assertFalse(Run.objects.exists())
        self.device.refresh_from_db()
        self.assertIsNone(self.device.last_seen)

    @patch("wol_app.services.send_magic_packet")
    def test_disabled_and_newly_enabled_schedules_do_not_backfill(self, packet):
        WakeSchedule.objects.filter(pk=self.schedule.pk).update(enabled=False)
        dispatch_due()
        self.clock.return_value += timedelta(seconds=20)
        WakeSchedule.objects.filter(pk=self.schedule.pk).update(enabled=True, updated_at=self.clock.return_value)
        dispatch_due()
        self.clock.return_value += timedelta(seconds=60)
        dispatch_due()
        packet.assert_not_called()
        self.assertFalse(WakeOccurrence.objects.exists())

    @patch("wol_app.services.send_magic_packet")
    def test_first_tick_after_missed_minute_does_not_catch_up(self, packet):
        self.clock.return_value = MONDAY + timedelta(minutes=1)
        dispatch_due()
        packet.assert_not_called()
        self.assertFalse(WakeOccurrence.objects.exists())

    @patch("wol_app.services.send_magic_packet")
    def test_overlapping_worker_and_reopened_connection_keep_one_claim(self, packet):
        def other_worker():
            try:
                dispatch_due()
            finally:
                connections.close_all()

        def send(*args):
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual(WakeOccurrence.objects.get().status, WakeOccurrence.Status.UNCONFIRMED)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(other_worker).result(timeout=5)
            return True

        packet.side_effect = send
        dispatch_due()
        connection.close()
        dispatch_due()
        packet.assert_called_once()
        self.assertEqual(WakeOccurrence.objects.get().status, WakeOccurrence.Status.SENT)

    @patch("wol_app.services.send_magic_packet", side_effect=KeyboardInterrupt)
    def test_interrupted_send_is_unconfirmed_and_never_replayed(self, packet):
        with self.assertRaises(KeyboardInterrupt):
            dispatch_due()
        dispatch_due()
        packet.assert_called_once()
        self.assertEqual(WakeOccurrence.objects.get().status, WakeOccurrence.Status.UNCONFIRMED)

    @patch("wol_app.services.send_magic_packet", side_effect=OSError("test failure"))
    def test_failed_send_is_recorded_once(self, packet):
        with self.assertLogs("wol_app.wake_scheduler", level="ERROR"):
            dispatch_due()
        dispatch_due()
        packet.assert_called_once()
        self.assertEqual(WakeOccurrence.objects.get().status, WakeOccurrence.Status.FAILED)

    @override_settings(WOL_PREVIEW=True)
    @patch("wol_app.services.socket.socket")
    def test_preview_cannot_send_and_manual_request_keeps_priority(self, socket):
        self.device.actions = [{"id": "manual"}, {"id": "orca"}]
        self.device.default_preset = Preset.objects.create(device=self.device, name="기본", action_ids=["orca"])
        self.device.save()
        queued, _ = queue_wake(self.device, ["manual"])
        dispatch_due()
        self.assertEqual(self.device.runs.get().pk, queued.pk)
        self.assertEqual(WakeOccurrence.objects.get().status, WakeOccurrence.Status.PREVIEW)
        claimed = claim_run(self.device, "startup-1", "startup-1")
        self.assertEqual((claimed.pk, claimed.source, claimed.action_ids), (queued.pk, "remote", ["manual"]))
        claimed.status = Run.Status.SUCCEEDED
        claimed.save(update_fields=["status"])
        default = claim_run(self.device, "startup-2", "startup-2")
        self.assertEqual((default.source, default.action_ids), ("default", ["orca"]))
        socket.assert_not_called()
