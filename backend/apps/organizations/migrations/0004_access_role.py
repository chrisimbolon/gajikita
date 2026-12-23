# G39-0 (23 Des 2026): Akses pengguna. Additive: a new table and a nullable column; every existing Staf HR keeps the
# built-in «Staf HR (tanpa uang)» (organizations/access.py), so nothing changes until a Pemilik / Admin edits a role.
import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0003_membership_employee"),
    ]

    operations = [
        migrations.CreateModel(
            name="AccessRole",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=60, verbose_name="Nama peran")),
                ("template", models.CharField(default="staf_hr", max_length=20, verbose_name="Dibuat dari")),
                ("levels", models.JSONField(blank=True, default=dict, verbose_name="Tidak / Lihat / Ubah per area")),
                ("all_sites", models.BooleanField(default=True, verbose_name="Semua lokasi")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   related_name="access_roles", to="organizations.organization")),
            ],
            options={
                "verbose_name": "Access Role",
                "verbose_name_plural": "Access Roles",
                "ordering": ["created_at"],
                "unique_together": {("organization", "name")},
            },
        ),
        migrations.AddField(
            model_name="organizationmembership",
            name="access_role",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="memberships", to="organizations.accessrole",
                                    verbose_name="Peran akses"),
        ),
    ]
