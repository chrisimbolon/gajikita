"""
G25-5a2 (4 Des 2026): the three overlapping fields for a long late arrival / early leave become ONE table with
dates (PayrollSettings.late_rules, see engine.py "G25-5a2"). Every company keeps exactly the rules it had:

  long_late_half_day_minutes = 120 (G13-4, "more than")    -> from the beginning: late / early 121+ = ½ hari
  late_full_day_minutes = 60 (G25-5a, "or more")           -> late 60+ = 1 hari
  early_half_day_minutes = 60 (G25-5a, "more than")        -> early 61+ = ½ hari
  late_rules_from (G25-5a)                                  -> the date the G25-5a rows start (old rows before it)
"""
from django.db import migrations, models


def table(long_limit, late_full, early_half, start):
    old = {"late": {"minutes": long_limit + 1, "halves": 1} if long_limit else None,
           "early": {"minutes": long_limit + 1, "halves": 1} if long_limit else None}
    if not (late_full or early_half):
        return [{"from": None, **old}] if long_limit else []
    new = {"late": {"minutes": late_full, "halves": 2} if late_full else old["late"],
           "early": {"minutes": early_half + 1, "halves": 1} if early_half else old["early"]}
    if start is None:
        return [{"from": None, **new}]
    return ([{"from": None, **old}] if long_limit else []) + [{"from": start.isoformat(), **new}]


def forward(apps, schema_editor):
    Settings = apps.get_model("payroll", "PayrollSettings")
    for s in Settings.objects.all():
        s.late_rules = table(s.long_late_half_day_minutes, s.late_full_day_minutes, s.early_half_day_minutes,
                             s.late_rules_from)
        s.save(update_fields=["late_rules"])


def backward(apps, schema_editor):
    Settings = apps.get_model("payroll", "PayrollSettings")
    for s in Settings.objects.all():
        first = (s.late_rules or [None])[0] or {}
        late = first.get("late") or {}
        s.long_late_half_day_minutes = (late["minutes"] - 1) if late.get("halves") == 1 and late.get("minutes", 0) > 1 else None
        s.save(update_fields=["long_late_half_day_minutes"])


class Migration(migrations.Migration):

    dependencies = [
        ("payroll", "0021_payrollsettings_early_half_day_minutes_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollsettings",
            name="late_rules",
            field=models.JSONField(blank=True, default=list, verbose_name="Aturan terlambat & pulang cepat",
                                   help_text='[{"from": null, "late": {"minutes": 121, "halves": 1}, "early": ...}], '
                                             "see engine.py G25-5a2"),
        ),
        migrations.RunPython(forward, backward),
        migrations.RemoveField(model_name="payrollsettings", name="long_late_half_day_minutes"),
        migrations.RemoveField(model_name="payrollsettings", name="late_full_day_minutes"),
        migrations.RemoveField(model_name="payrollsettings", name="early_half_day_minutes"),
        migrations.RemoveField(model_name="payrollsettings", name="late_rules_from"),
    ]
