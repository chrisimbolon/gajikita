# G41c (23 Des 2026): «Mulai dari 0» counts from the day it was saved. Additive: one empty date; a rule already saved
# with «Mulai dari 0» gets the day it was last saved.
from django.db import migrations, models
from django.utils import timezone


def fill(apps, schema_editor):
    Rule = apps.get_model("leave", "AnnualLeaveRule")
    for r in Rule.objects.filter(opening="zero", zero_from__isnull=True):
        r.zero_from = timezone.localdate(r.updated_at)
        r.save(update_fields=["zero_from"])


class Migration(migrations.Migration):

    dependencies = [
        ('leave', '0008_annual_rule_period'),
    ]

    operations = [
        migrations.AddField(
            model_name='annualleaverule',
            name='zero_from',
            field=models.DateField(blank=True, null=True, verbose_name='Sisa lama 0 sejak'),
        ),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
