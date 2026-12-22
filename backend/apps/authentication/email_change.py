# =============================================================================
# === backend/apps/authentication/email_change.py ===
# =============================================================================
"""
G37-2 (21 Des 2026) — changing an office user's login e-mail safely (Pengguna v2, part 2).

The rule: a login e-mail only changes after the NEW address proves it is real and reachable. Whoever starts it (the
person in Akun saya, or an Owner / Admin in Pengguna), SeeGaji sends a one-time link to the new address; the e-mail
changes when that link is confirmed. Until then the old e-mail keeps working, so a typo never locks anybody out.

  Akun saya (the person themself, with their own password):
    GET    /api/auth/email/                     {email, pending: {new_email, expires_at} | null}
    POST   /api/auth/email/  {new_email, password}   sends the link to the new address
    DELETE /api/auth/email/                     cancels the pending change
  Pengguna (organizations/members.py):
    PATCH  ... {action: "change_email", email}  someone with a password: the same link to the new address
                                                someone still invited (no password yet): the e-mail is corrected
                                                at once and a fresh invitation goes to the new address
    PATCH  ... {action: "cancel_email"}
  The confirmation page (public, the token is the key; GET only reads, so mail scanners opening links change nothing):
    GET    /api/auth/email/confirm/?t=<token>   whose e-mail becomes what
    POST   /api/auth/email/confirm/ {t}         done: the new e-mail is the login, every device signs out, and the
                                                OLD address gets a notice ("bukan Anda? hubungi ...")

All or nothing, as the invitation and the PIN e-mail: if the provider refuses the link, nothing is saved. An address
another account already uses is refused at the request and again at the confirmation. The audit log records the
request and the change (old -> new address); never the token. Office users only: a worker logs in with No. HP + PIN.
"""
from datetime import timedelta
from html import escape

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.core.email_backends import EmailSendError

from . import links as L
from .models import AccountLink, CustomUser
from .passwords import sign_out_everywhere

EMAIL = AccountLink.Purpose.EMAIL
DEAD = ("Tautan ini sudah tidak berlaku (sudah dipakai, sudah lewat 72 jam, dibatalkan, atau sudah diganti dengan "
        "yang baru). Email login Anda belum berubah. Minta lagi dari Akun saya, atau dari Pemilik / Admin perusahaan.")
TAKEN = "Email ini sudah dipakai akun lain. Pakai email lain."


def clean_email(raw):
    """-> (lower-case address, None) or (None, the problem in plain words)."""
    email = (raw or "").strip().lower()
    if not email:
        return None, "Isi email baru."
    if len(email) > 254:
        return None, "Email terlalu panjang."
    try:
        validate_email(email)
    except ValidationError:
        return None, "Email belum benar."
    return email, None


def address_problem(user, email):
    """Why `user` cannot move to `email`, or None."""
    if email == (user.email or "").lower():
        return "Itu sudah email login saat ini."
    if CustomUser.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
        return TAKEN
    return None


def org_of(user):
    m = user.memberships.filter(is_active=True).select_related("organization").order_by("id").first()
    return m.organization if m else None


def pending(user):
    link = L.open_link(user, EMAIL)
    return {"new_email": link.new_email, "expires_at": link.expires_at.isoformat()} if link else None


def confirm_url(raw):
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/email-baru?t={raw}"


def _mail(subject, to, lines, html):
    msg = EmailMultiAlternatives(subject=subject, body="\n".join(lines), from_email=settings.DEFAULT_FROM_EMAIL, to=[to])
    msg.attach_alternative(html, "text/html")
    return msg


_WRAP = '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1d2b36;max-width:520px">'
_FOOT = '<p style="color:#5b6b78;font-size:13px">Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.</p></div>'


