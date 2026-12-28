# G45-3a (28 Des 2026): the role of who decided a day ("Jam dikoreksi Staf HR"). One empty column, then what is known
# about the past (core/acting.py past_roles); older decisions stay empty and read "HR", as before.
from django.conf import settings
from django.db import migrations, models


def fill(apps, schema_editor):
    from apps.core.acting import WORKER, past_roles
    Day = apps.get_model("attendance", "AttendanceDay")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    decided = Day.objects.filter(decided_by__isnull=False, decided_role="")
    for org in list(decided.order_by().values_list("organization_id", flat=True).distinct()):
        roles = past_roles(apps, org)
        mine = decided.filter(organization_id=org)
        for user in User.objects.filter(pk__in=list(mine.order_by().values_list("decided_by_id", flat=True).distinct())):
            role, since = roles.get(user.pk, (WORKER if user.role == "employee" else "", None))
            if role:
                rows = mine.filter(decided_by_id=user.pk)
                (rows.filter(decided_at__gte=since) if since else rows).update(decided_role=role)


class Migration(migrations.Migration):

    dependencies = [
        ("attendance", "0019_attendanceday_late_confirmed"),
        ("core", "0003_audit_actor_role"),
        ("organizations", "0005_access_role_default"),
    ]

    operations = [
        migrations.AddField(model_name="attendanceday", name="decided_role",
                            field=models.CharField(blank=True, default="", max_length=10,
                                                   verbose_name="Peran yang memutuskan")),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
