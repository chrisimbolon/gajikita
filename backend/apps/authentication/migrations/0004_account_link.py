# G37-1 (21 Des 2026): one-time links for office users (invitation; from G37-2 also a new e-mail's confirmation).

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0003_customuser_must_change_password'),
        ('organizations', '0002_organization_logo'),
    ]

    operations = [
        migrations.CreateModel(
            name='AccountLink',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('purpose', models.CharField(choices=[('invite', 'Undangan'), ('email', 'Konfirmasi email baru')], max_length=10)),
                ('token_hash', models.CharField(max_length=64, unique=True)),
                ('new_email', models.EmailField(blank=True, default='', max_length=254)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('expires_at', models.DateTimeField()),
                ('used_at', models.DateTimeField(blank=True, null=True)),
                ('voided_at', models.DateTimeField(blank=True, null=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('organization', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='organizations.organization')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='account_links', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Tautan akun',
                'verbose_name_plural': 'Tautan akun',
                'indexes': [models.Index(fields=['user', 'purpose'], name='acctlink_user_purpose')],
            },
        ),
    ]
