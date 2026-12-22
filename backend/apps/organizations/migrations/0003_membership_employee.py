# G38-1 (22 Des 2026): a Staf HR login points at that person's own employee record. Additive: a nullable column.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0017_employee_email_pin_expires_at"),
        ("organizations", "0002_organization_logo"),
    ]

    operations = [
        migrations.AddField(
            model_name="organizationmembership",
            name="employee",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="office_memberships", to="employees.employee",
                                    verbose_name="Data karyawan orang ini"),
        ),
    ]
