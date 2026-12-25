import hmac
import json
import uuid
import re
import secrets
import ipaddress
from datetime import time, timedelta
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .auth import is_owner
from .models import Device, Preset, Run, WakeSchedule
from .services import (claim_run, device_data, run_data, queue_wake, token_digest,
                       ensure_default_preset, expire_runs, validate_catalog, validate_selection,
                       wake_schedule_data)


def json_api(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            if request.method == "POST":
                request.data = json.loads(request.body)
                if not isinstance(request.data, dict):
                    raise ValueError("JSON 객체를 보내 주세요.")
            return view(request, *args, **kwargs)
        except (ValueError, UnicodeDecodeError) as error:
            return JsonResponse({"error": str(error)}, status=400)
        except IntegrityError:
            return JsonResponse({"error": "다른 요청이 먼저 처리됐습니다. 새로고침 후 다시 시도해 주세요."}, status=409)
    return wrapped


def operator(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "로그인이 필요합니다."}, status=401)
        if not is_owner(request.user):
            return JsonResponse({"error": "사용할 수 없는 계정입니다."}, status=403)
        return view(request, *args, **kwargs)
    return wrapped


def agent(view):
    @csrf_exempt
    @wraps(view)
    def wrapped(request, device_id):
        device = get_object_or_404(Device, pk=device_id)
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not token or not hmac.compare_digest(device.token_hash, token_digest(token)):
            return JsonResponse({"error": "PC 연결 키가 올바르지 않습니다."}, status=401)
        if settings.WOL_PREVIEW:
            return JsonResponse({"error": "미리보기에서는 PC 에이전트를 연결할 수 없습니다."}, status=403)
        return view(request, device)
    return wrapped


@login_required
def home(request):
    return render(request, "my_app/wake_on_lan.html", {"preview": settings.WOL_PREVIEW})


@require_GET
@operator
def state(request):
    devices = Device.objects.select_related("wake_schedule")
    return JsonResponse({"devices": [device_data(d) for d in devices], "preview": settings.WOL_PREVIEW})


@require_POST
@operator
@json_api
def register_device(request):
    from .services import normalize_mac
    name = request.data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise ValueError("PC 이름은 1~80자로 입력해 주세요.")
    if Device.objects.filter(name=name.strip()).exists():
        raise ValueError("같은 이름의 PC가 있습니다. 다른 이름을 입력해 주세요.")
    mac = normalize_mac(request.data.get("mac_address"))
    try:
        address = str(ipaddress.IPv4Address(request.data.get("broadcast_address")))
    except (ValueError, TypeError):
        raise ValueError("LAN 브로드캐스트 IPv4 주소를 확인해 주세요.")
    port = request.data.get("port", 9)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("포트는 1~65535 사이의 정수여야 합니다.")
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        device = Device.objects.create(name=name.strip(), mac_address=mac, broadcast_address=address,
                                       port=port, token_hash=token_digest(token))
        ensure_default_preset(device)
    response = JsonResponse({"config": {"device_id": str(device.pk), "token": token,
                                      "actions": [], "default_action_ids": []}}, status=201)
    response["Cache-Control"] = "no-store"
    return response


@require_POST
@operator
@json_api
def wake(request, device_id):
    device = get_object_or_404(Device, pk=device_id)
    task_only = request.data.get("task_only", False)
    if type(task_only) is not bool:
        raise ValueError("실행 요청 형식을 확인해 주세요.")
    try:
        run, sent = queue_wake(device, request.data.get("action_ids"), task_only=task_only)
    except OSError:
        return JsonResponse({"error": "WOL 전송에 실패했습니다. 서버의 LAN 연결과 대상 주소를 확인해 주세요."}, status=502)
    return JsonResponse({"run": run_data(run), "packet_sent": sent, "preview": settings.WOL_PREVIEW}, status=201)


