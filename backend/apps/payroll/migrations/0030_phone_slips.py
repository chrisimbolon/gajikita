# G42 (24 Des 2026): Slip gaji di HP. Additive: a settings field (empty = off, as before) and a small table of who
# opened his slip on the phone.
import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0017_employee_email_pin_expires_at"),
        ("payroll", "0029_loan_book"),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollsettings",
            name="phone_slips",
            field=models.JSONField(blank=True, default=dict, verbose_name="Slip gaji di HP"),
        ),
        migrations.CreateModel(
            name="PhoneSlipOpen",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("first_at", models.DateTimeField(auto_now_add=True)),
                ("last_at", models.DateTimeField(auto_now=True)),
                ("times", models.PositiveIntegerField(default=1)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                               related_name="phone_slip_opens", to="employees.employee")),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="phone_opens",
                                          to="payroll.payrun")),
            ],
            options={"unique_together": {("run", "employee")}},
        ),
    ]
