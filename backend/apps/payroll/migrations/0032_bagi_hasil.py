# G43-2a (24 Des 2026): «Bagi hasil kendaraan». Additive: an optional route on each Produksi entry (empty for every
# entry made before) and the fuel log of a driver's vehicle (empty until HR uses it).
import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0017_employee_email_pin_expires_at"),
        ("organizations", "0005_access_role_default"),
        ("payroll", "0031_production_day_rules"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="productionentry",
            name="route",
            field=models.CharField(blank=True, default="", max_length=40, verbose_name="Rute"),
        ),
        migrations.CreateModel(
            name="FuelFill",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("code", models.SlugField(max_length=40, verbose_name="Jenis")),
                ("date", models.DateField(verbose_name="Tanggal isi")),
                ("liters", models.DecimalField(decimal_places=2, max_digits=8, verbose_name="Liter")),
                ("price", models.DecimalField(decimal_places=2, max_digits=10, verbose_name="Harga per liter")),
                ("tool", models.CharField(blank=True, default="", max_length=60, verbose_name="Kendaraan")),
                ("note", models.CharField(blank=True, default="", max_length=200, verbose_name="Catatan")),
                ("entered_by_name", models.CharField(blank=True, default="", max_length=120)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                               related_name="fuel_fills", to="employees.employee")),
                ("entered_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   to="organizations.organization")),
            ],
            options={
                "verbose_name": "Isi solar",
                "verbose_name_plural": "Isi solar",
                "ordering": ["date", "created_at"],
                "indexes": [models.Index(fields=["organization", "code", "date"], name="payroll_fuel_org_code_date")],
            },
        ),
    ]
