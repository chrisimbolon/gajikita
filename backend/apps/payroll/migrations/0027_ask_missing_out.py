# G33-6 (18 Des 2026): Saran SeeGaji asks HR about a missing clock-out. On for every company: it only asks.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0026_slip_address_to_profile'),
    ]

    operations = [
        migrations.AddField(
            model_name='payrollsettings',
            name='ask_missing_out',
            field=models.BooleanField(default=True, verbose_name='Tanya HR bila jam pulang belum ada'),
        ),
        migrations.AddField(
            model_name='payrollsettings',
            name='ask_missing_out_minutes',
            field=models.PositiveSmallIntegerField(default=30, verbose_name='Tap pagi ditanya bila lebih awal dari jam masuk (menit)'),
        ),
    ]
