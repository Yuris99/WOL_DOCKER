import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from client.execlist.start_orca_server import start_server


class OrcaLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.command = self.root / "orca.exe"
        self.command.touch()

    def test_existing_runtime_is_preserved_without_starting_another(self):
        response = Mock(stdout=json.dumps({"ok": True, "result": {"runtime": {"reachable": True}}}))
        with patch("client.execlist.start_orca_server.subprocess.run", return_value=response), \
             patch("client.execlist.start_orca_server.subprocess.Popen") as launch:
            self.assertEqual(start_server(self.command, self.root / "logs"), 0)
            launch.assert_not_called()

    def test_server_is_backgrounded_without_creating_pairing_offer(self):
        response = Mock(stdout=json.dumps({"ok": False}))
        process = Mock()
        process.wait.side_effect = subprocess.TimeoutExpired("orca", 2)
        with patch("client.execlist.start_orca_server.subprocess.run", return_value=response), \
             patch("client.execlist.start_orca_server.subprocess.Popen", return_value=process) as launch:
            self.assertEqual(start_server(self.command, self.root / "logs"), 0)
            self.assertEqual(launch.call_args.args[0], [str(self.command), "serve", "--no-pairing"])
            self.assertEqual(launch.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_profile_refusal_is_reported_without_force_or_retry(self):
        response = Mock(stdout="{}")
        process = Mock()
        process.wait.return_value = 3
        with patch("client.execlist.start_orca_server.subprocess.run", return_value=response), \
             patch("client.execlist.start_orca_server.subprocess.Popen", return_value=process) as launch:
            self.assertEqual(start_server(self.command, self.root / "logs"), 3)
            launch.assert_called_once()

    def test_missing_installation_does_not_start_a_different_program(self):
        with patch("client.execlist.start_orca_server.subprocess.Popen") as launch:
            with self.assertRaises(FileNotFoundError):
                start_server(self.root / "missing.exe", self.root / "logs")
            launch.assert_not_called()
