import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

from client.client import Agent, load_config, single_instance, install_startup


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "agent.json"
        self.config = {"server_url":"http://127.0.0.1:5050",
                       "device_id":"00000000-0000-0000-0000-000000000001","token":"test-key",
                       "actions":[{"id":"editor","label":"Editor","kind":"program","path":str(self.root / "editor.exe"),"args":[]}],
                       "default_action_ids":["editor"]}
        self.path.write_text(json.dumps(self.config),encoding="utf-8")

    def agent(self):
        return Agent(self.path,dry_run=True)

    def test_unknown_action_cannot_become_a_path_or_shell_command(self):
        agent=self.agent()
        with patch("client.client.subprocess.Popen") as program, patch("client.client.subprocess.run") as script:
            results=agent.execute(["../outside.cmd", "editor"])
            self.assertEqual([r["status"] for r in results],["failed","succeeded"])
            program.assert_not_called()
            script.assert_not_called()

    def test_catalog_never_sends_local_paths_or_arguments(self):
        self.assertEqual(self.agent().catalog(),[{"id":"editor","label":"Editor","kind":"program"}])

    def test_catalog_sends_optional_icons_and_colours_without_paths_or_arguments(self):
        self.config["actions"][0].update(icon="server", color="teal", args=["private-argument"], extra="private")
        self.path.write_text(json.dumps(self.config), encoding="utf-8")
        self.assertEqual(self.agent().catalog(), [
            {"id": "editor", "label": "Editor", "kind": "program", "icon": "server", "color": "teal"}
        ])

    def test_catalog_keeps_unknown_decoration_values_for_server_compatibility(self):
        self.config["actions"][0].update(icon="future-icon", color="future-color")
        self.path.write_text(json.dumps(self.config), encoding="utf-8")
        self.assertEqual(self.agent().catalog()[0]["icon"], "future-icon")
        self.assertEqual(self.agent().catalog()[0]["color"], "future-color")

    def test_completed_result_is_retried_without_reexecuting_actions(self):
        agent=self.agent()
        run={"id":"one","action_ids":["editor"]}
        agent.post=Mock(side_effect=URLError("offline"))
        agent.execute=Mock(return_value=[{"id":"editor","status":"succeeded","message":"started"}])
        with self.assertRaises(URLError):
            agent.process({"run":run,"default_action_ids":["editor"]})
        agent.execute.assert_called_once()
        restarted=self.agent()
        restarted.post=Mock(return_value={"recorded":True})
        restarted.execute=Mock()
        restarted.flush_result()
        restarted.process({"run":run,"default_action_ids":["editor"]})
        restarted.execute.assert_not_called()
        self.assertNotIn("outbox",restarted.state)

    def test_startup_retry_uses_same_startup_id(self):
        agent=self.agent()
        agent.post=Mock(side_effect=[URLError("offline"),{"run":None,"default_action_ids":[]}])
        with patch("client.client.time.sleep"):
            agent.start()
        calls=agent.post.call_args_list
        self.assertEqual(calls[0].args[1]["startup_id"],calls[1].args[1]["startup_id"])

    def test_offline_start_uses_cached_default_after_wait(self):
        agent=self.agent()
        agent.state["default_action_ids"]=["editor"]
        agent.post=Mock(side_effect=URLError("offline"))
        agent.execute=Mock(return_value=[])
        with patch("client.client.time.monotonic",side_effect=[0,31]):
            agent.start()
        agent.execute.assert_called_once_with(["editor"])

    def test_duplicate_agent_is_rejected(self):
        with single_instance(self.path):
            with self.assertRaises(RuntimeError):
                with single_instance(self.path):
                    self.fail("Should not acquire same lock twice")

    def test_config_rejects_relative_paths_and_server_credentials(self):
        for change in ({"server_url":"http://name:password@localhost"},
                       {"actions":[dict(self.config["actions"][0],path="../outside.cmd")]}):
            config=dict(self.config,**change)
            self.path.write_text(json.dumps(config),encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(self.path)

    def test_registered_program_uses_argument_array_without_shell(self):
        executable=self.root / "editor.exe"
        executable.touch()
        self.config["actions"][0]["args"]=["one & two"]
        self.path.write_text(json.dumps(self.config),encoding="utf-8")
        agent=Agent(self.path,dry_run=False)
        with patch("client.client.subprocess.Popen") as launch:
            result=agent.execute(["editor"])
            self.assertEqual(result[0]["status"],"succeeded")
            self.assertEqual(launch.call_args.args[0],[str(executable),"one & two"])
            self.assertIs(launch.call_args.kwargs["shell"],False)

    def test_startup_registration_writes_only_mocked_folder_and_does_not_overwrite(self):
        with patch("winreg.OpenKey"), patch("winreg.QueryValueEx",return_value=(str(self.root),1)):
            target=install_startup(self.path)
            content=target.read_text(encoding="utf-8")
            self.assertIn('start "" ',content)
            self.assertIn('--config "'+str(self.path)+'"',content)
            self.assertIn("DisableDelayedExpansion",content)
            with self.assertRaises(FileExistsError):
                install_startup(self.path)


if __name__=="__main__":
    unittest.main()
