# G43-3a (26 Des 2026): kontrak & masa percobaan. Additive: two empty fields on Employee (nobody has a contract date or
# a probation decision until HR fills one in), the history of HR's decisions, the company's setting (no row = off) and
# the log of reminder e-mails sent.
import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0017_employee_email_pin_expires_at"),
        ("organizations", "0005_access_role_default"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="employee",
            name="contract_end_date",
            field=models.DateField(blank=True, null=True, verbose_name="Kontrak sampai"),
        ),
        migrations.AddField(
            model_name="employee",
            name="probation_result",
            field=models.CharField(blank=True, choices=[("", "Belum diputuskan"), ("passed", "Lolos"),
                                                        ("failed", "Tidak lolos")],
                                   default="", max_length=10, verbose_name="Hasil masa percobaan"),
        ),
        migrations.CreateModel(
            name="ContractStep",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("extend", "Kontrak diperpanjang"),
                                                   ("permanent", "Dijadikan karyawan tetap"),
                                                   ("ended", "Kontrak tidak diperpanjang"),
                                                   ("probation_passed", "Lolos masa percobaan"),
                                                   ("probation_failed", "Tidak lolos masa percobaan")],
                                          max_length=20, verbose_name="Langkah")),
                ("start", models.DateField(blank=True, null=True, verbose_name="Mulai")),
                ("end", models.DateField(blank=True, null=True, verbose_name="Sampai")),
                ("note", models.CharField(blank=True, default="", max_length=200, verbose_name="Catatan")),
                ("before", models.JSONField(blank=True, default=dict)),
                ("after", models.JSONField(blank=True, default=dict)),
                ("by_name", models.CharField(blank=True, default="", max_length=120)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                         related_name="+", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                               related_name="contract_steps", to="employees.employee")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   to="organizations.organization")),
            ],
            options={
                "verbose_name": "Langkah kontrak",
                "verbose_name_plural": "Langkah kontrak",
                "ordering": ["created_at"],
            },
        ),
        migrations.CreateModel(
            name="ContractReminderSettings",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("rules", models.JSONField(blank=True, default=dict, verbose_name="Pengingat kontrak")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   to="organizations.organization")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Pengingat kontrak",
                "verbose_name_plural": "Pengingat kontrak",
                "constraints": [models.UniqueConstraint(fields=("organization",),
                                                        name="one_contract_reminder_settings_per_org")],
            },
        ),
        migrations.CreateModel(
            name="ReminderEmail",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("key", models.CharField(max_length=120, verbose_name="Kunci")),
                ("recipients", models.PositiveSmallIntegerField(default=0, verbose_name="Penerima")),
                ("sent_at", models.DateTimeField(auto_now_add=True)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   to="organizations.organization")),
            ],
            options={
                "verbose_name": "Email pengingat",
                "verbose_name_plural": "Email pengingat",
                "constraints": [models.UniqueConstraint(fields=("organization", "key"), name="one_reminder_email_per_key")],
            },
        ),
    ]
