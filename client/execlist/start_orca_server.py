"""Start the installed Orca server without changing existing pairing or profile ownership."""
import json
import os
import subprocess
import time
from pathlib import Path


def runtime_ready(command, timeout=3):
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        status = subprocess.run(
            [str(command), "status", "--json"], capture_output=True, text=True,
            encoding="utf-8-sig", timeout=timeout, creationflags=hidden,
        )
        runtime = json.loads(status.stdout)
        return (status.returncode == 0 and runtime.get("ok") is True
                and runtime.get("result", {}).get("runtime", {}).get("reachable") is True)
    except (ValueError, TypeError, AttributeError, subprocess.TimeoutExpired):
        return False


def start_server(command, log_directory):
    if not command.is_file():
        raise FileNotFoundError("Installed Orca CLI was not found: " + str(command))
    if runtime_ready(command):
        return 0
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    log_directory.mkdir(parents=True, exist_ok=True)
    with (log_directory / "orca-server.log").open("ab") as output:
        process = subprocess.Popen(
            [str(command), "serve", "--no-pairing"], stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, creationflags=hidden,
        )
    deadline = time.monotonic() + 35
    while True:
        code = process.poll()
        if code is not None and code != 0:
            return code
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if runtime_ready(command, timeout=min(3, remaining)):
            return 0
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    with (log_directory / "orca-server.log").open("ab") as output:
        output.write(b"Orca runtime did not become reachable within 35 seconds.\n")
    # Only stop the process this script started; existing Orca runtimes are never stopped.
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    return 1


if __name__ == "__main__":
    executable = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/orca/resources/bin/orca.exe"
    logs = Path(__file__).resolve().parents[2] / ".local"
    raise SystemExit(start_server(executable, logs))
