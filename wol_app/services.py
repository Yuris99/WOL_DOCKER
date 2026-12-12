import hashlib
import ipaddress
import re
import socket
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from .models import Run


TASK_ICONS = frozenset("window folder terminal server browser code remote chat mail music video game download cloud backup database document note image calendar chart lock settings bolt".split())
TASK_COLORS = frozenset(("slate", "blue", "teal", "green", "amber", "rose"))


@transaction.atomic
def ensure_default_preset(device):
    if device.default_preset_id is None:
        device.default_preset, _ = device.presets.get_or_create(name="기본", defaults={"action_ids": []})
        device.save(update_fields=["default_preset"])
    return device.default_preset


def normalize_mac(value):
    if not isinstance(value, str):
        raise ValueError("MAC 주소를 입력해 주세요.")
    compact = value.replace(":", "").replace("-", "")
    if not re.fullmatch(r"[0-9a-fA-F]{12}", compact):
        raise ValueError("MAC 주소는 12자리 16진수여야 합니다.")
    return ":".join(compact[i:i + 2].upper() for i in range(0, 12, 2))


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def send_magic_packet(mac_address, ip_address, port):
    mac = bytes.fromhex(normalize_mac(mac_address).replace(":", ""))
    address = str(ipaddress.IPv4Address(ip_address))
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("포트는 1~65535 사이의 정수여야 합니다.")
    if settings.WOL_PREVIEW:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(3)
        sock.sendto(b"\xff" * 6 + mac * 16, (address, port))
    return True


def validate_catalog(actions):
    if not isinstance(actions, list) or len(actions) > 50:
        raise ValueError("등록할 작업은 최대 50개입니다.")
    result, seen = [], set()
    for action in actions:
        if not isinstance(action, dict):
            raise ValueError("작업 정보가 올바르지 않습니다.")
        key, label, kind = action.get("id"), action.get("label"), action.get("kind")
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key) or key in seen:
            raise ValueError("작업 ID는 중복 없는 영문·숫자·밑줄·하이픈이어야 합니다.")
        if not isinstance(label, str) or not label.strip() or len(label) > 100:
            raise ValueError("작업 이름은 1~100자여야 합니다.")
        if kind not in ("program", "folder", "script"):
            raise ValueError("지원하지 않는 작업 종류입니다.")
        seen.add(key)
        item = {"id": key, "label": label.strip(), "kind": kind}
        for field, allowed in (("icon", TASK_ICONS), ("color", TASK_COLORS)):
            value = action.get(field)
            if isinstance(value, str) and value in allowed:
                item[field] = value
        result.append(item)
    return result


def validate_selection(device, ids):
    available = {action["id"] for action in device.actions}
    if not isinstance(ids, list) or len(ids) > 50 or any(not isinstance(i, str) for i in ids):
        raise ValueError("작업 목록이 올바르지 않습니다.")
    if len(ids) != len(set(ids)) or any(i not in available for i in ids):
        raise ValueError("PC에 등록되지 않은 작업이 포함돼 있습니다. 목록을 새로고침해 주세요.")
    return ids


def expire_runs(device):
    now = timezone.now()
    device.runs.filter(status=Run.Status.PENDING, expires_at__lte=now).update(status=Run.Status.EXPIRED)
    device.runs.filter(status=Run.Status.RUNNING, expires_at__lte=now).update(status=Run.Status.UNKNOWN)


def run_data(run):
    return {
        "id": str(run.pk), "source": run.source, "status": run.status,
        "status_label": run.get_status_display(), "action_ids": run.action_ids,
        "created_at": run.created_at.isoformat(), "expires_at": run.expires_at.isoformat(),
        "results": run.results,
    }


def agent_online(device):
    return device.last_seen is not None and timezone.now() - device.last_seen < timedelta(seconds=45)


@transaction.atomic
def queue_wake(device, ids, *, task_only=False):
    device.refresh_from_db(fields=["last_seen", "actions"])
    online = agent_online(device)
    if task_only and not online:
        raise ValueError("PC 에이전트 응답이 끊겼습니다. 새로고침 후 다시 선택해 주세요.")
    ids = validate_selection(device, ids)
    if online and not ids:
        raise ValueError("실행할 작업을 선택해 주세요.")
    expire_runs(device)
    if device.runs.filter(status=Run.Status.RUNNING).exists():
        raise ValueError("PC에서 작업을 실행 중입니다. 결과를 확인한 뒤 다시 요청해 주세요.")
    device.runs.filter(status=Run.Status.PENDING).update(status=Run.Status.CANCELLED)
    run = device.runs.create(action_ids=ids, expires_at=timezone.now() + timedelta(minutes=5))
    sent = not online and send_magic_packet(device.mac_address, device.broadcast_address, device.port)
    return run, sent


@transaction.atomic
def claim_run(device, startup_id, session_id):
    expire_runs(device)
    running = device.runs.filter(status=Run.Status.RUNNING).first()
    if running:
        return running if running.agent_session_id == session_id else None
    if startup_id:
        if device.last_startup_id == startup_id:
            return None
        device.last_startup_id = startup_id
        device.save(update_fields=["last_startup_id"])
    pending = device.runs.filter(status=Run.Status.PENDING).first()
    now = timezone.now()
    if pending:
        claimed = device.runs.filter(pk=pending.pk, status=Run.Status.PENDING, expires_at__gt=now).update(
            status=Run.Status.RUNNING, agent_session_id=session_id, expires_at=now + timedelta(minutes=10)
        )
        if not claimed:
            return None
        pending.refresh_from_db()
        return pending
    if startup_id:
        preset = device.default_preset
        ids = preset.action_ids if preset else []
        return device.runs.create(source="default", action_ids=ids, status=Run.Status.RUNNING, agent_session_id=session_id,
                                  expires_at=now + timedelta(minutes=10))
    return None


def device_data(device):
    expire_runs(device)
    recent = agent_online(device)
    return {
        "id": str(device.pk), "name": device.name,
        "agent_online": recent, "last_seen": device.last_seen.isoformat() if device.last_seen else None,
        "mac_address": device.mac_address, "broadcast_address": device.broadcast_address,
        "port": device.port, "actions": device.actions, "default_preset_id": device.default_preset_id,
        "presets": list(device.presets.values("id", "name", "action_ids")),
        "runs": [run_data(run) for run in device.runs.all()[:8]],
        "wake_schedule": wake_schedule_data(getattr(device, "wake_schedule", None)),
    }


def wake_schedule_data(schedule):
    if schedule is None:
        return None
    recent = schedule.occurrences.order_by("-scheduled_for").first()
    return {
        "weekdays": schedule.weekdays,
        "local_time": schedule.local_time.isoformat(timespec="minutes"),
        "enabled": schedule.enabled,
        "last_occurrence": {
            "scheduled_for": timezone.localtime(recent.scheduled_for, timezone.get_default_timezone()).isoformat(),
            "status_label": recent.get_status_display(),
        } if recent else None,
    }
