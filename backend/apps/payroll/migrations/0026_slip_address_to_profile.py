# G33-1 (16 Des 2026): the slip's address now comes from Profil perusahaan, so the address typed in
# Pengaturan payroll (the one slips printed) moves there. The old value is kept, so going back is safe.

from django.db import migrations


def copy_address(apps, schema_editor):
    Organization = apps.get_model('organizations', 'Organization')
    PayrollSettings = apps.get_model('payroll', 'PayrollSettings')
    for organization_id, address in PayrollSettings.objects.values_list('organization_id', 'slip_address'):
        if address.strip():
            Organization.objects.filter(pk=organization_id).update(address=address.strip())


class Migration(migrations.Migration):

    dependencies = [
        ('organizations', '0001_initial'),
        ('payroll', '0025_kasbonrequest_approved_amount_above_limit'),
    ]

    operations = [
        migrations.RunPython(copy_address, migrations.RunPython.noop),
    ]
