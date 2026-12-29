# G45-4a (29 Des 2026): the saved column views of Laporan -> Daftar gaji. One new field, empty; nothing else changes.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payroll", "0034_production_upload"),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollsettings",
            name="report_views",
            field=models.JSONField(
                blank=True, default=list, verbose_name="Tampilan laporan daftar gaji"
            ),
        ),
    ]
