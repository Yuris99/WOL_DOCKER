import logging
from datetime import timedelta

from django.db import DatabaseError, close_old_connections, transaction
from django.utils import timezone

from . import services
from .models import WakeOccurrence, WakeSchedule


logger = logging.getLogger(__name__)
SLOT_DURATION = timedelta(minutes=1)


def due_schedules(slot):
    return WakeSchedule.objects.filter(enabled=True, local_time=slot.time(), updated_at__lte=slot)


def dispatch_due():
    local_now = timezone.localtime(timezone.now(), timezone.get_default_timezone())
    slot = local_now.replace(second=0, microsecond=0)
    for schedule_id in list(due_schedules(slot).values_list("pk", flat=True)):
        with transaction.atomic(durable=True):
            if not slot <= timezone.now() < slot + SLOT_DURATION:
                break
            schedule = due_schedules(slot).select_related("device").filter(pk=schedule_id).first()
            if schedule is None or slot.weekday() not in schedule.weekdays:
                continue
            occurrence, claimed = WakeOccurrence.objects.get_or_create(schedule=schedule, scheduled_for=slot)
        if not claimed:
            continue

        # Persist the claim before UDP. A crash cannot safely be retried because there is no ACK.
        status = WakeOccurrence.Status
        if not slot <= timezone.now() < slot + SLOT_DURATION:
            outcome = status.MISSED
        else:
            device = schedule.device
            try:
                sent = services.send_magic_packet(device.mac_address, device.broadcast_address, device.port)
                outcome = status.SENT if sent else status.PREVIEW
            except (OSError, ValueError):
                logger.exception("Scheduled WOL failed for device %s at %s", device.pk, slot.isoformat())
                outcome = status.FAILED
        WakeOccurrence.objects.filter(pk=occurrence.pk).update(status=outcome)


def run_scheduler(stop):
    try:
        while not stop.is_set():
            try:
                close_old_connections()
                dispatch_due()
            except DatabaseError:
                logger.exception("Could not evaluate wake schedules")
            stop.wait(5)
    finally:
        close_old_connections()
