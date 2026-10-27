from django.contrib import admin
from .models import Device, Preset, Run
from .services import ensure_default_preset

@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ["name", "mac_address", "last_seen"]
    exclude = ["token_hash"]
    readonly_fields = ["actions", "last_seen"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            ensure_default_preset(obj)

admin.site.register(Preset)
admin.site.register(Run)
