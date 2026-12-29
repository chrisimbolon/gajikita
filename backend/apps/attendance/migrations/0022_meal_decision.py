# G46a (29 Des 2026): HR's own answer for uang makan per person per day. One new, empty table; nothing existing changes.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("attendance", "0021_holiday_decision"),
        ("employees", "0018_contract_reminders"),
        ("organizations", "0005_access_role_default"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MealDecision",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("date", models.DateField(verbose_name="Tanggal")),
                ("count", models.PositiveSmallIntegerField(verbose_name="Berapa kali")),
                (
                    "paid_by",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("supervisor", "Supervisor / manager (kas kecil)"),
                            ("customer", "Customer"),
                            ("other", "Lainnya"),
                        ],
                        default="",
                        max_length=12,
                        verbose_name="Ditanggung",
                    ),
                ),
                (
                    "note",
                    models.CharField(
                        blank=True, default="", max_length=200, verbose_name="Catatan"
                    ),
                ),
                ("decided_at", models.DateTimeField(auto_now=True)),
                (
                    "decided_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "employee",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="meal_decisions",
                        to="employees.employee",
                    ),
                ),
                (
                    "organization",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="organizations.organization",
                    ),
                ),
            ],
            options={
                "verbose_name": "Keputusan uang makan",
                "verbose_name_plural": "Keputusan uang makan",
                "indexes": [
                    models.Index(
                        fields=["organization", "date"], name="attendance_meal_org_date"
                    )
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="mealdecision",
            constraint=models.UniqueConstraint(
                fields=("employee", "date"), name="attendance_meal_one_per_day"
            ),
        ),
        migrations.AddConstraint(
            model_name="mealdecision",
            constraint=models.CheckConstraint(
                check=models.Q(("count__lte", 5)), name="attendance_meal_count_max"
            ),
        ),
    ]