def _confirm_message(user, new_email, by, raw, expires_at, org_name):
    from apps.employees.pin_email import _when
    e, url = escape, confirm_url(raw)
    self_made = by is not None and by.pk == user.pk
    who = "Anda" if self_made else (getattr(by, "full_name", "") or "Pemilik / Admin perusahaan").strip()
    where = f" ({org_name})" if org_name else ""
    lines = [
        f"Halo {user.full_name},",
        "",
        f"{who} meminta email login SeeGaji{where} diganti ke alamat ini: {new_email}.",
        "",
        "Konfirmasi di tautan ini:",
        url,
        "",
        f"Tautan ini hanya sekali pakai dan berlaku sampai {_when(expires_at)}. Sebelum dikonfirmasi, "
        f"login tetap dengan email lama.",
        "",
        "Tidak merasa meminta? Abaikan email ini; tanpa konfirmasi tidak ada yang berubah.",
        "",
        "Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.",
    ]
    html = f"""{_WRAP}
<p>Halo {e(user.full_name)},</p>
<p>{e(who)} meminta email login SeeGaji{e(where)} diganti ke alamat ini: <b>{e(new_email)}</b>.</p>
<p style="margin:18px 0"><a href="{e(url)}" style="background:#013D5A;color:#ffffff;text-decoration:none;padding:11px 18px;border-radius:8px;font-weight:700">Konfirmasi email baru</a></p>
<p>Tautan ini hanya sekali pakai dan berlaku sampai <b>{e(_when(expires_at))}</b>. Sebelum dikonfirmasi, login tetap dengan email lama.</p>
<p style="color:#5b6b78;font-size:13px">Tombol tidak bisa ditekan? Salin alamat ini ke browser:<br>{e(url)}</p>
<p>Tidak merasa meminta? Abaikan email ini; tanpa konfirmasi tidak ada yang berubah.</p>
{_FOOT}"""
    return _mail("Konfirmasi email baru SeeGaji", new_email, lines, html)


def _notice_message(user, old_email, new_email, when, org_name):
    from apps.employees.pin_email import _when, mask_email
    e, masked = escape, mask_email(new_email)
    where = f" ({org_name})" if org_name else ""
    lines = [
        f"Halo {user.full_name},",
        "",
        f"Email login SeeGaji Anda{where} sudah diganti dari {old_email} ke {masked} pada {_when(when)}.",
        "Mulai sekarang login dengan email yang baru.",
        "",
        "Bukan Anda? Segera hubungi Pemilik atau Admin perusahaan Anda.",
        "",
        "Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.",
    ]
    html = f"""{_WRAP}
<p>Halo {e(user.full_name)},</p>
<p>Email login SeeGaji Anda{e(where)} sudah diganti dari <b>{e(old_email)}</b> ke <b>{e(masked)}</b> pada {e(_when(when))}.
Mulai sekarang login dengan email yang baru.</p>
<p><b>Bukan Anda?</b> Segera hubungi Pemilik atau Admin perusahaan Anda.</p>
{_FOOT}"""
    return _mail("Email login SeeGaji Anda sudah diganti", old_email, lines, html)


def request_change(user, new_email, by, organization):
    """Send the confirmation link to `new_email`; raise L.LinkError when not possible. -> {"new_email", "expires_at"}.
    `new_email` must already be clean (clean_email) and allowed (address_problem)."""
    from apps.employees.pin_email import _deliver, email_ready, mask_email
    if not email_ready():
        raise L.LinkError("Pengiriman email belum diatur di server. Hubungi admin SeeGaji.",
                          status.HTTP_503_SERVICE_UNAVAILABLE)
    last = AccountLink.objects.filter(user=user, purpose=EMAIL).order_by("-created_at").first()
    if last and last.new_email == new_email and last.created_at > timezone.now() - timedelta(seconds=L.RESEND_GAP_SECONDS):
        raise L.LinkError("Email konfirmasi baru saja dikirim ke alamat itu. Tunggu 1 menit sebelum mengirim lagi.",
                          status.HTTP_429_TOO_MANY_REQUESTS)
    try:
        with transaction.atomic():
            raw = L.make(user, EMAIL, organization, by, new_email=new_email)      # voids an older pending change
            expires_at = timezone.now() + timedelta(hours=L.LINK_HOURS)
            if organization is not None:
                own = by is not None and by.pk == user.pk
                record_audit(organization=organization, actor=by, action="user.email_request", target=user,
                             summary=(f"{user.full_name} meminta ganti email login ke {mask_email(new_email)}" if own else
                                      f"Ganti email {user.full_name}: konfirmasi dikirim ke {mask_email(new_email)}"),
                             after={"new_email": mask_email(new_email), "expires_at": expires_at.isoformat()})
            _deliver(_confirm_message(user, new_email, by, raw, expires_at,
                                      organization.name if organization else ""))   # raises -> all rolls back
    except EmailSendError as err:
        raise L.LinkError(f"Email konfirmasi gagal dikirim, tidak ada yang berubah. {err}",
                          status.HTTP_502_BAD_GATEWAY) from None
    return {"new_email": new_email, "expires_at": expires_at}


