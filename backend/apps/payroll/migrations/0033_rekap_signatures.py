# G43-3a (26 Des 2026): «Tanda tangan rekapan». Additive: an empty list for every company (no boxes, as before).
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payroll", "0032_bagi_hasil"),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollsettings",
            name="rekap_signatures",
            field=models.JSONField(blank=True, default=list, verbose_name="Tanda tangan rekapan"),
        ),
    ]
