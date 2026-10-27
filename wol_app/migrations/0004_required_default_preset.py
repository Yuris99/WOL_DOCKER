import django.db.models.deletion
from django.db import migrations, models


def fill_default_presets(apps, schema_editor):
    Device = apps.get_model("wol_app", "Device")
    Preset = apps.get_model("wol_app", "Preset")
    database = schema_editor.connection.alias
    for device in Device.objects.using(database).all().iterator():
        if device.default_preset_id and Preset.objects.using(database).filter(
            pk=device.default_preset_id, device_id=device.pk
        ).exists():
            continue
        preset, _ = Preset.objects.using(database).get_or_create(
            device_id=device.pk, name="기본", defaults={"action_ids": []}
        )
        Device.objects.using(database).filter(pk=device.pk).update(default_preset_id=preset.pk)


class Migration(migrations.Migration):
    dependencies = [("wol_app", "0003_run_agent_session_id")]

    operations = [
        migrations.RunPython(fill_default_presets, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="device",
            name="default_preset",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT,
                related_name="default_for", to="wol_app.preset",
            ),
        ),
    ]
