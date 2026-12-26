# =============================================================================
# === backend/apps/employees/reminder_email.py ===
# =============================================================================
"""
G43-3a (26 Des 2026) — the «Pengingat kontrak» e-mails. Sent by `python manage.py send_reminders`, which the droplet
runs every 15 minutes (deploy/seegaji-reminders.cron, installed by the deploy like the nightly backup).

  run(org, now)     what contract_rules.email_plan says is due for one company, now (local time):
                      the weekly summary (once per ISO week, on the chosen day, from the chosen hour, only with names)
                      «tinggal N hari / sudah lewat» (once per person, kind and date; from the same hour)
                    The keys are written FIRST (unique per company): a second run at the same moment finds them and
                    sends nothing. If not one recipient could be reached, the keys are removed again, so the next run
                    tries again; a partial failure is logged and not repeated (no double mail for the others).
  recipients()      Pemilik, Admin and HR (to_admins), and staff roles whose «Detail karyawan» is Lihat / Ubah
                    (to_staff); active logins with a real address only.

Names, positions and dates only: never a wage, NIK or bank number.
"""
import logging
from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction

from apps.organizations import access
from apps.organizations.models import OrganizationMembership
from apps.organizations.permissions import HR_ROLES, STAFF

from . import contract_rules as R
from . import contracts as C
from .models import ReminderEmail
from .pin_email import _deliver, email_ready, mask_email
from .worker_login import WORKER_EMAIL_DOMAIN

log = logging.getLogger(__name__)


def ready():
    return email_ready()


def recipients(org, rules):
    """[(name, email)] — sorted, one per address."""
    out = {}
    ms = (OrganizationMembership.objects.filter(organization=org, is_active=True, user__is_active=True)
          .select_related("user", "access_role"))
    for m in ms:
        email = (m.user.email or "").strip().lower()
        if not email or email.endswith("@" + WORKER_EMAIL_DOMAIN):
            continue
        if m.role in HR_ROLES and rules.to_admins:
            out.setdefault(email, m.user.full_name)
        elif m.role == STAFF and rules.to_staff and m.employee_id:
            if access.levels_of(m).get("karyawan_detail", access.NONE) != access.NONE:
                out.setdefault(email, m.user.full_name)
    return sorted(((n, e) for e, n in out.items()), key=lambda x: (x[0] or "", x[1]))


def recipient_preview(org, rules):
    return [{"name": n, "email": mask_email(e)} for n, e in recipients(org, rules)]


def _message(org, rows, weekly, name, email):
    url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/dashboard"
    n = len(rows)
    subject = (f"SeeGaji · {n} kontrak / masa percobaan perlu diputuskan – {org.name}" if weekly
               else f"SeeGaji · Kontrak / masa percobaan: segera diputuskan – {org.name}")
    intro = ("Ringkasan minggu ini: kontrak dan masa percobaan yang perlu diputuskan." if weekly
             else "Beberapa kontrak atau masa percobaan tinggal sebentar lagi, atau sudah lewat.")
    lines = [R.row_sentence(r) for r in rows]
    text = "\n".join([f"Halo {name},", "", f"{intro} ({org.name})", ""] + [f"- {x}" for x in lines] + [
        "", f"Putuskan di Ringkasan: {url}",
        "SeeGaji hanya mengingatkan; tidak ada yang berubah sebelum HR memutuskan.", "",
        "Pengingat ini diatur di Pengaturan → Pengingat kontrak. Email otomatis; mohon tidak dibalas."])
    e = escape
    items = "".join(f"<li style=\"margin:4px 0\">{e(x)}</li>" for x in lines)
    html = f"""<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1d2b36;max-width:560px">
<p>Halo {e(name)},</p>
<p>{e(intro)} (<b>{e(org.name)}</b>)</p>
<ul style="padding-left:20px">{items}</ul>
<p style="margin:18px 0"><a href="{e(url)}" style="background:#013D5A;color:#ffffff;text-decoration:none;padding:11px 18px;border-radius:8px;font-weight:700">Buka Ringkasan</a></p>
<p style="color:#5b6b78;font-size:13px">SeeGaji hanya mengingatkan; tidak ada yang berubah sebelum HR memutuskan.<br>
Pengingat ini diatur di Pengaturan → Pengingat kontrak. Email otomatis; mohon tidak dibalas.</p>
</div>"""
    msg = EmailMultiAlternatives(subject=subject, body=text, from_email=settings.DEFAULT_FROM_EMAIL, to=[email])
    msg.attach_alternative(html, "text/html")
    return msg


def run(org, now):
    """-> {"sent": n messages, "keys": [...], "skipped": reason or ""}."""
    rules = C.rules_of(org)
    if not rules.enabled:
        return {"sent": 0, "keys": [], "skipped": "off"}
    rows = C.due(org, now.date(), rules)
    sent_keys = set(ReminderEmail.objects.filter(organization=org).values_list("key", flat=True))
    plan = R.email_plan(rules, now, rows, sent_keys)
    if not plan["mark"]:
        return {"sent": 0, "keys": [], "skipped": "nothing due"}
    people = recipients(org, rules)
    if not people or not ready():
        return {"sent": 0, "keys": [], "skipped": "no recipients" if not people else "email not set up"}
    try:
        with transaction.atomic():
            made = [ReminderEmail.objects.create(organization=org, key=k, recipients=len(people)) for k in plan["mark"]]
    except IntegrityError:
        return {"sent": 0, "keys": [], "skipped": "another run"}
    weekly = plan["weekly"] is not None
    body_rows = rows if weekly else plan["urgent"]
    ok = 0
    for name, email in people:
        try:
            _deliver(_message(org, body_rows, weekly, name, email))
            ok += 1
        except Exception as err:                                            # noqa: BLE001 - one address, logged
            log.warning("Contract reminder to %s failed: %r", mask_email(email), err)
    if ok == 0:
        ReminderEmail.objects.filter(pk__in=[m.pk for m in made]).delete()   # nobody got it: try again next run
        return {"sent": 0, "keys": [], "skipped": "send failed"}
    return {"sent": ok, "keys": plan["mark"], "skipped": ""}
