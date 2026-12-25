"""Start an isolated loopback preview. Never sends WOL or accepts real agents."""
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".local" / "preview"
os.environ["WOL_DATA_DIR"] = str(DATA)
os.environ["WOL_PREVIEW"] = "1"
os.environ["WOL_DEBUG"] = "1"
os.environ["WOL_HTTPS"] = "0"
os.environ["WOL_PASSWORD_LOGIN"] = "1"
os.environ["DJANGO_SETTINGS_MODULE"] = "wol_docker.settings"
sys.path.insert(0, str(ROOT))

import django
django.setup()
from django.conf import settings
from django.core.management import call_command
from django.contrib.auth import get_user_model
from wol_app.models import Device, Preset
from wol_app.services import token_digest

call_command("migrate", interactive=False, verbosity=0)
login_file = DATA / "preview-login.json"
if not login_file.exists():
    password = secrets.token_urlsafe(24)
    user, _ = get_user_model().objects.get_or_create(username="preview")
    user.set_password(password)
    user.save()
    login_file.write_text(json.dumps({"username":"preview","password":password}),encoding="utf-8")
    login_file.chmod(0o600)
settings.WOL_OWNER_ID = str(get_user_model().objects.get(username="preview").pk)
if not Device.objects.exists():
    device = Device.objects.create(name="작업용 PC · 예시", mac_address="02:00:00:00:00:01",
        broadcast_address="192.0.2.255", token_hash=token_digest(secrets.token_urlsafe(32)),
        actions=[{"id":"browser","label":"브라우저 열기","kind":"program"},
                 {"id":"remote","label":"원격 접속 프로그램","kind":"program"},
                 {"id":"design","label":"디자인 프로그램","kind":"program"},
                 {"id":"work","label":"작업 폴더 열기","kind":"folder"}])
    default=Preset.objects.create(device=device,name="평소처럼",action_ids=["browser","work"])
    Preset.objects.create(device=device,name="원격 작업",action_ids=["remote","work"])
    Preset.objects.create(device=device,name="디자인 작업",action_ids=["design","work"])
    device.default_preset=default
    device.save()
print("Preview: http://127.0.0.1:5055/ (login is stored only in .local/preview/preview-login.json)",flush=True)
call_command("runserver","127.0.0.1:5055",use_reloader=False)
