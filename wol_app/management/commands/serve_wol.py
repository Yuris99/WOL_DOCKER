from threading import Event, Thread

from django.core.management.base import BaseCommand
from waitress import serve

from wol_app.wake_scheduler import run_scheduler
from wol_docker.wsgi import application


class Command(BaseCommand):
    help = "Serve PC 시작 작업 with the wake scheduler running on this server."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        parser.add_argument("--listen", default="127.0.0.1:5050")

    def handle(self, *args, **options):
        stop = Event()
        scheduler = Thread(target=run_scheduler, args=(stop,), name="wake-scheduler", daemon=True)
        scheduler.start()
        try:
            serve(application, listen=options["listen"])
        finally:
            stop.set()
            scheduler.join()
