# G33-1 (16 Des 2026): the company logo.

import apps.organizations.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('organizations', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='organization',
            name='logo',
            field=models.FileField(blank=True, default='', max_length=200, upload_to=apps.organizations.models.logo_path, verbose_name='Logo'),
        ),
    ]
