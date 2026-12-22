# G40-1 (22 Des 2026): "Upload buku pinjaman" (loan_book.py). Additive only: a new table, a nullable link on
# EmployeeLoan and a JSON field with an empty default.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('organizations', '0001_initial'),
        ('payroll', '0028_ask_days_after'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='payrollsettings',
            name='loan_book_columns',
            field=models.JSONField(blank=True, default=dict, help_text='{"name": "karyawan", "remaining": "saldo hutang", ...}', verbose_name='Kolom buku pinjaman (Excel)'),
        ),
        migrations.CreateModel(
            name='LoanBookUpload',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('file_name', models.CharField(max_length=200)),
                ('checksum', models.CharField(max_length=64)),
                ('sheet', models.CharField(blank=True, default='', max_length=100)),
                ('kind', models.CharField(max_length=10)),
                ('book_month', models.DateField(blank=True, null=True, verbose_name='Buku bulan')),
                ('paid', models.BooleanField(default=False, verbose_name='Bulan buku sudah digaji')),
                ('start_month', models.DateField(verbose_name='Mulai berlaku di payroll bulan')),
                ('summary', models.JSONField(blank=True, default=dict)),
                ('changes', models.JSONField(blank=True, default=list)),
                ('uploaded_at', models.DateTimeField(auto_now_add=True)),
                ('undone_at', models.DateTimeField(blank=True, null=True)),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='organizations.organization')),
                ('undone_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('uploaded_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Upload buku pinjaman',
                'verbose_name_plural': 'Upload buku pinjaman',
                'ordering': ['-uploaded_at'],
            },
        ),
        migrations.AddField(
            model_name='employeeloan',
            name='book_upload',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='loans', to='payroll.loanbookupload', verbose_name='Dari upload buku pinjaman'),
        ),
    ]
