"""Prepare a reviewed web switch or verify it on the NAS. Never apply or auto-revert."""
import argparse
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess

from .verify_public import COOKIES, DOMAIN, check_http


ROOT = PurePosixPath("/volume1/docker/pc-startup")
HERE = Path(__file__).resolve().parent
HOST = "192.168.219.122"
ROLLBACK = "4dae536"
TAG = "pc-startup-web:weekday-4dae536-f6ac6e01"
IMAGE_ID = "sha256:64d16d0b1553b3c7a4b6786e4081492bb4b7f693076d6f8568fb4dc1e2be014e"
COMMAND = ["sh", "-c", "python manage.py migrate --noinput && exec python manage.py serve_wol "
           "--listen=192.168.219.122:5050 --trusted-proxy=192.168.219.122 "
           "--trusted-proxy-headers=x-forwarded-proto"]
KST = timezone(timedelta(hours=9))


def compose(target):
    args = ["docker", "compose", "--project-name", "pc-startup", "-f", str(ROOT / "compose.nas.yml"),
            "-f", str(HERE / "compose.wake.4dae536.yml")]
    if target == "google":
        args += ["-f", str(HERE / "compose.google.yml")]
    elif target != ROLLBACK:
        raise ValueError("Only google and 4dae536 are supported")
    return args


def read(args):
    # Both config and inspect may include private values. Never echo their output.
    result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError("NAS preflight command failed")
    return result.stdout.decode().strip()


def image_id(tag):
    return read(["docker", "image", "inspect", "--format", "{{.Id}}", tag])


def validate(config, target):
    web = config["services"]["web"]
    env = web["environment"]
    if (web["command"] != COMMAND or web["network_mode"] != "host"
            or env.get("WOL_HTTPS") != "1" or env.get("WOL_DATA_DIR") != "/data"
            or DOMAIN not in env.get("WOL_ALLOWED_HOSTS", "").split(",")
            or "https://" + DOMAIN not in env.get("WOL_TRUSTED_ORIGINS", "").split(",")
            or [(v["source"], v["type"], v.get("read_only", False)) for v in web["volumes"]
                if v["target"] == "/data"] != [(str(ROOT / "data"), "bind", False)]):
        raise RuntimeError("Check scheduler command, proxy, HTTPS and live data mount")
    if target == ROLLBACK:
        if web["image"] != TAG or any(key.startswith("WOL_GOOGLE_") for key in env):
            raise RuntimeError("The rollback must use the pinned 4dae536 configuration")
        return IMAGE_ID
    approved = os.environ.get("WOL_GOOGLE_IMAGE_ID", "")
    if (not re.fullmatch(r"sha256:[0-9a-f]{64}", approved) or approved == IMAGE_ID
            or image_id(web["image"]) != approved or env.get("WOL_PASSWORD_LOGIN") not in ("0", "1")):
        raise RuntimeError("Check the approved Google image ID and password transition mode")
    return approved


def plan(target, verify, now):
    if image_id(TAG) != IMAGE_ID:
        raise RuntimeError("Missing or changed 4dae536 image. Do not use the November image.")
    rollback = json.loads(read(compose(ROLLBACK) + ["config", "--format", "json"]))
    expected = validate(rollback, ROLLBACK)
    if target == "google":
        expected = validate(json.loads(read(compose(target) + ["config", "--format", "json"])), target)
    if verify or target == "google":
        live = json.loads(read(["docker", "inspect", "pc-startup-web-1"]))[0]
        allowed = {expected} if verify else {IMAGE_ID, expected}
        mounts = [v for v in live["Mounts"] if v["Destination"] == "/data"]
        if (not live["State"]["Running"] or live["Image"] not in allowed
                or live["Config"]["Cmd"] != COMMAND or len(mounts) != 1
                or mounts[0]["Source"] != str(ROOT / "data") or not mounts[0]["RW"]):
            raise RuntimeError("Unexpected live web image, data mount or scheduler command")
    if verify:
        check_http(target, HTTPConnection(HOST, 5050, timeout=5),
                   {"Host": DOMAIN, "X-Forwarded-Proto": "https"})
        return "Verified live image, scheduler command, login cookie and anonymous API"
    if now.weekday() < 5 and 415 <= now.hour * 60 + now.minute <= 425:
        raise RuntimeError("Avoid weekday 06:55 through 07:05 KST")
    args = compose(target) + ["up", "-d", "--no-deps", "--no-build", "--pull", "never", "web"]
    return " ".join(shlex.quote(arg) for arg in args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=COOKIES)
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    print(plan(options.target, options.verify, datetime.now(KST)))
