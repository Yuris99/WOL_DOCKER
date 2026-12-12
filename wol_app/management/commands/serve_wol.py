from ipaddress import ip_address
from threading import Event, Thread

from django.core.management.base import BaseCommand, CommandError
from waitress import serve

from wol_app.wake_scheduler import run_scheduler
from wol_docker.wsgi import application


class Command(BaseCommand):
    help = "Serve PC 시작 작업 with the wake scheduler running on this server."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        parser.add_argument("--listen", default="127.0.0.1:5050")
        parser.add_argument("--trusted-proxy", type=ip_address)
        parser.add_argument("--trusted-proxy-headers", choices=["x-forwarded-proto"])

    def handle(self, *args, **options):
        proxy, headers = options["trusted_proxy"], options["trusted_proxy_headers"]
        if bool(proxy) != bool(headers):
            raise CommandError("Specify --trusted-proxy and --trusted-proxy-headers together.")
        server = {"listen": options["listen"]}
        if proxy:
            server.update(trusted_proxy=str(proxy), trusted_proxy_headers=headers)
        stop = Event()
        scheduler = Thread(target=run_scheduler, args=(stop,), name="wake-scheduler", daemon=True)
        scheduler.start()
        try:
            serve(application, **server)
        finally:
            stop.set()
            scheduler.join()
