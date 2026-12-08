# G28-3 (8 Des 2026): "Potong sesuai aturan" — HR checked the day's fines and they stand.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('attendance', '0018_latepermitrequest'),
    ]

    operations = [
        migrations.AddField(
            model_name='attendanceday',
            name='late_confirmed',
            field=models.BooleanField(default=False, verbose_name='Potongan dicek HR'),
        ),
    ]
