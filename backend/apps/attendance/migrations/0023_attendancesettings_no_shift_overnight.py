# G53 (1 Jan 2027): one new column with today's behaviour ("join") as its default; no existing row changes meaning.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("attendance", "0022_meal_decision"),
    ]

    operations = [
        migrations.AddField(
            model_name="attendancesettings",
            name="no_shift_overnight",
            field=models.CharField(
                choices=[("join", "Gabungkan jadi satu hari kerja"), ("split", "Pisahkan jadi dua hari")],
                default="join",
                max_length=10,
                verbose_name="Tap malam lalu pagi (tanpa shift)",
            ),
        ),
    ]