@require_POST
@operator
@json_api
def save_wake_schedule(request, device_id):
    device = get_object_or_404(Device, pk=device_id)
    weekdays = request.data.get("weekdays")
    local_time = request.data.get("local_time")
    enabled = request.data.get("enabled")
    if (not isinstance(weekdays, list) or not 1 <= len(weekdays) <= 7
            or any(type(day) is not int or not 0 <= day <= 6 for day in weekdays)
            or len(weekdays) != len(set(weekdays))):
        raise ValueError("반복 요일을 한 개 이상 선택해 주세요.")
    if not isinstance(local_time, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", local_time):
        raise ValueError("예약 시각을 입력해 주세요.")
    if type(enabled) is not bool:
        raise ValueError("예약 사용 여부를 확인해 주세요.")
    schedule, _ = WakeSchedule.objects.update_or_create(
        device=device, defaults={"weekdays": sorted(weekdays), "local_time": time.fromisoformat(local_time),
                                 "enabled": enabled},
    )
    return JsonResponse(wake_schedule_data(schedule))


@require_POST
@operator
@json_api
def save_preset(request, device_id):
    device = get_object_or_404(Device, pk=device_id)
    name = request.data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
        raise ValueError("프리셋 이름은 1~60자로 입력해 주세요.")
    ids = validate_selection(device, request.data.get("action_ids"))
    preset, _ = Preset.objects.update_or_create(device=device, name=name.strip(), defaults={"action_ids": ids})
    return JsonResponse({"id": preset.pk, "name": preset.name, "action_ids": preset.action_ids})


@require_POST
@operator
@json_api
def set_default(request, device_id):
    device = get_object_or_404(Device, pk=device_id)
    preset_id = request.data.get("preset_id")
    if preset_id is None:
        raise ValueError("기본 프리셋은 해제할 수 없습니다. 작업을 비워 두려면 빈 조합을 저장해 주세요.")
    if type(preset_id) is not int:
        raise ValueError("프리셋을 선택해 주세요.")
    preset = get_object_or_404(Preset, pk=preset_id, device=device)
    validate_selection(device, preset.action_ids)
    device.default_preset = preset
    device.save(update_fields=["default_preset"])
    return JsonResponse({"default_preset_id": device.default_preset_id})


@require_POST
@operator
def cancel_run(request, device_id, run_id):
    run = get_object_or_404(Run, pk=run_id, device_id=device_id)
    changed = Run.objects.filter(pk=run.pk, status=Run.Status.PENDING).update(status=Run.Status.CANCELLED)
    if not changed:
        return JsonResponse({"error": "이미 실행됐거나 종료된 요청은 취소할 수 없습니다."}, status=409)
    return JsonResponse({"cancelled": True})


@require_POST
@agent
@json_api
def agent_claim(request, device):
    startup = request.data.get("startup", False)
    if type(startup) is not bool:
        raise ValueError("시작 상태가 올바르지 않습니다.")
    session_id = request.data.get("startup_id")
    if not isinstance(session_id, str) or not re.fullmatch(r"[a-f0-9]{32}", session_id):
        raise ValueError("PC 시작 ID가 올바르지 않습니다.")
    startup_id = session_id if startup else None
    actions = validate_catalog(request.data.get("actions"))
    device.actions, device.last_seen = actions, timezone.now()
    device.save(update_fields=["actions", "last_seen"])
    run = claim_run(device, startup_id, session_id)
    default_ids = device.default_preset.action_ids if device.default_preset else []
    return JsonResponse({"run": run_data(run) if run else None, "default_action_ids": default_ids})


@require_POST
@agent
@json_api
def agent_heartbeat(request, device):
    try:
        run_id = uuid.UUID(request.data.get("run_id", ""))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("실행 ID가 올바르지 않습니다.")
    session_id = request.data.get("startup_id")
    if not isinstance(session_id, str) or not re.fullmatch(r"[a-f0-9]{32}", session_id):
        raise ValueError("PC 시작 ID가 올바르지 않습니다.")
    with transaction.atomic():
        expire_runs(device)
        now = timezone.now()
        changed = device.runs.filter(pk=run_id, status=Run.Status.RUNNING,
                                     agent_session_id=session_id, expires_at__gt=now).update(
            expires_at=now + timedelta(minutes=10)
        )
        if not changed:
            return JsonResponse({"error": "현재 에이전트에서 실행 중인 요청이 아닙니다."}, status=409)
        Device.objects.filter(pk=device.pk).update(last_seen=now)
    return JsonResponse({"renewed": True})


@require_POST
@agent
@json_api
def agent_complete(request, device):
    run_id = request.data.get("run_id")
    if not isinstance(run_id, str):
        raise ValueError("실행 ID가 필요합니다.")
    try:
        run_id = uuid.UUID(run_id)
    except ValueError:
        raise ValueError("실행 ID가 올바르지 않습니다.")
    run = get_object_or_404(Run, pk=run_id, device=device)
    results = request.data.get("results")
    if not isinstance(results, list) or len(results) != len(run.action_ids):
        raise ValueError("각 작업의 결과를 보내 주세요.")
    seen = set()
    for result in results:
        if not isinstance(result, dict) or not isinstance(result.get("id"), str):
            raise ValueError("작업 결과가 올바르지 않습니다.")
        if result["id"] not in run.action_ids or result["id"] in seen:
            raise ValueError("작업 결과가 올바르지 않습니다.")
        if result.get("status") not in ("succeeded", "failed") or not isinstance(result.get("message"), str):
            raise ValueError("작업 결과가 올바르지 않습니다.")
        if len(result["message"]) > 500:
            raise ValueError("작업 결과 설명이 너무 깁니다.")
        seen.add(result["id"])
    with transaction.atomic():
        if run.status in (Run.Status.SUCCEEDED, Run.Status.FAILED):
            if run.results != results:
                return JsonResponse({"error": "이미 다른 결과가 기록됐습니다."}, status=409)
        elif run.status in (Run.Status.RUNNING, Run.Status.UNKNOWN):
            status = Run.Status.SUCCEEDED if all(r["status"] == "succeeded" for r in results) else Run.Status.FAILED
            Run.objects.filter(pk=run.pk, status__in=[Run.Status.RUNNING, Run.Status.UNKNOWN]).update(
                status=status, results=results, finished_at=timezone.now()
            )
        else:
            return JsonResponse({"error": "실행 중인 요청이 아닙니다."}, status=409)
    return JsonResponse({"recorded": True})
