import uuid
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Device(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    mac_address = models.CharField(max_length=17)
    broadcast_address = models.GenericIPAddressField(protocol="IPv4")
    port = models.PositiveIntegerField(default=9)
    token_hash = models.CharField(max_length=64)
    actions = models.JSONField(default=list)
    last_seen = models.DateTimeField(null=True, blank=True)
    last_startup_id = models.CharField(max_length=32, blank=True, default="")
    default_preset = models.ForeignKey(
        "Preset", null=True, blank=True, on_delete=models.RESTRICT, related_name="default_for"
    )

    def clean(self):
        super().clean()
        if not self._state.adding and self.default_preset_id is None:
            raise ValidationError({"default_preset": "기본 프리셋은 해제할 수 없습니다. 작업을 비워 두려면 빈 조합을 저장해 주세요."})
        if self.default_preset_id and not self.presets.filter(pk=self.default_preset_id).exists():
            raise ValidationError({"default_preset": "이 PC의 프리셋을 선택해 주세요."})

    def __str__(self):
        return self.name


class Preset(models.Model):
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="presets")
    name = models.CharField(max_length=60)
    action_ids = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["device", "name"], name="device_preset_name")]
        ordering = ["id"]


class WakeSchedule(models.Model):
    device = models.OneToOneField(Device, on_delete=models.CASCADE, related_name="wake_schedule")
    weekdays = models.JSONField()
    local_time = models.TimeField()
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class WakeOccurrence(models.Model):
    class Status(models.TextChoices):
        UNCONFIRMED = "unconfirmed", "송신 결과 미확인"
        SENT = "sent", "WOL 패킷 송신"
        FAILED = "failed", "WOL 송신 실패"
        PREVIEW = "preview", "미리보기"
        MISSED = "missed", "예약 시각 경과"

    schedule = models.ForeignKey(WakeSchedule, on_delete=models.CASCADE, related_name="occurrences")
    scheduled_for = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.UNCONFIRMED)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["schedule", "scheduled_for"], name="one_dispatch_per_wake_slot"),
        ]


class Run(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "PC 응답 대기"
        RUNNING = "running", "작업 실행 중"
        SUCCEEDED = "succeeded", "처리 완료"
        FAILED = "failed", "처리 실패"
        EXPIRED = "expired", "요청 만료"
        UNKNOWN = "unknown", "결과 확인 필요"
        CANCELLED = "cancelled", "요청 취소"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="runs")
    source = models.CharField(max_length=10, default="remote")
    agent_session_id = models.CharField(max_length=32, blank=True, default="")
    action_ids = models.JSONField(default=list)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True)
    results = models.JSONField(default=list)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["device"], condition=Q(status="pending"), name="one_pending_run"),
            models.UniqueConstraint(fields=["device"], condition=Q(status="running"), name="one_running_run"),
        ]
