import json
import io
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import RestrictedError
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from client.client import Agent
from .models import Device, Preset, Run
from .services import (TASK_COLORS, TASK_ICONS, ensure_default_preset, normalize_mac,
                       queue_wake, send_magic_packet, token_digest, validate_catalog)


CATALOG = [{"id": "browser", "label": "Browser", "kind": "program"},
           {"id": "folder", "label": "Work folder", "kind": "folder"}]


class WorkflowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("operator", password="test-only-password")
        self.enterContext(self.settings(WOL_OWNER_ID=str(self.user.pk), WOL_PASSWORD_LOGIN=True,
                                        SESSION_COOKIE_SECURE=False, ALLOWED_HOSTS=["localhost", "testserver"]))
        self.client.defaults["HTTP_HOST"] = "localhost"
        self.client.post(reverse("login"), {"username": self.user.username, "password": "test-only-password"})
        self.device = Device.objects.create(name="Test PC", mac_address="00:11:22:33:44:55",
                                            broadcast_address="192.0.2.255", token_hash=token_digest("test-key"),
                                            actions=CATALOG)
        self.preset = Preset.objects.create(device=self.device, name="Default", action_ids=["browser"])
        self.device.default_preset = self.preset
        self.device.save()
        self.packet = patch("wol_app.services.send_magic_packet", return_value=True)
        self.send = self.packet.start()
        self.addCleanup(self.packet.stop)

    def post(self, name, payload, device=None, **kwargs):
        return self.client.post(reverse(name, args=[(device or self.device).pk]), json.dumps(payload),
                                content_type="application/json", **kwargs)

    def claim(self, startup=False, startup_id=None, device=None, key="test-key"):
        return self.post("agent_claim", {"actions": CATALOG, "startup": startup,
                         "startup_id": startup_id or uuid.uuid4().hex}, device=device,
                         HTTP_AUTHORIZATION="Bearer " + key)

    def complete(self, run, results=None):
        if results is None:
            results = [{"id": key, "status": "succeeded", "message": "Started"} for key in run.action_ids]
        return self.post("agent_complete", {"run_id": str(run.pk), "results": results},
                         HTTP_AUTHORIZATION="Bearer test-key")

    def test_online_task_request_does_not_send_wol(self):
        self.claim()
        response = self.post("wake", {"action_ids": ["browser"], "task_only": True})
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["packet_sent"])
        self.send.assert_not_called()
        self.assertEqual(self.claim().json()["run"]["action_ids"], ["browser"])

    def test_stale_task_only_request_does_not_wake_pc(self):
        response = self.post("wake", {"action_ids": ["browser"], "task_only": True})
        self.assertEqual(response.status_code, 400)
        self.send.assert_not_called()
        self.assertFalse(self.device.runs.exists())

    def test_operator_authentication_and_legacy_routes(self):
        anonymous = Client()
        self.assertEqual(anonymous.get(reverse("state")).status_code, 401)
        self.assertEqual(anonymous.get("/").status_code, 302)
        self.assertEqual(anonymous.post("/api/execute_cmd/").status_code, 404)

    def test_csrf_protects_wake_but_bearer_agent_does_not_use_cookies(self):
        browser = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        browser.cookies = self.client.cookies.copy()
        response = browser.post(reverse("wake", args=[self.device.pk]), '{"action_ids":[]}', content_type="application/json")
        self.assertEqual(response.status_code, 403)
        response = browser.post(reverse("agent_claim", args=[self.device.pk]),
                                json.dumps({"actions": CATALOG, "startup": False, "startup_id": uuid.uuid4().hex}), content_type="application/json",
                                HTTP_AUTHORIZATION="Bearer test-key")
        self.assertEqual(response.status_code, 200)

    def test_wrong_or_other_device_token_is_rejected(self):
        self.assertEqual(self.claim(key="wrong").status_code, 401)
        other = Device.objects.create(name="Other", mac_address="00:11:22:33:44:66",
                                      broadcast_address="192.0.2.255", token_hash=token_digest("different"))
        self.assertEqual(self.claim(device=other).status_code, 401)
        self.assertEqual(self.device.runs.count(), 0)

    def test_remote_selection_wins_over_default_and_is_consumed_once(self):
        self.assertEqual(self.post("wake", {"action_ids": ["folder"]}).status_code, 201)
        boot = uuid.uuid4().hex
        response = self.claim(True, boot).json()
        run = self.device.runs.get()
        self.assertEqual(response["run"]["action_ids"], ["folder"])
        self.assertEqual(run.source, "remote")
        self.assertEqual(self.complete(run).status_code, 200)
        self.assertIsNone(self.claim(True, boot).json()["run"])
        self.assertIsNone(self.claim().json()["run"])
        self.assertEqual(self.device.runs.count(), 1)

    def test_normal_start_uses_default_once_for_this_startup(self):
        boot = uuid.uuid4().hex
        run_data = self.claim(True, boot).json()["run"]
        self.assertEqual(run_data["source"], "default")
        self.assertEqual(run_data["action_ids"], ["browser"])
        run = self.device.runs.get()
        self.complete(run)
        self.assertIsNone(self.claim(True, boot).json()["run"])

    def test_lost_claim_response_can_be_recovered_by_same_agent_only(self):
        self.post("wake", {"action_ids": ["folder"]})
        session_id = uuid.uuid4().hex
        first = self.claim(True, session_id).json()["run"]
        self.assertEqual(self.claim(True, session_id).json()["run"]["id"], first["id"])
        self.assertIsNone(self.claim(True).json()["run"])
        self.complete(self.device.runs.get())
        self.assertIsNone(self.claim(True, session_id).json()["run"])

    def test_empty_remote_selection_suppresses_default(self):
        self.post("wake", {"action_ids": []})
        run = self.claim(True).json()["run"]
        self.assertEqual(run["source"], "remote")
        self.assertEqual(run["action_ids"], [])

    def test_expired_request_is_not_run_and_default_is_used(self):
        self.post("wake", {"action_ids": ["folder"]})
        remote = self.device.runs.get()
        remote.expires_at = timezone.now() - timedelta(seconds=1)
        remote.save()
        claimed = self.claim(True).json()["run"]
        remote.refresh_from_db()
        self.assertEqual(remote.status, Run.Status.EXPIRED)
        self.assertEqual(claimed["source"], "default")

    def test_new_request_cancels_old_pending_and_failed_send_rolls_back(self):
        self.post("wake", {"action_ids": ["browser"]})
        first = self.device.runs.get()
        self.post("wake", {"action_ids": ["folder"]})
        first.refresh_from_db()
        self.assertEqual(first.status, Run.Status.CANCELLED)
        self.send.side_effect = OSError("network unavailable")
        self.assertEqual(self.post("wake", {"action_ids": []}).status_code, 502)
        self.assertEqual(self.device.runs.filter(status="pending").get().action_ids, ["folder"])

    def test_unregistered_actions_and_invalid_json_are_rejected(self):
        for payload in ([], {"action_ids": ["../outside.cmd"]}, {"action_ids": ["browser", "browser"]},
                        {"action_ids": [True]}, {"action_ids": "browser"}):
            self.assertEqual(self.post("wake", payload).status_code, 400)
        self.send.assert_not_called()

    def test_pending_can_be_cancelled_but_running_cannot(self):
        self.post("wake", {"action_ids": ["browser"]})
        run = self.device.runs.get()
        url = reverse("cancel_run", args=[self.device.pk, run.pk])
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertIsNone(self.claim().json()["run"])
        self.post("wake", {"action_ids": ["browser"]})
        self.claim()
        run = self.device.runs.filter(status="running").get()
        self.assertEqual(self.client.post(reverse("cancel_run", args=[self.device.pk, run.pk])).status_code, 409)

    def test_completion_is_validated_and_idempotent(self):
        self.post("wake", {"action_ids": ["browser"]})
        self.claim()
        run = self.device.runs.get()
        self.assertEqual(self.complete(run, []).status_code, 400)
        self.assertEqual(self.complete(run).status_code, 200)
        self.assertEqual(self.complete(run).status_code, 200)
        self.assertEqual(self.complete(run, [{"id":"browser","status":"failed","message":"Different"}]).status_code, 409)

    def test_unfinished_run_becomes_unknown_without_replay(self):
        self.post("wake", {"action_ids": ["browser"]})
        self.claim()
        run = self.device.runs.get()
        run.expires_at = timezone.now() - timedelta(seconds=1)
        run.save()
        self.assertIsNone(self.claim().json()["run"])
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.UNKNOWN)
        self.assertEqual(self.complete(run).status_code, 200)

    def test_preset_save_default_and_cross_device_rejection(self):
        saved = self.post("save_preset", {"name":"Remote","action_ids":["folder"]}).json()
        self.assertEqual(self.post("set_default", {"preset_id":saved["id"]}).status_code, 200)
        self.assertEqual(self.claim(True).json()["run"]["action_ids"], ["folder"])
        other = Device.objects.create(name="Other", mac_address="00:11:22:33:44:66",
                                      broadcast_address="192.0.2.255", token_hash=token_digest("different"))
        foreign = Preset.objects.create(device=other, name="Other", action_ids=[])
        self.assertEqual(self.post("set_default", {"preset_id":foreign.pk}).status_code, 404)

    def test_registration_returns_key_once_without_leaking_it_in_state(self):
        response = self.client.post(reverse("register_device"),
            json.dumps({"name":"New PC","mac_address":"00-11-22-33-44-77","broadcast_address":"192.0.2.255","port":9}),
            content_type="application/json")
        self.assertEqual(response.status_code, 201)
        config = response.json()["config"]
        registered = Device.objects.get(pk=config["device_id"])
        self.assertEqual(registered.token_hash, token_digest(config["token"]))
        self.assertEqual(registered.default_preset.name, "기본")
        self.assertEqual(registered.default_preset.action_ids, [])
        self.assertEqual(registered.default_preset.device_id, registered.pk)
        self.assertEqual(registered.presets.count(), 1)
        ensure_default_preset(registered)
        self.assertEqual(registered.presets.count(), 1)
        self.assertNotIn(config["token"], self.client.get(reverse("state")).content.decode())
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_default_cannot_be_cleared_but_its_actions_can_be_empty(self):
        for payload in ({"preset_id": None}, {}):
            self.assertEqual(self.post("set_default", payload).status_code, 400)
        self.device.refresh_from_db()
        self.assertEqual(self.device.default_preset_id, self.preset.pk)
        self.assertEqual(self.post("save_preset", {"name": self.preset.name, "action_ids": []}).status_code, 200)
        self.assertEqual(self.claim(True).json()["run"]["action_ids"], [])

    def test_default_is_protected_from_admin_validation_and_deletion(self):
        for delete in (self.preset.delete, lambda: Preset.objects.filter(pk=self.preset.pk).delete()):
            with self.assertRaises(RestrictedError):
                delete()
        self.device.default_preset = None
        with self.assertRaises(ValidationError):
            self.device.full_clean()
        self.device.refresh_from_db()
        other = Device.objects.create(name="Other", mac_address="00:11:22:33:44:66",
                                      broadcast_address="192.0.2.255", token_hash=token_digest("other"))
        self.device.default_preset = other.presets.create(name="Other", action_ids=[])
        with self.assertRaises(ValidationError):
            self.device.full_clean()

    def test_pc_deletion_still_cascades_its_default_preset(self):
        device_id, preset_id = self.device.pk, self.preset.pk
        self.device.delete()
        self.assertFalse(Device.objects.filter(pk=device_id).exists())
        self.assertFalse(Preset.objects.filter(pk=preset_id).exists())

    def test_command_registration_also_creates_default_without_printing_key(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "agent.json"
            output = io.StringIO()
            call_command("register_pc", name="Command PC", mac="00:11:22:33:44:77",
                         broadcast="192.0.2.255", server="http://127.0.0.1:5050", port=9,
                         config=str(target), stdout=output)
            config = json.loads(target.read_text(encoding="utf-8"))
            registered = Device.objects.get(pk=config["device_id"])
            self.assertEqual(registered.default_preset.name, "기본")
            self.assertEqual(registered.default_preset.action_ids, [])
            self.assertNotIn(config["token"], output.getvalue())

    def test_catalog_decoration_round_trip_omits_unknown_values_and_private_fields(self):
        actions = [dict(CATALOG[0], icon="server", color="teal", path="C:/private/app.exe", args=["private"]),
                   dict(CATALOG[1], icon=["future-icon"], color={"future": "color"})]
        response = self.post("agent_claim", {"actions": actions, "startup": False, "startup_id": uuid.uuid4().hex},
                             HTTP_AUTHORIZATION="Bearer test-key")
        self.assertEqual(response.status_code, 200)
        self.device.refresh_from_db()
        expected = [dict(CATALOG[0], icon="server", color="teal"), CATALOG[1]]
        self.assertEqual(self.device.actions, expected)
        self.assertEqual(self.client.get(reverse("state")).json()["devices"][0]["actions"], expected)

    def test_bad_registration_and_catalog_are_rejected(self):
        response = self.client.post(reverse("register_device"), '{"name":"Bad","mac_address":"GGGGGGGGGGGG","broadcast_address":"x"}',
                                    content_type="application/json")
        self.assertEqual(response.status_code, 400)
        bad = CATALOG + [dict(CATALOG[0])]
        response = self.post("agent_claim", {"actions":bad,"startup":False}, HTTP_AUTHORIZATION="Bearer test-key")
        self.assertEqual(response.status_code, 400)

    def test_status_uses_recent_agent_response_not_arp(self):
        self.assertFalse(self.client.get(reverse("state")).json()["devices"][0]["agent_online"])
        self.claim()
        self.assertTrue(self.client.get(reverse("state")).json()["devices"][0]["agent_online"])
        self.device.refresh_from_db()
        self.device.last_seen = timezone.now() - timedelta(minutes=1)
        self.device.save()
        self.assertFalse(self.client.get(reverse("state")).json()["devices"][0]["agent_online"])

    def test_heartbeat_renews_lease_and_presence_without_claiming_another_run(self):
        session = uuid.uuid4().hex
        run_id = self.claim(True, session).json()["run"]["id"]
        run = self.device.runs.get(pk=run_id)
        before = run.expires_at
        later = timezone.now() + timedelta(minutes=9)
        with patch("wol_app.views.timezone.now", return_value=later):
            response = self.post("agent_heartbeat", {"run_id": run_id, "startup_id": session},
                                 HTTP_AUTHORIZATION="Bearer test-key")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(self.client.get(reverse("state")).json()["devices"][0]["agent_online"])
        run.refresh_from_db()
        self.device.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertEqual(self.device.last_seen, later)
        self.assertGreater(run.expires_at, before)
        self.assertEqual(run.expires_at, later + timedelta(minutes=10))
        self.assertEqual(self.device.runs.count(), 1)

    def test_heartbeat_rejects_other_sessions_and_tokens(self):
        session = uuid.uuid4().hex
        run_id = self.claim(True, session).json()["run"]["id"]
        self.device.refresh_from_db()
        before = self.device.last_seen
        payload = {"run_id": run_id, "startup_id": session}
        self.assertEqual(self.post("agent_heartbeat", payload, HTTP_AUTHORIZATION="Bearer wrong").status_code, 401)
        for invalid in (dict(payload, startup_id=uuid.uuid4().hex), dict(payload, run_id=str(uuid.uuid4()))):
            self.assertEqual(self.post("agent_heartbeat", invalid, HTTP_AUTHORIZATION="Bearer test-key").status_code, 409)
        for invalid in (dict(payload, startup_id="bad"), dict(payload, run_id=[]), dict(payload, run_id=None)):
            self.assertEqual(self.post("agent_heartbeat", invalid, HTTP_AUTHORIZATION="Bearer test-key").status_code, 400)
        self.device.refresh_from_db()
        self.assertEqual(self.device.last_seen, before)

    def test_heartbeat_does_not_revive_expired_or_completed_work(self):
        session = uuid.uuid4().hex
        run_id = self.claim(True, session).json()["run"]["id"]
        run = self.device.runs.get(pk=run_id)
        run.expires_at = timezone.now() - timedelta(seconds=1)
        run.save()
        payload = {"run_id": run_id, "startup_id": session}
        self.assertEqual(self.post("agent_heartbeat", payload, HTTP_AUTHORIZATION="Bearer test-key").status_code, 409)
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.UNKNOWN)
        self.assertEqual(self.complete(run).status_code, 200)
        self.assertEqual(self.post("agent_heartbeat", payload, HTTP_AUTHORIZATION="Bearer test-key").status_code, 409)

    def test_agent_restart_and_new_logon_use_server_default_at_most_once_each(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "agent.json"
            config.write_text(json.dumps({"server_url": "http://localhost", "device_id": str(self.device.pk),
                "token": "test-key", "actions": [dict(action, path=str(Path(directory) / action["id"])) for action in CATALOG]}), encoding="utf-8")
            def transport(endpoint, payload):
                result = self.post("agent_" + endpoint, payload, HTTP_AUTHORIZATION="Bearer test-key")
                self.assertEqual(result.status_code, 200, result.content)
                return result.json()
            for identity in ("a" * 32, "a" * 32, "b" * 32):
                with patch("client.client.windows_login_id", return_value=identity):
                    agent = Agent(config, dry_run=True)
                agent.post = transport
                agent.start()
                self.assertEqual(self.device.runs.count(), 1 if identity == "a" * 32 else 2)
            self.assertEqual(self.device.runs.filter(status=Run.Status.SUCCEEDED).count(), 2)

    def test_agent_and_server_full_round_trip_without_os_execution(self):
        self.post("wake", {"action_ids": ["folder"]})
        decorated = [dict(action, icon="server", color="teal") for action in CATALOG]
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "agent.json"
            config_path.write_text(json.dumps({"server_url":"http://localhost","device_id":str(self.device.pk),
                "token":"test-key","actions":[dict(action, path=str(Path(directory) / action["id"])) for action in decorated]}), encoding="utf-8")
            agent = Agent(config_path, dry_run=True)
            def transport(endpoint, payload):
                result = self.post("agent_" + endpoint, payload, HTTP_AUTHORIZATION="Bearer test-key")
                self.assertEqual(result.status_code, 200, result.content)
                return result.json()
            agent.post = transport
            with patch("client.client.subprocess.Popen") as launch:
                agent.poll(startup=True)
                agent.poll()
                launch.assert_not_called()
            run = self.device.runs.get()
            self.assertEqual(run.status, Run.Status.SUCCEEDED)
            self.assertEqual(run.action_ids, ["folder"])
            self.assertEqual(run.results[0]["status"], "succeeded")
            self.device.refresh_from_db()
            self.assertEqual(self.device.actions, decorated)

    @override_settings(WOL_PREVIEW=True)
    def test_preview_never_sends_wol_and_rejects_real_agents(self):
        self.packet.stop()
        with patch("wol_app.services.socket.socket") as socket:
            self.assertEqual(self.post("wake", {"action_ids":[]}).status_code, 201)
            socket.assert_not_called()
        self.assertEqual(self.claim().status_code, 403)


class PacketTests(TestCase):
    @override_settings(WOL_PREVIEW=False)
    def test_magic_packet_and_validation_before_network(self):
        for value in ("00:11:22:33:44:55", "00-11-22-33-44-55", "001122334455"):
            with patch("wol_app.services.socket.socket") as socket:
                send_magic_packet(value, "192.0.2.255", 9)
                packet = socket.return_value.__enter__.return_value.sendto.call_args.args[0]
                self.assertEqual(packet, b"\xff" * 6 + bytes.fromhex("001122334455") * 16)
                self.assertEqual(len(packet), 102)
        for args in (("GGGGGGGGGGGG", "192.0.2.255", 9),
                     ("001122334455", "192.0.2.1 & marker", 9),
                     ("001122334455", "192.0.2.255", True)):
            with patch("wol_app.services.socket.socket") as socket:
                with self.assertRaises(ValueError):
                    send_magic_packet(*args)
                socket.assert_not_called()


class CatalogTests(SimpleTestCase):
    def test_all_supported_icons_and_colours_survive_validation(self):
        for icon in TASK_ICONS:
            for color in TASK_COLORS:
                action = dict(CATALOG[0], icon=icon, color=color)
                self.assertEqual(validate_catalog([action]), [action])

    def test_optional_invalid_or_absent_values_do_not_break_legacy_catalogs(self):
        self.assertEqual(validate_catalog(CATALOG), CATALOG)
        for value in (None, "", "future", "<script>", 1, True, [], {}, ["server"]):
            self.assertEqual(validate_catalog([dict(CATALOG[0], icon=value, color=value)]), [CATALOG[0]])
        self.assertEqual(validate_catalog([dict(CATALOG[0], icon="server", color="future")]),
                         [dict(CATALOG[0], icon="server")])


class DefaultPresetMigrationTests(TransactionTestCase):
    def test_upgrade_preserves_choices_and_fills_only_missing_defaults(self):
        previous = [("wol_app", "0003_run_agent_session_id")]
        current = [("wol_app", "0004_required_default_preset")]
        executor = MigrationExecutor(connection)
        executor.migrate(previous)
        try:
            apps = executor.loader.project_state(previous).apps
            OldDevice, OldPreset = apps.get_model("wol_app", "Device"), apps.get_model("wol_app", "Preset")

            def device(name):
                return OldDevice.objects.create(name=name, mac_address="00:11:22:33:44:55",
                    broadcast_address="192.0.2.255", token_hash=token_digest("test-key"), actions=CATALOG)

            chosen, missing, named, foreign = [device(name) for name in ("Chosen", "Missing", "Named", "Foreign")]
            saved = OldPreset.objects.create(device=chosen, name="My startup", action_ids=["browser"])
            chosen.default_preset = saved
            chosen.save()
            existing = OldPreset.objects.create(device=named, name="기본", action_ids=["folder"])
            foreign.default_preset = saved
            foreign.save()
            executor = MigrationExecutor(connection)
            executor.migrate(current)
            for item in (chosen, missing, named, foreign):
                item.refresh_from_db()
            self.assertEqual(chosen.default_preset_id, saved.pk)
            self.assertEqual(OldPreset.objects.get(pk=saved.pk).action_ids, ["browser"])
            self.assertEqual(named.default_preset_id, existing.pk)
            self.assertEqual(OldPreset.objects.get(pk=existing.pk).action_ids, ["folder"])
            for item in (missing, foreign):
                preset = OldPreset.objects.get(pk=item.default_preset_id)
                self.assertEqual((preset.device_id, preset.name, preset.action_ids), (item.pk, "기본", []))
            self.assertEqual(OldPreset.objects.count(), 4)
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())


@override_settings(DEBUG=False)
class StaticAssetTests(SimpleTestCase):
    def test_windows_plain_text_association_cannot_block_javascript(self):
        with patch("mimetypes.guess_type", return_value=("text/plain", None)):
            response = self.client.get("/static/js/wake_on_lan.js")
            try:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "text/javascript; charset=utf-8")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                self.assertTrue(b"".join(response.streaming_content).startswith(b'"use strict"'))
            finally:
                response.close()

    def test_stylesheet_has_css_type_even_with_wrong_windows_association(self):
        with patch("mimetypes.guess_type", return_value=("text/plain", None)):
            response = self.client.get("/static/css/styles.css")
            try:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "text/css; charset=utf-8")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            finally:
                response.close()
