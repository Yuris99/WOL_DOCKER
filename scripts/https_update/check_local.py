"""Offline 4dae536 -> Google -> 4dae536 rehearsal. Only a new, temporary SQLite DB."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch
from zoneinfo import ZoneInfo


CURRENT = Path(__file__).resolve().parents[2]
WEEKDAYS = [0, 1, 2, 3, 4]
SCHEDULE = {"weekdays": WEEKDAYS, "local_time": "07:00", "enabled": True}


def offline(event, args):
    if event in {"socket.connect", "socket.sendto", "socket.bind", "subprocess.Popen", "os.system", "os.startfile"}:
        raise RuntimeError("Blocked in offline rehearsal: " + event)


def phase(source, stage, data, password, signing_secret):
    sys.addaudithook(offline)
    sys.path[:0] = [str(source), str(CURRENT)]
    os.environ.update(DJANGO_SETTINGS_MODULE="wol_docker.settings", DJANGO_SECRET_KEY=signing_secret,
                      WOL_DATA_DIR=str(data), WOL_DEBUG="0", WOL_PREVIEW="1", WOL_HTTPS="1",
                      WOL_ALLOWED_HOSTS="wol.yuris.io", WOL_TRUSTED_ORIGINS="https://wol.yuris.io",
                      WOL_OWNER_ID="1", WOL_PASSWORD_LOGIN="1", WOL_GOOGLE_CLIENT_ID="local-check",
                      WOL_GOOGLE_CLIENT_SECRET=secrets.token_urlsafe(),
                      WOL_GOOGLE_ALLOWED_ACCOUNTS='{"owner@example.invalid":"test-only"}')
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.db import connections
    from django.test import Client
    from wol_app.models import Device, WakeSchedule, WakeOccurrence
    from wol_app.wake_scheduler import dispatch_due
    from scripts.https_update.verify_public import COOKIES, check_login

    assert settings.BASE_DIR == source and settings.DATA_DIR == data and settings.WOL_PREVIEW
    call_command("migrate", interactive=False, verbosity=0)
    if stage == "before":
        get_user_model().objects.create_user(pk=1, username="operator", password=password)
        Device.objects.create(name="Offline only", mac_address="02:00:00:00:00:01",
                              broadcast_address="192.0.2.255")
    pc = Device.objects.get()
    browser = Client(enforce_csrf_checks=True, HTTP_HOST="wol.yuris.io", HTTP_ORIGIN="https://wol.yuris.io")
    page = browser.get("/login/", secure=True)
    target = "google" if stage == "patched" else "4dae536"
    csrf, session = COOKIES[target]
    check_login(target, page.status_code, [c.OutputString() for c in page.cookies.values()], page.content)
    login = browser.post("/login/", {"username": "operator", "password": password},
                         HTTP_X_CSRFTOKEN=browser.cookies[csrf].value, secure=True)
    assert login.status_code == 302 and login.cookies[session]["secure"] and login.cookies[session]["httponly"]
    if stage == "before":
        saved = browser.post(f"/api/devices/{pc.pk}/wake-schedule/", SCHEDULE, secure=True,
                             HTTP_X_CSRFTOKEN=browser.cookies[csrf].value, content_type="application/json")
        assert saved.status_code == 200
    device, = browser.get("/api/state/", secure=True).json()["devices"]
    assert device["wake_schedule"] == {**SCHEDULE, "last_occurrence": None}
    row = json.dumps(WakeSchedule.objects.values().get(), sort_keys=True, default=str)
    record = data / "before.json"
    if stage == "before":
        record.write_text(row, encoding="utf8")
    assert row == record.read_text(encoding="utf8")
    print(stage, target, "same device and unchanged schedule Mon-Fri 07:00 enabled, secure cookies OK")
    if stage == "restored":
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        monday = (now + timedelta(days=7 - now.weekday())).replace(hour=7, minute=0, second=0, microsecond=0)
        with patch("wol_app.wake_scheduler.timezone.now") as clock, \
                patch("wol_app.services.send_magic_packet", return_value=True) as packet:
            for day in range(7):
                for seconds in (-1, 0, 5, 60):
                    clock.return_value = monday + timedelta(days=day, seconds=seconds)
                    dispatch_due()
            assert packet.call_count == 5
            assert list(WakeOccurrence.objects.order_by("scheduled_for").values_list("scheduled_for", flat=True)) == [
                monday + timedelta(days=day) for day in WEEKDAYS]
            print("restored scheduler: 5 mocked sends, no duplicate, weekend or real packet")
    connections.close_all()


def main():
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("Use python -B scripts/https_update/check_local.py PATH_TO_4dae536")
    baseline = Path(sys.argv[1]).resolve()
    for name, digest in {
        "auth.py": "702768d62c37d54694b6175eb4eada40627a206c8b4bb7c9eb33b8e353928816",
        "wake_scheduler.py": "42366bc0ee1b2e6e5d07ddbc44c97161b40c1bee7c4ce2b78fbe8ce44c9fd373",
        "management/commands/serve_wol.py": "19fbfdaaca5db3d32dbb6b52d7303542456ef6c675f789792c4e362b0b84d7aa",
    }.items():
        content = (baseline / "wol_app" / name).read_bytes().replace(b"\r\n", b"\n")
        if sha256(content).hexdigest() != digest:
            raise SystemExit("Unexpected 4dae536 source: " + name)
    password, signing_secret = secrets.token_urlsafe(), secrets.token_urlsafe(64)
    with tempfile.TemporaryDirectory() as directory:
        for stage, source in [("before", baseline), ("patched", CURRENT), ("restored", baseline)]:
            process = multiprocessing.get_context("spawn").Process(
                target=phase, args=(source, stage, Path(directory), password, signing_secret))
            process.start()
            process.join()
            if process.exitcode != 0:
                raise SystemExit("Rehearsal failed: " + stage)


if __name__ == "__main__":
    main()
