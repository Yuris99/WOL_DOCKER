import ipaddress
import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wol_app.models import Device
from wol_app.services import ensure_default_preset, normalize_mac, token_digest


class Command(BaseCommand):
    help = "Register one PC and write its private agent configuration (never prints the key)."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True)
        parser.add_argument("--mac", required=True)
        parser.add_argument("--broadcast", required=True)
        parser.add_argument("--server", default="http://127.0.0.1:5050")
        parser.add_argument("--port", type=int, default=9)
        parser.add_argument("--config", required=True)

    def handle(self, *args, **options):
        target = Path(options["config"]).resolve()
        try:
            mac = normalize_mac(options["mac"])
            address = str(ipaddress.IPv4Address(options["broadcast"]))
            url = urlsplit(options["server"])
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
                raise ValueError("Use an http(s) server URL without credentials, query or fragment.")
            if url.path not in ("", "/") or not 1 <= options["port"] <= 65535:
                raise ValueError("Use a root server URL and a port between 1 and 65535.")
            name = options["name"].strip()
            if not name or len(name) > 80:
                raise ValueError("PC name must be between 1 and 80 characters.")
            if Device.objects.filter(name=name).exists():
                raise ValueError("A PC with this name already exists. Choose a different name.")
            target.parent.mkdir(parents=True, exist_ok=True)
            token = secrets.token_urlsafe(32)
            with target.open("x", encoding="utf-8") as output, transaction.atomic():
                device = Device.objects.create(name=name, mac_address=mac, broadcast_address=address,
                                               port=options["port"], token_hash=token_digest(token))
                ensure_default_preset(device)
                json.dump({"server_url": options["server"].rstrip("/"), "device_id": str(device.pk),
                           "token": token, "actions": [], "default_action_ids": []},
                          output, ensure_ascii=False, indent=2)
                output.write("\n")
            target.chmod(0o600)
        except (ValueError, OSError) as error:
            raise CommandError(str(error))
        self.stdout.write(self.style.SUCCESS(f"PC registered. Private config: {target}"))
        self.stdout.write("Move this config to the target PC. Do not share it or commit it.")
