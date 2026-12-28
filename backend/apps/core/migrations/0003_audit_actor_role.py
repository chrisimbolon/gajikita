# G45-3a (28 Des 2026): the actor's name and role are stored with every change (core/acting.py).
# Adds three empty columns, then fills in what is known about the past: the name of the login, and its
# role since the last time that was changed in Pengguna. Older changes keep an empty role. Nothing is removed.
from django.conf import settings
from django.db import migrations, models


def fill(apps, schema_editor):
    from apps.core.acting import SYSTEM, WORKER, past_roles
    Entry = apps.get_model("core", "AuditEntry")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    Entry.objects.filter(actor__isnull=True, actor_role="").update(actor_role=SYSTEM)
    for org in list(Entry.objects.order_by().values_list("organization_id", flat=True).distinct()):
        mine = Entry.objects.filter(organization_id=org)
        roles = past_roles(apps, org)
        actors = list(mine.order_by().exclude(actor__isnull=True).values_list("actor_id", flat=True).distinct())
        for user in User.objects.filter(pk__in=actors):
            rows = mine.filter(actor_id=user.pk)
            rows.filter(actor_name="").update(actor_name=(user.full_name or user.email or "")[:200])
            role, since = roles.get(user.pk, (WORKER if user.role == "employee" else "", None))
            if role:
                known = rows.filter(actor_role="")
                (known.filter(created_at__gte=since) if since else known).update(actor_role=role)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_auditentry"),
        ("organizations", "0005_access_role_default"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name="auditentry", name="actor_name",
                            field=models.CharField(blank=True, default="", max_length=200)),
        migrations.AddField(model_name="auditentry", name="actor_role",
                            field=models.CharField(blank=True, default="", max_length=10)),
        migrations.AddField(model_name="auditentry", name="actor_role_name",
                            field=models.CharField(blank=True, default="", max_length=60)),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
