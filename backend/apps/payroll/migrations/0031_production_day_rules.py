# G43-1a (24 Des 2026): "Dicatat per hari" for everyone. Additive: an optional vehicle/machine on each Produksi entry
# (empty for every entry made before) and a small table of the dates HR counted by hand (empty until HR uses it).
import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0017_employee_email_pin_expires_at"),
        ("organizations", "0005_access_role_default"),
        ("payroll", "0030_phone_slips"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="productionentry",
            name="tool",
            field=models.CharField(blank=True, default="", max_length=60, verbose_name="Alat / kendaraan"),
        ),
        migrations.CreateModel(
            name="ProductionDayFix",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("code", models.SlugField(max_length=40, verbose_name="Jenis")),
                ("date", models.DateField(verbose_name="Tanggal")),
                ("value", models.DecimalField(decimal_places=2, max_digits=4, verbose_name="Dihitung")),
                ("reason", models.CharField(max_length=200, verbose_name="Alasan")),
                ("set_by_name", models.CharField(blank=True, default="", max_length=120)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                               related_name="production_day_fixes", to="employees.employee")),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   to="organizations.organization")),
                ("set_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                             related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Hari produksi diubah HR",
                "verbose_name_plural": "Hari produksi diubah HR",
                "constraints": [models.UniqueConstraint(fields=("organization", "employee", "code", "date"),
                                                        name="payroll_prod_dayfix_one")],
            },
        ),
    ]
