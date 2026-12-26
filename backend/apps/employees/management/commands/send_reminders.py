"""
G43-3a (26 Des 2026) — `python manage.py send_reminders`: the «Pengingat kontrak» e-mails of every company whose
setting is on (employees/reminder_email.py). Safe to run as often as you like: each reminder is sent once (keys).
The droplet runs it every 15 minutes: deploy/seegaji-reminders.cron (installed by .github/workflows/deploy.yml).

  python manage.py send_reminders            send what is due now
  python manage.py send_reminders --dry-run  only say what would be sent (nothing sent, nothing marked)
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.employees import contract_rules as R
from apps.employees import contracts as C
from apps.employees import reminder_email as M
from apps.employees.models import ContractReminderSettings, ReminderEmail


class Command(BaseCommand):
    help = "Kirim email «Pengingat kontrak» yang jatuh tempo (aman dijalankan berulang)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Hanya tampilkan, tidak mengirim.")

    def handle(self, *args, **opts):
        now = timezone.localtime()
        rows = ContractReminderSettings.objects.select_related("organization").filter(organization__is_active=True)
        for row in rows:
            org = row.organization
            if not R.safe(row.rules).enabled:
                continue
            if opts["dry_run"]:
                rules = R.safe(row.rules)
                due = C.due(org, now.date(), rules)
                sent = set(ReminderEmail.objects.filter(organization=org).values_list("key", flat=True))
                plan = R.email_plan(rules, now, due, sent)
                self.stdout.write(f"{org.name}: {len(due)} perlu diputuskan · weekly={plan['weekly']} · "
                                  f"segera={len(plan['urgent'])} · penerima={len(M.recipients(org, rules))}")
                continue
            try:
                out = M.run(org, now)
            except Exception as err:                                  # noqa: BLE001 - one company never stops the rest
                self.stderr.write(f"{now:%Y-%m-%d %H:%M} {org.name}: gagal ({err!r})")
                continue
            if out["sent"]:
                self.stdout.write(f"{now:%Y-%m-%d %H:%M} {org.name}: {out['sent']} email · {', '.join(out['keys'])}")
