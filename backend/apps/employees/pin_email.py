# =============================================================================
# === backend/apps/employees/pin_email.py ===
# =============================================================================
"""
G31-1 (11 Des 2026): HR sends a worker a new, temporary PIN by e-mail (Anthony's request, DKCB).

  send_pin_email(employee, phone, actor)  -> {"email": masked, "expires_at": datetime}

The rules, in the order they are checked:
  - the employee is active and has an e-mail address in Karyawan;
  - not twice within a minute (a double click, or a nervous HR);
  - a fresh PIN is made (the old one stops working), valid PIN_EMAIL_HOURS; the worker must set his own PIN at
    the first login (as with a PIN handed over in person);
  - ALL OR NOTHING: the new PIN is saved only if the e-mail provider accepted the message. If sending fails,
    the database is rolled back and the old PIN keeps working;
  - the audit log records who sent it to which (masked) address, never the PIN.

The PIN is returned to nobody: HR does not see it, it only travels in the e-mail.
"""
import logging
from datetime import timedelta
from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record_audit
from apps.core.email_backends import EmailSendError

from .models import Employee
from .worker_login import enable_login

log = logging.getLogger(__name__)

PIN_EMAIL_HOURS = 72
RESEND_GAP_SECONDS = 60
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


class PinEmailError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def mask_email(address):
    """'fenysaputra6@gmail.com' -> 'f•••@gmail.com' (enough for HR to recognise it, not to copy it)."""
    local, _, domain = (address or "").partition("@")
    return f"{local[:1]}•••@{domain}" if local and domain else "•••"


def email_ready():
    """True when this server can really send (a Resend key), or is a dev / test setup that only pretends."""
    backend = getattr(settings, "EMAIL_BACKEND", "")
    return bool(getattr(settings, "RESEND_API_KEY", "")) or bool(getattr(settings, "DEBUG", False)) \
        or backend.endswith("locmem.EmailBackend")


def _when(dt):
    local = timezone.localtime(dt)
    return f"{local.day} {MONTHS[local.month - 1]} {local.year} jam {local:%H.%M} {local.tzname() or ''}".strip()


def _message(employee, pin, expires_at):
    org = employee.organization.name
    url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/karyawan"                         # G36-7 (was /absen/masuk)
    lines = [
        f"Halo {employee.full_name},",
        "",
        f"{org} memakai SeeGaji untuk absen dan pengajuan dari HP. Ini data login Anda:",
        "",
        f"Alamat : {url}",
        f"No. HP : {employee.login_phone}",
        f"PIN    : {pin}",
        "",
        f"PIN ini sementara dan berlaku sampai {_when(expires_at)}.",
        "Saat pertama masuk, Anda wajib membuat PIN sendiri.",
        "",
        "Jangan berikan PIN ke siapa pun, termasuk teman kerja.",
        f"Tidak merasa meminta PIN? Abaikan email ini dan beri tahu HR {org}.",
        "",
        "Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.",
    ]
    e = escape
    html = f"""<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1d2b36;max-width:520px">
<p>Halo {e(employee.full_name)},</p>
<p>{e(org)} memakai SeeGaji untuk absen dan pengajuan dari HP. Ini data login Anda:</p>
<table style="border-collapse:collapse;margin:8px 0 14px">
<tr><td style="padding:3px 14px 3px 0;color:#5b6b78">Alamat</td><td><a href="{e(url)}">{e(url)}</a></td></tr>
<tr><td style="padding:3px 14px 3px 0;color:#5b6b78">No. HP</td><td><b>{e(employee.login_phone or "")}</b></td></tr>
<tr><td style="padding:3px 14px 3px 0;color:#5b6b78">PIN</td><td style="font-size:24px;font-weight:700;letter-spacing:4px;font-family:monospace">{e(pin)}</td></tr>
</table>
<p>PIN ini sementara dan berlaku sampai <b>{e(_when(expires_at))}</b>. Saat pertama masuk, Anda wajib membuat PIN sendiri.</p>
<p>Jangan berikan PIN ke siapa pun, termasuk teman kerja. Tidak merasa meminta PIN? Abaikan email ini dan beri tahu HR {e(org)}.</p>
<p style="color:#5b6b78;font-size:13px">Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.</p>
</div>"""
    msg = EmailMultiAlternatives(subject=f"PIN login SeeGaji – {org}", body="\n".join(lines),
                                 from_email=settings.DEFAULT_FROM_EMAIL, to=[employee.email])
    msg.attach_alternative(html, "text/html")
    return msg


def _deliver(message):
    """Send, or raise EmailSendError whatever the configured backend throws (SMTP, a bug, a timeout)."""
    try:
        message.send(fail_silently=False)
    except EmailSendError:
        raise
    except Exception as err:                                                     # noqa: BLE001 - any backend failure
        log.warning("PIN e-mail could not be sent: %r", err)
        raise EmailSendError("Pengiriman email gagal.") from None


def send_pin_email(employee, phone, actor):
    if not employee.is_active:
        raise PinEmailError("Karyawan sudah keluar; PIN tidak bisa dikirim.")
    if not (employee.email or "").strip():
        raise PinEmailError("Isi dulu email karyawan ini di data karyawan, lalu simpan.")
    if not email_ready():
        raise PinEmailError("Pengiriman email belum diatur di server. Hubungi admin SeeGaji.", status=503)
    now = timezone.now()
    valid = timedelta(hours=PIN_EMAIL_HOURS)
    if employee.pin_expires_at and employee.pin_expires_at - valid > now - timedelta(seconds=RESEND_GAP_SECONDS):
        raise PinEmailError("PIN baru saja dikirim. Tunggu 1 menit sebelum mengirim lagi.", status=429)

    expires_at = now + valid
    try:
        with transaction.atomic():
            locked = Employee.objects.select_for_update().get(pk=employee.pk)      # one send at a time per person
            if locked.pin_expires_at and locked.pin_expires_at - valid > now - timedelta(seconds=RESEND_GAP_SECONDS):
                raise PinEmailError("PIN baru saja dikirim. Tunggu 1 menit sebelum mengirim lagi.", status=429)
            pin = enable_login(locked, phone or locked.login_phone or locked.phone, expires_at=expires_at)
            locked.refresh_from_db()
            masked = mask_email(locked.email)
            record_audit(organization=locked.organization, actor=actor, action="employee.pin_email", target=locked,
                         summary=f"{locked.full_name}: PIN baru dikirim ke email {masked} (berlaku {PIN_EMAIL_HOURS} jam)",
                         after={"email": masked, "login_phone": locked.login_phone,
                                "expires_at": expires_at.isoformat()})
            _deliver(_message(locked, pin, expires_at))                         # raises -> everything above rolls back
    except ValueError as err:                                                    # bad phone, phone taken (enable_login)
        raise PinEmailError(str(err)) from None
    except EmailSendError as err:
        raise PinEmailError(f"Email gagal dikirim, PIN lama masih berlaku. {err}", status=502) from None
    return {"email": masked, "expires_at": expires_at}
