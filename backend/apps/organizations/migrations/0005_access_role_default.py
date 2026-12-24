# G39-1 (23 Des 2026): the company's built-in «Staf HR (tanpa uang)» as a row once HR edits it. Additive.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0004_access_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="accessrole",
            name="is_default",
            field=models.BooleanField(default=False, verbose_name="Peran bawaan"),
        ),
        migrations.AddConstraint(
            model_name="accessrole",
            constraint=models.UniqueConstraint(condition=models.Q(("is_default", True)), fields=("organization",),
                                               name="one_default_access_role"),
        ),
    ]
