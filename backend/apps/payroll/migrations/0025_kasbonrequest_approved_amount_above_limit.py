# G29-4 (10 Des 2026): finance approves the exact kasbon amount; over-the-limit requests kept as such.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0024_kasbonrequest_payrollsettings_kasbon_requests'),
    ]

    operations = [
        migrations.AddField(
            model_name='kasbonrequest',
            name='approved_amount',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True, verbose_name='Jumlah disetujui'),
        ),
        migrations.AddField(
            model_name='kasbonrequest',
            name='above_limit',
            field=models.BooleanField(default=False, verbose_name='Melebihi batas saat diajukan'),
        ),
    ]
