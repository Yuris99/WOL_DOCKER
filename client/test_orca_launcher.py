import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from client.execlist.start_orca_server import runtime_ready, start_server

MODULE = "client.execlist.start_orca_server."


class OrcaLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.command = self.root / "orca.exe"
        self.command.touch()

    def test_existing_runtime_is_preserved_without_starting_another(self):
        response = Mock(returncode=0, stdout=json.dumps({"ok": True, "result": {"runtime": {"reachable": True}}}))
        with patch("client.execlist.start_orca_server.subprocess.run", return_value=response), \
             patch("client.execlist.start_orca_server.subprocess.Popen") as launch:
            self.assertEqual(start_server(self.command, self.root / "logs"), 0)
            launch.assert_not_called()

    def test_server_waits_for_reachable_runtime_without_creating_pairing_offer(self):
        process = Mock()
        process.poll.return_value = None
        with patch(MODULE + "runtime_ready", side_effect=[False, False, True]) as ready, \
             patch(MODULE + "time.sleep"), \
             patch("client.execlist.start_orca_server.subprocess.Popen", return_value=process) as launch:
            self.assertEqual(start_server(self.command, self.root / "logs"), 0)
            self.assertEqual(ready.call_count, 3)
            self.assertEqual(launch.call_args.args[0], [str(self.command), "serve", "--no-pairing"])
            self.assertEqual(launch.call_args.kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
            process.terminate.assert_not_called()

    def test_profile_refusal_is_reported_without_force_or_retry(self):
        process = Mock()
        process.poll.return_value = 3
        with patch(MODULE + "runtime_ready", return_value=False), \
             patch("client.execlist.start_orca_server.subprocess.Popen", return_value=process) as launch:
            self.assertEqual(start_server(self.command, self.root / "logs"), 3)
            launch.assert_called_once()
            process.terminate.assert_not_called()

    def test_alive_but_unreachable_process_fails_and_only_spawned_process_is_stopped(self):
        process = Mock()
        process.poll.return_value = None
        with patch(MODULE + "runtime_ready", return_value=False), \
             patch(MODULE + "time.monotonic", side_effect=[0, 36]), \
             patch(MODULE + "subprocess.Popen", return_value=process):
            self.assertEqual(start_server(self.command, self.root / "logs"), 1)
        process.terminate.assert_called_once()
        process.wait.assert_called_once_with(timeout=5)
        self.assertIn("did not become reachable", (self.root / "logs/orca-server.log").read_text())

    def test_successful_process_exit_alone_is_not_readiness(self):
        process = Mock()
        process.poll.return_value = 0
        with patch(MODULE + "runtime_ready", return_value=False), \
             patch(MODULE + "time.monotonic", side_effect=[0, 36]), \
             patch(MODULE + "subprocess.Popen", return_value=process):
            self.assertEqual(start_server(self.command, self.root / "logs"), 1)
        process.terminate.assert_not_called()

    def test_runtime_probe_rejects_bad_status_or_timeout(self):
        for content in ("invalid", "null", "[]", "{}", '{"ok":true,"result":null}',
                        '{"ok":true,"result":{"runtime":{"reachable":false}}}'):
            with patch(MODULE + "subprocess.run", return_value=Mock(returncode=0, stdout=content)):
                self.assertFalse(runtime_ready(self.command))
        with patch(MODULE + "subprocess.run", side_effect=subprocess.TimeoutExpired("orca", 3)):
            self.assertFalse(runtime_ready(self.command))

    def test_missing_installation_does_not_start_a_different_program(self):
        with patch("client.execlist.start_orca_server.subprocess.Popen") as launch:
            with self.assertRaises(FileNotFoundError):
                start_server(self.root / "missing.exe", self.root / "logs")
            launch.assert_not_called()
