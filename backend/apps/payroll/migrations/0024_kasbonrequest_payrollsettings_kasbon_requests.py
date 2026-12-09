# G29-1 (9 Des 2026): pengajuan kasbon dari HP (kasbon_rules.py, kasbon.py).

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('employees', '0001_initial'),
        ('organizations', '0001_initial'),
        ('payroll', '0023_payrollsettings_late_permit_fine'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='payrollsettings',
            name='kasbon_requests',
            field=models.JSONField(blank=True, default=dict, help_text='{"enabled": false, "approver": "hr", ...}, see kasbon_rules.py', verbose_name='Pengajuan kasbon dari HP'),
        ),
        migrations.CreateModel(
            name='KasbonRequest',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('kind', models.CharField(choices=[('kasbon', 'Kasbon'), ('cicilan', 'Pinjaman cicilan')], default='kasbon', max_length=10, verbose_name='Jenis')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=14, verbose_name='Jumlah')),
                ('months', models.PositiveSmallIntegerField(default=1, verbose_name='Lama cicilan (bulan)')),
                ('reason', models.CharField(blank=True, default='', max_length=200, verbose_name='Keperluan')),
                ('status', models.CharField(choices=[('atasan', 'Menunggu atasan'), ('hr', 'Menunggu HR'), ('approved', 'Disetujui, belum dicairkan'), ('paid', 'Dicairkan'), ('rejected', 'Ditolak'), ('cancelled', 'Dibatalkan')], default='hr', max_length=10)),
                ('atasan_at', models.DateTimeField(blank=True, null=True)),
                ('atasan_note', models.CharField(blank=True, default='', max_length=200)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('decision_note', models.CharField(blank=True, default='', max_length=200)),
                ('paid_on', models.DateField(blank=True, null=True, verbose_name='Tanggal dicairkan')),
                ('paid_via', models.CharField(blank=True, choices=[('tunai', 'Tunai'), ('transfer', 'Transfer')], default='', max_length=10, verbose_name='Dicairkan lewat')),
                ('paid_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('atasan_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='kasbon_requests', to='employees.employee')),
                ('loan', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='request', to='payroll.employeeloan')),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='organizations.organization')),
                ('paid_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Pengajuan kasbon',
                'verbose_name_plural': 'Pengajuan kasbon',
                'ordering': ['-created_at'],
                'indexes': [models.Index(fields=['organization', 'status'], name='payroll_kasbon_org_status'), models.Index(fields=['employee', 'status'], name='payroll_kasbon_emp_status')],
            },
        ),
    ]
