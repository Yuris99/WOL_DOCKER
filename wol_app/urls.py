from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("api/state/", views.state, name="state"),
    path("api/devices/", views.register_device, name="register_device"),
    path("api/devices/<uuid:device_id>/wake/", views.wake, name="wake"),
    path("api/devices/<uuid:device_id>/wake-schedule/", views.save_wake_schedule, name="save_wake_schedule"),
    path("api/devices/<uuid:device_id>/presets/", views.save_preset, name="save_preset"),
    path("api/devices/<uuid:device_id>/default/", views.set_default, name="set_default"),
    path("api/devices/<uuid:device_id>/runs/<uuid:run_id>/cancel/", views.cancel_run, name="cancel_run"),
    path("api/agent/<uuid:device_id>/claim/", views.agent_claim, name="agent_claim"),
    path("api/agent/<uuid:device_id>/heartbeat/", views.agent_heartbeat, name="agent_heartbeat"),
    path("api/agent/<uuid:device_id>/complete/", views.agent_complete, name="agent_complete"),
]
