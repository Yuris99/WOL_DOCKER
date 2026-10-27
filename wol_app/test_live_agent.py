"""Opt-in Windows check: real HTTP and a harmless 52-second script in a temporary directory."""
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from django.test import LiveServerTestCase, override_settings
from django.utils import timezone

from client.client import Agent, windows_login_id
from .models import Device, Preset, Run
from .services import device_data, token_digest


@unittest.skipUnless(os.name == "nt" and os.environ.get("WOL_LIVE_CHECK") == "1",
                     "Set WOL_LIVE_CHECK=1 to run the 52-second Windows check")
@override_settings(WOL_PREVIEW=False)
class LiveAgentTests(LiveServerTestCase):
    def test_real_script_keeps_presence_and_restart_does_not_replay(self):
        identity = windows_login_id()
        self.assertIsNotNone(identity, "Interactive logon identity is required for this check")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script, marker = root / "long_task.py", root / "proof.txt"
            script.write_text("from pathlib import Path\nimport time\np=Path(__file__).with_name('proof.txt')\n"
                              "p.write_text('started', encoding='utf-8')\ntime.sleep(52)\n"
                              "p.write_text('completed', encoding='utf-8')\n", encoding="utf-8")
            action = {"id": "long-task", "label": "Temporary long task", "kind": "script"}
            device = Device.objects.create(name="Live check only", mac_address="02:00:00:00:00:01",
                broadcast_address="192.0.2.255", token_hash=token_digest("test-only-key"), actions=[action])
            preset = Preset.objects.create(device=device, name="Default", action_ids=[action["id"]])
            device.default_preset = preset
            device.save()
            config = root / "agent.json"
            config.write_text(json.dumps({"server_url": self.live_server_url, "device_id": str(device.pk),
                "token": "test-only-key", "actions": [dict(action, path=str(script))]}), encoding="utf-8")
            agent = Agent(config)
            errors = []
            def run():
                try:
                    agent.start()
                except BaseException as error:
                    errors.append(error)
            thread = threading.Thread(target=run, daemon=True)
            with patch("wol_app.services.send_magic_packet") as packet:
                thread.start()
                try:
                    deadline = time.monotonic() + 10
                    while not marker.exists() and time.monotonic() < deadline:
                        time.sleep(0.05)
                    self.assertTrue(marker.exists(), errors)
                    time.sleep(46)
                    device.refresh_from_db()
                    running = device.runs.get()
                    self.assertEqual(running.status, Run.Status.RUNNING)
                    self.assertTrue(device_data(device)["agent_online"])
                    self.assertLess((timezone.now() - device.last_seen).total_seconds(), 20)
                    self.assertGreater((running.expires_at - running.created_at).total_seconds(), 630)
                finally:
                    thread.join(timeout=70)
                self.assertFalse(thread.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(marker.read_text(encoding="utf-8"), "completed")
                self.assertEqual(device.runs.get().status, Run.Status.SUCCEEDED)
                restarted = Agent(config)
                restarted.execute = Mock(side_effect=AssertionError("Repeated execution after restart"))
                restarted.start()
                restarted.execute.assert_not_called()
                self.assertEqual(device.runs.count(), 1)
                packet.assert_not_called()
            # Separate processes must agree without exposing the user's session data.
            command = [os.sys.executable, "-B", "-c", "from client.client import windows_login_id; print(windows_login_id())"]
            first = subprocess.check_output(command, text=True).strip()
            second = subprocess.check_output(command, text=True).strip()
            self.assertEqual(first, identity)
            self.assertEqual(second, identity)
