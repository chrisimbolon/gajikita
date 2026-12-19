# G36-1 (19 Des 2026): jatah cuti tahunan per company, and the saldo awal. No company gets a rule by itself.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('employees', '0001_initial'),
        ('leave', '0006_half_day_request'),
        ('organizations', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AnnualLeaveRule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('start', models.DateField(verbose_name='Mulai berlaku')),
                ('monthly', models.BooleanField(default=False, verbose_name='1 hari setiap bulan')),
                ('credit', models.CharField(choices=[('end', 'Akhir bulan'), ('start', 'Awal bulan')], default='end', max_length=5, verbose_name='Hari cuti masuk')),
                ('carry_months', models.PositiveSmallIntegerField(default=0, verbose_name='Sisa berlaku sampai (bulan setelah 31 Desember)')),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='organizations.organization')),
            ],
            options={
                'verbose_name': 'Aturan cuti tahunan',
                'verbose_name_plural': 'Aturan cuti tahunan',
                'ordering': ['start'],
            },
        ),
        migrations.CreateModel(
            name='AnnualLeaveOpening',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('starts_on', models.DateField(verbose_name='Dihitung untuk aturan mulai')),
                ('jar_year', models.PositiveSmallIntegerField(verbose_name='Cuti tahun')),
                ('days', models.DecimalField(decimal_places=1, default=0, max_digits=4, verbose_name='Sisa (hari)')),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='annual_openings', to='employees.employee')),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='organizations.organization')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Saldo awal cuti',
                'verbose_name_plural': 'Saldo awal cuti',
            },
        ),
        migrations.AddConstraint(
            model_name='annualleaverule',
            constraint=models.UniqueConstraint(fields=('organization', 'start'), name='leave_rule_once'),
        ),
        migrations.AddConstraint(
            model_name='annualleaveopening',
            constraint=models.UniqueConstraint(fields=('employee', 'starts_on', 'jar_year'), name='leave_opening_once'),
        ),
    ]
