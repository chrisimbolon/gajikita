# G35-1 (19 Des 2026): how many days after the period a worker may still ask (lupa finger, tugas luar).
# New companies start with 5. Companies that exist today keep their rule (0 = until the period ends) until HR changes
# it: DKCB said on 3 Des 2026 that tugas luar must not go past the 25th.

from django.db import migrations, models


def keep_todays_rule(apps, schema_editor):
    apps.get_model("payroll", "PayrollSettings").objects.update(ask_days_after=0)


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0027_ask_missing_out'),
    ]

    operations = [
        migrations.AddField(
            model_name='payrollsettings',
            name='ask_days_after',
            field=models.PositiveSmallIntegerField(default=5, verbose_name='Pengajuan karyawan masih bisa setelah periode (hari)'),
        ),
        migrations.RunPython(keep_todays_rule, migrations.RunPython.noop),
    ]
