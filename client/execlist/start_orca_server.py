"""Start the installed Orca server without changing existing pairing or profile ownership."""
import json
import os
import subprocess
from pathlib import Path


def start_server(command, log_directory):
    if not command.is_file():
        raise FileNotFoundError("Installed Orca CLI was not found: " + str(command))
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    status = subprocess.run(
        [str(command), "status", "--json"], capture_output=True, text=True,
        encoding="utf-8-sig", timeout=15, creationflags=hidden,
    )
    try:
        runtime = json.loads(status.stdout)
        if runtime.get("ok") is True and runtime.get("result", {}).get("runtime", {}).get("reachable") is True:
            return 0
    except (ValueError, AttributeError):
        pass
    log_directory.mkdir(parents=True, exist_ok=True)
    with (log_directory / "orca-server.log").open("ab") as output:
        process = subprocess.Popen(
            [str(command), "serve", "--no-pairing"], stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, creationflags=hidden,
        )
    try:
        return process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        return 0


if __name__ == "__main__":
    executable = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/orca/resources/bin/orca.exe"
    logs = Path(__file__).resolve().parents[2] / ".local"
    raise SystemExit(start_server(executable, logs))
