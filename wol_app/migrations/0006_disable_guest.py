from django.db import migrations


def disable_guest(apps, schema_editor):
    users = apps.get_model("auth", "User").objects.using(schema_editor.connection.alias)
    users.filter(username__iexact="guest", is_active=True).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0001_initial"),
        ("wol_app", "0005_scheduled_wake"),
    ]
    operations = [migrations.RunPython(disable_guest, migrations.RunPython.noop)]
