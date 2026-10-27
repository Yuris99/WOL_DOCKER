"""Windows startup agent. Only local, explicitly registered actions can run."""
import argparse
import contextlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import subprocess
import sys
import time
import uuid
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

LOG = logging.getLogger("startup-agent")


def write_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)


def load_config(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    url = urlsplit(config.get("server_url", ""))
    if url.scheme not in ("http", "https") or not url.hostname or url.path not in ("", "/") or url.username or url.password or url.query or url.fragment:
        raise ValueError("서버 주소를 확인해 주세요.")
    if not isinstance(config.get("token"), str) or not config["token"]:
        raise ValueError("PC 연결 키가 필요합니다.")
    uuid.UUID(config["device_id"])
    actions = config.get("actions")
    if not isinstance(actions, list) or len(actions) > 50:
        raise ValueError("작업은 최대 50개까지 등록할 수 있습니다.")
    seen = set()
    for action in actions:
        if not isinstance(action, dict):
            raise ValueError("작업 정보가 올바르지 않습니다.")
        key = action.get("id", "")
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key) or key in seen:
            raise ValueError("작업 ID가 중복됐거나 올바르지 않습니다.")
        seen.add(key)
        if not isinstance(action.get("label"), str) or not 1 <= len(action["label"].strip()) <= 100:
            raise ValueError("작업 이름을 확인해 주세요.")
        if action.get("kind") not in ("program", "folder", "script"):
            raise ValueError("작업 종류를 확인해 주세요.")
        if not isinstance(action.get("path"), str) or not Path(os.path.expandvars(action["path"])).is_absolute():
            raise ValueError("각 작업에는 절대 경로가 필요합니다.")
        arguments = action.get("args", [])
        if not isinstance(arguments, list) or any(not isinstance(arg, str) for arg in arguments):
            raise ValueError("프로그램 인자는 문자열 배열이어야 합니다.")
        if action["kind"] != "program" and arguments:
            raise ValueError("추가 인자는 프로그램 작업에서만 사용할 수 있습니다.")
    return config


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        raise urllib.error.HTTPError(request.full_url, code, "서버 주소가 다른 곳으로 이동했습니다.", headers, fp)


