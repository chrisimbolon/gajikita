# G41 (23 Des 2026): cuti tahunan on the payroll period's first day, "start from 0", and how a new worker starts.
# Additive: a longer choice field and three fields whose defaults keep every existing rule exactly as it was.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leave', '0007_annual_leave_rules'),
    ]

    operations = [
        migrations.AlterField(
            model_name='annualleaverule',
            name='credit',
            field=models.CharField(choices=[('end', 'Akhir bulan'), ('start', 'Awal bulan'), ('period', 'Awal periode gaji')], default='end', max_length=10, verbose_name='Hari cuti masuk'),
        ),
        migrations.AddField(
            model_name='annualleaverule',
            name='period_day',
            field=models.PositiveSmallIntegerField(default=0, verbose_name='Tanggal awal periode gaji'),
        ),
        migrations.AddField(
            model_name='annualleaverule',
            name='opening',
            field=models.CharField(choices=[('carry', 'Dibawa (saldo awal diisi HR)'), ('zero', 'Mulai dari 0 untuk semua')], default='carry', max_length=10, verbose_name='Sisa cuti sebelum aturan ini'),
        ),
        migrations.AddField(
            model_name='annualleaverule',
            name='newcomer',
            field=models.CharField(choices=[('lump', '12 hari sekaligus setelah 12 bulan'), ('monthly', 'Setelah 12 bulan: 1 hari setiap bulan')], default='lump', max_length=10, verbose_name='Karyawan baru'),
        ),
    ]