def cancel(user, by, organization):
    """-> True when a pending change was cancelled."""
    link = L.open_link(user, EMAIL)
    if link is None:
        return False
    AccountLink.objects.filter(pk=link.pk).update(voided_at=timezone.now())
    if organization is not None:
        record_audit(organization=organization, actor=by, action="user.email_cancel", target=user,
                     summary=f"Ganti email {user.full_name} dibatalkan")
    return True


def _link_or_none(raw):
    link = L.find(raw, EMAIL)
    if link is None or not link.user.is_active or link.user.role == CustomUser.Role.EMPLOYEE or not link.new_email:
        return None
    return link


# ── Akun saya ──────────────────────────────────────────────────────────────────────────────────────────────────
class MyEmailView(APIView):
    permission_classes = [IsAuthenticated]

    def _refused(self, request):
        if request.user.role == CustomUser.Role.EMPLOYEE:
            return Response({"success": False, "message": "Karyawan login dengan No. HP dan PIN, tanpa email."},
                            status=status.HTTP_403_FORBIDDEN)
        return None

    def get(self, request):
        refused = self._refused(request)
        if refused:
            return refused
        return Response({"success": True, "email": request.user.email, "pending": pending(request.user)})

    def post(self, request):
        refused = self._refused(request)
        if refused:
            return refused
        user = request.user
        if not user.check_password(request.data.get("password") or ""):
            return Response({"success": False, "errors": {"password": ["Password salah."]}},
                            status=status.HTTP_400_BAD_REQUEST)
        email, problem = clean_email(request.data.get("new_email"))
        problem = problem or address_problem(user, email)
        if problem:
            return Response({"success": False, "errors": {"new_email": [problem]}}, status=status.HTTP_400_BAD_REQUEST)
        try:
            sent = request_change(user, email, user, org_of(user))
        except L.LinkError as err:
            return Response({"success": False, "message": err.message}, status=err.status)
        return Response({"success": True, "email": user.email,
                         "pending": {"new_email": sent["new_email"], "expires_at": sent["expires_at"].isoformat()}})

    def delete(self, request):
        refused = self._refused(request)
        if refused:
            return refused
        cancel(request.user, request.user, org_of(request.user))
        return Response({"success": True, "email": request.user.email, "pending": None})


# ── the confirmation page /email-baru ─────────────────────────────────────────────────────────────────────────
class EmailConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        link = _link_or_none(request.query_params.get("t"))
        if link is None:
            return Response({"success": False, "message": DEAD}, status=status.HTTP_400_BAD_REQUEST)
        from apps.employees.pin_email import mask_email
        return Response({"success": True, "full_name": link.user.full_name, "old_email": mask_email(link.user.email),
                         "new_email": link.new_email,
                         "organization": link.organization.name if link.organization else "",
                         "expires_at": link.expires_at.isoformat()})

    def post(self, request):
        from apps.employees.pin_email import _deliver
        with transaction.atomic():
            link = _link_or_none(request.data.get("t"))
            if link is None:
                return Response({"success": False, "message": DEAD}, status=status.HTTP_400_BAD_REQUEST)
            # G37-2b: lock the link row only (Postgres refuses FOR UPDATE across the nullable organization join);
            # the user row is locked on its own just below
            link = AccountLink.objects.select_for_update().get(pk=link.pk)
            if link.used_at or link.voided_at:                                        # two clicks: one wins
                return Response({"success": False, "message": DEAD}, status=status.HTTP_400_BAD_REQUEST)
            user = CustomUser.objects.select_for_update().get(pk=link.user_id)
            new = link.new_email
            if CustomUser.objects.filter(email__iexact=new).exclude(pk=user.pk).exists():
                return Response({"success": False, "message": TAKEN + " Email login Anda belum berubah."},
                                status=status.HTTP_400_BAD_REQUEST)
            old, now = user.email, timezone.now()
            user.email = new
            user.save(update_fields=["email"])
            link.used_at = now
            link.save(update_fields=["used_at"])
            L.void_all(user, EMAIL)                                                   # any other pending change
            sign_out_everywhere(user)                                                 # log in again with the new one
            org = link.organization or org_of(user)
            if org is not None:
                record_audit(organization=org, actor=user, action="user.email_change", target=user,
                             summary=f"Email login {user.full_name} diganti: {old} → {new}",
                             before={"email": old}, after={"email": new})
        try:                                                                          # best effort: the change stands
            _deliver(_notice_message(user, old, new, now, org.name if org else ""))
        except EmailSendError:
            pass
        return Response({"success": True, "email": new})