class Agent:
    def __init__(self, config_path, dry_run=False):
        self.config_path = Path(config_path).resolve()
        self.config = load_config(self.config_path)
        self.dry_run = dry_run
        self.startup_id = uuid.uuid4().hex
        self.state_path = self.config_path.with_suffix(".state.json")
        self.state = json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {}
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def save(self):
        write_json(self.state_path, self.state)

    def post(self, endpoint, payload):
        url = self.config["server_url"].rstrip("/") + "/api/agent/" + self.config["device_id"] + "/" + endpoint + "/"
        request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
                                       headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.config["token"]})
        with self.http.open(request, timeout=10) as response:
            return json.load(response)

    def catalog(self):
        return [{key: action[key] for key in ("id", "label", "kind", "icon", "color") if key in action}
                for action in self.config["actions"]]

    def execute(self, ids):
        actions = {action["id"]: action for action in self.config["actions"]}
        results = []
        for key in ids:
            try:
                if key not in actions:
                    raise ValueError("이 PC에 등록되지 않은 작업입니다.")
                action = actions[key]
                path = Path(os.path.expandvars(action["path"]))
                if self.dry_run:
                    message = "모의 실행: " + action["label"]
                elif os.name != "nt":
                    raise ValueError("실제 작업 실행은 Windows에서 지원합니다.")
                elif action["kind"] == "folder":
                    if not path.is_dir():
                        raise ValueError("폴더를 찾을 수 없습니다.")
                    os.startfile(str(path))
                    message = "폴더 열기 요청을 전달했습니다."
                elif action["kind"] == "program":
                    if not path.is_file() or path.suffix.lower() not in (".exe", ".com"):
                        raise ValueError("실행 가능한 프로그램 파일을 선택해 주세요.")
                    subprocess.Popen([str(path), *action.get("args", [])], cwd=str(path.parent), shell=False)
                    message = "프로그램 시작 요청을 전달했습니다."
                else:
                    if not path.is_file():
                        raise ValueError("스크립트 파일을 찾을 수 없습니다.")
                    suffix = path.suffix.lower()
                    if suffix in (".cmd", ".bat"):
                        # The PC owner chooses this local path; the server can only send its ID.
                        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(path)]
                    elif suffix == ".ps1":
                        command = ["powershell.exe", "-NoProfile", "-File", str(path)]
                    elif suffix == ".py":
                        command = [sys.executable, str(path)]
                    else:
                        raise ValueError("지원하는 스크립트는 cmd, bat, ps1, py입니다.")
                    subprocess.run(command, cwd=str(path.parent), check=True, timeout=60,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=False,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    message = "스크립트가 종료 코드 0으로 완료됐습니다."
                results.append({"id": key, "status": "succeeded", "message": message})
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                results.append({"id": key, "status": "failed", "message": str(error)[:500]})
        return results

    def flush_result(self):
        if self.state.get("outbox"):
            self.post("complete", self.state["outbox"])
            self.state.pop("outbox")
            self.save()

    def process(self, response):
        self.state["default_action_ids"] = response["default_action_ids"]
        self.save()
        run = response.get("run")
        if not run:
            return
        if run["id"] == self.state.get("started_run"):
            LOG.warning("이미 시작한 요청을 다시 실행하지 않습니다.")
            return
        self.state["started_run"] = run["id"]
        self.save()
        results = self.execute(run["action_ids"])
        self.state["outbox"] = {"run_id": run["id"], "results": results}
        self.save()
        self.flush_result()

    def poll(self, startup=False):
        self.flush_result()
        response = self.post("claim", {"startup": startup, "startup_id": self.startup_id, "actions": self.catalog()})
        self.process(response)

    def start(self):
        deadline = time.monotonic() + 30
        while True:
            try:
                self.poll(startup=True)
                return
            except (OSError, ValueError) as error:
                if time.monotonic() >= deadline:
                    LOG.warning("서버에 연결하지 못해 마지막으로 저장한 기본 작업을 실행합니다. (%s)", type(error).__name__)
                    ids = self.state.get("default_action_ids", self.config.get("default_action_ids", []))
                    results = self.execute(ids)
                    self.state["offline_results"] = results
                    self.save()
                    return
                time.sleep(3)


@contextlib.contextmanager
def single_instance(config_path):
    path = Path(config_path).with_suffix(".lock")
    with path.open("a+b") as lock:
        try:
            lock.seek(0)
            if not lock.read(1):
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("이 PC의 에이전트가 이미 실행 중입니다.")
        try:
            yield
        finally:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def install_startup(config_path):
    if os.name != "nt":
        raise ValueError("자동 시작 등록은 Windows에서만 지원합니다.")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
        folder = Path(os.path.expandvars(winreg.QueryValueEx(key, "Startup")[0]))
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    executable = pythonw if pythonw.exists() else Path(sys.executable)
    quoted = lambda path: '"' + str(path).replace("%", "%%") + '"'
    command = quoted(executable) + " " + quoted(Path(__file__).resolve()) + " --config " + quoted(config_path)
    target = folder / "PC-startup-agent.cmd"
    with target.open("x", encoding="utf-8") as output:
        output.write('@echo off\nsetlocal DisableDelayedExpansion\nchcp 65001 >nul\nstart "" ' + command + "\n")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--configure", action="store_true", help="Open the local action editor.")
    parser.add_argument("--install-startup", action="store_true", help="Explicitly register Windows login startup.")
    parser.add_argument("--dry-run", action="store_true", help="Report simulated results without starting programs.")
    parser.add_argument("--once", action="store_true", help="Process startup once and exit.")
    args = parser.parse_args()
    logging.basicConfig(handlers=[RotatingFileHandler(args.config.with_suffix(".log"), maxBytes=1_000_000,
                                                    backupCount=2, encoding="utf-8")], level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if args.configure:
        from configure import configure
        configure(args.config)
        return
    load_config(args.config)
    if args.install_startup:
        print(install_startup(args.config.resolve()))
        return
    with single_instance(args.config):
        agent = Agent(args.config, args.dry_run)
        agent.start()
        if not args.once:
            while True:
                time.sleep(5)
                try:
                    agent.poll()
                except (OSError, ValueError) as error:
                    LOG.warning("서버 통신 실패: %s", type(error).__name__)


if __name__ == "__main__":
    main()
