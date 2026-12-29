# G45-5a (29 Des 2026): what a company chose per official holiday. A new table; nothing existing changes.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("attendance", "0020_attendanceday_decided_role"),
        ("organizations", "0005_access_role_default"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="HolidayDecision",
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
                ("key", models.CharField(max_length=10, verbose_name="Tanggal resmi")),
                (
                    "works",
                    models.BooleanField(default=False, verbose_name="Masuk kerja"),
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
                    "event",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="attendance.companyevent",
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
                "verbose_name": "Pilihan hari libur",
                "verbose_name_plural": "Pilihan hari libur",
            },
        ),
        migrations.AddConstraint(
            model_name="holidaydecision",
            constraint=models.UniqueConstraint(
                fields=("organization", "key"), name="attendance_holiday_one_answer"
            ),
        ),
    ]
