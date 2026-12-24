"""Run only inside a separate NAS management process, never via the public WSGI app."""
import os
import secrets
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.core.wsgi import get_wsgi_application
from django.test.utils import override_settings
from waitress import serve

from wol_app.auth import is_owner, owner_id


class Command(BaseCommand):
    help = "Serve the owner password form on a private NAS Unix socket for up to 15 minutes."

    def handle(self, *args, **options):
        # Waitress can otherwise fall back to TCP on platforms without AF_UNIX.
        if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
            raise CommandError("A NAS with Unix domain sockets is required.")
        owner = get_user_model().objects.filter(pk=owner_id()).first()
        if owner is None or not is_owner(owner) or not owner.has_usable_password():
            raise CommandError("An active owner with a local password is required.")

        with TemporaryDirectory(prefix="recovery-", dir=settings.DATA_DIR) as directory, override_settings(
            SECRET_KEY=secrets.token_urlsafe(64), SECRET_KEY_FALLBACKS=[],
            ALLOWED_HOSTS=["localhost"], CSRF_TRUSTED_ORIGINS=[], DEBUG=False,
            WOL_PASSWORD_LOGIN=True, WOL_GOOGLE_CLIENT_ID="",
            SESSION_COOKIE_NAME="wol_recovery", SESSION_COOKIE_SECURE=False,
            SESSION_COOKIE_SAMESITE="Strict", CSRF_COOKIE_NAME="wol_recovery_csrf",
            CSRF_COOKIE_SECURE=False,
        ):
            endpoint = str(Path(directory) / "web.sock")
            app = get_wsgi_application()
            deadline = monotonic() + 900

            def local_only(environ, start_response):
                if monotonic() >= deadline or environ.get("PATH_INFO", "").startswith("/api/agent/"):
                    start_response("403 Forbidden", [("Content-Length", "0")])
                    return [b""]
                return app(environ, start_response)

            self.stdout.write(f"NAS only: {endpoint} (Host localhost). Stop with Ctrl+C.")
            serve(local_only, unix_socket=endpoint, unix_socket_perms="600", threads=1)
