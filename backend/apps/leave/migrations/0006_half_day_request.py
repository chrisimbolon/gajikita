# G33-3 (16 Des 2026): a 1/2 hari cuti / izin asked on the phone.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('employees', '0001_initial'),
        ('leave', '0005_leaverequest_mc_leaverequest_supervisor_ok_at_and_more'),
        ('organizations', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='HalfDayRequest',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('kind', models.CharField(choices=[('paid', '½ hari cuti tahunan'), ('unpaid', '½ hari izin tanpa upah')], max_length=10, verbose_name='Jenis')),
                ('part', models.CharField(choices=[('am', 'Pagi'), ('pm', 'Siang')], max_length=2, verbose_name='Pagi / siang')),
                ('date', models.DateField(verbose_name='Tanggal')),
                ('reason', models.CharField(max_length=500, verbose_name='Keterangan')),
                ('status', models.CharField(choices=[('pending', 'Menunggu persetujuan'), ('approved', 'Disetujui'), ('rejected', 'Ditolak'), ('cancelled', 'Dibatalkan')], default='pending', max_length=10)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('decision_note', models.CharField(blank=True, default='', max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='half_day_requests', to='employees.employee')),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='organizations.organization')),
                ('requested_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Pengajuan ½ hari',
                'verbose_name_plural': 'Pengajuan ½ hari',
                'ordering': ['-date', '-created_at'],
                'indexes': [models.Index(fields=['organization', 'status'], name='leave_half_org_status'), models.Index(fields=['employee', 'date'], name='leave_half_emp_date')],
            },
        ),
        migrations.AddConstraint(
            model_name='halfdayrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'pending')), fields=('employee', 'date'), name='leave_half_one_waiting'),
        ),
    ]
