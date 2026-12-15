# G31-1 (11 Des 2026): the karyawan's e-mail (for "Kirim PIN ke email") and how long an e-mailed PIN works.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('employees', '0016_employee_overtime_or_incentive'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='email',
            field=models.EmailField(blank=True, default='', max_length=254, verbose_name='Email'),
        ),
        migrations.AddField(
            model_name='employee',
            name='pin_expires_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='PIN sementara berlaku sampai'),
        ),
    ]
