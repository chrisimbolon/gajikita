# =============================================================================
# === backend/apps/authentication/links.py ===
# =============================================================================
"""
G37-1 (21 Des 2026) — one-time links for office users, sent by e-mail (Pengguna v2).

  make(user, purpose, organization, by, new_email="")  -> the raw token (only the SHA-256 is stored)
  find(raw, purpose)                                   -> the open AccountLink, or None
  open_link(user, purpose)                             -> the newest open link of that kind, or None
  send_invite(membership, by)                          -> {"email": masked, "expires_at": datetime}

  GET  /api/auth/invite/?t=<token>             who is invited where (for the page /undangan), or why not
  POST /api/auth/invite/ {t, password}         sets the person's own password; the link is used up

The rules of an invitation:
  - a new office user is created without any password (nobody can log in as them) and receives a link valid
    LINK_HOURS; with it they choose their own password. Nobody else ever sees it, and a working login proves the
    e-mail address is right (Anthony's account was made with a wrong one);
  - ALL OR NOTHING, as with the worker's PIN e-mail (G31-1): if the e-mail provider refuses, nothing is saved;
  - a new link voids the older ones; a used, voided or expired link, a switched-off person or a cancelled
    membership is refused with the same calm sentence;
  - the audit log records who invited whom, to which (masked) address; never the token.

G37-2: the same links confirm a new login e-mail (purpose "email"); see email_change.py.
"""
import hashlib
import secrets
from datetime import timedelta
from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.core.email_backends import EmailSendError

from .models import AccountLink
from .passwords import password_problems, set_password

LINK_HOURS = 72
RESEND_GAP_SECONDS = 60
DEAD = ("Tautan ini sudah tidak berlaku (sudah dipakai, sudah lewat 72 jam, atau sudah diganti dengan yang baru). "
        "Minta Pemilik atau Admin perusahaan Anda mengirim undangan baru.")
ROLE_LABELS = {"owner": "Pemilik", "admin": "Admin", "hr": "HR", "staff": "Staf HR"}          # G38-1


class LinkError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status = status_code


def _hash(raw):
    return hashlib.sha256((raw or "").encode()).hexdigest()


def _open(qs):
    return qs.filter(used_at__isnull=True, voided_at__isnull=True, expires_at__gt=timezone.now())


def make(user, purpose, organization, by, new_email=""):
    now = timezone.now()
    _open(AccountLink.objects.filter(user=user, purpose=purpose)).update(voided_at=now)
    raw = secrets.token_urlsafe(32)
    AccountLink.objects.create(user=user, organization=organization, purpose=purpose, token_hash=_hash(raw),
                               new_email=new_email, created_by=by if getattr(by, "is_authenticated", False) else None,
                               expires_at=now + timedelta(hours=LINK_HOURS))
    return raw


def find(raw, purpose):
    if not raw or len(raw) > 200:
        return None
    return _open(AccountLink.objects.filter(token_hash=_hash(raw), purpose=purpose)) \
        .select_related("user", "organization").first()


def open_link(user, purpose):
    return _open(AccountLink.objects.filter(user=user, purpose=purpose)).order_by("-created_at").first()


def void_all(user, purpose=None):
    """Every open link of this person stops working (G37-2: or only those of one kind)."""
    qs = AccountLink.objects.filter(user=user)
    if purpose:
        qs = qs.filter(purpose=purpose)
    _open(qs).update(voided_at=timezone.now())


def invite_url(raw):
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/undangan?t={raw}"


def _invite_message(membership, by, raw, expires_at):
    from apps.employees.pin_email import _when
    user, org = membership.user, membership.organization.name
    role = ROLE_LABELS.get(membership.role, membership.role)
    who = (getattr(by, "full_name", "") or "Pemilik perusahaan").strip()
    url = invite_url(raw)
    lines = [
        f"Halo {user.full_name},",
        "",
        f"{who} mengundang Anda membuka SeeGaji untuk {org} sebagai {role}.",
        "",
        "Buat password Anda di tautan ini:",
        url,
        "",
        f"Tautan ini hanya sekali pakai dan berlaku sampai {_when(expires_at)}.",
        f"Setelah itu Anda login di {settings.FRONTEND_BASE_URL.rstrip('/')}/login dengan email {user.email}.",
        "",
        f"Tidak merasa diundang? Abaikan email ini; tanpa tautan ini tidak ada yang bisa login dengan email Anda.",
        "",
        "Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.",
    ]
    e = escape
    html = f"""<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1d2b36;max-width:520px">
<p>Halo {e(user.full_name)},</p>
<p>{e(who)} mengundang Anda membuka SeeGaji untuk <b>{e(org)}</b> sebagai <b>{e(role)}</b>.</p>
<p style="margin:18px 0"><a href="{e(url)}" style="background:#013D5A;color:#ffffff;text-decoration:none;padding:11px 18px;border-radius:8px;font-weight:700">Buat password saya</a></p>
<p>Tautan ini hanya sekali pakai dan berlaku sampai <b>{e(_when(expires_at))}</b>. Setelah itu Anda login dengan email <b>{e(user.email)}</b>.</p>
<p style="color:#5b6b78;font-size:13px">Tombol tidak bisa ditekan? Salin alamat ini ke browser:<br>{e(url)}</p>
<p>Tidak merasa diundang? Abaikan email ini; tanpa tautan ini tidak ada yang bisa login dengan email Anda.</p>
<p style="color:#5b6b78;font-size:13px">Email ini dikirim otomatis oleh SeeGaji; mohon tidak dibalas.</p>
</div>"""
    msg = EmailMultiAlternatives(subject=f"Undangan SeeGaji – {org}", body="\n".join(lines),
                                 from_email=settings.DEFAULT_FROM_EMAIL, to=[user.email])
    msg.attach_alternative(html, "text/html")
    return msg


def send_invite(membership, by, gap=True):
    """Make a fresh link and e-mail it; raise LinkError when not possible. Call inside the caller's atomic block
    when the person is created in the same request, so a refused e-mail also undoes the new person.
    gap=False (G37-2): the address was just corrected, so the one-minute wait (one inbox, not spammed) does not apply."""
    from apps.employees.pin_email import _deliver, email_ready, mask_email
    user = membership.user
    if user.has_usable_password():
        raise LinkError(f"{user.full_name} sudah membuat password sendiri. Lupa password? Pakai Reset password.")
    if not email_ready():
        raise LinkError("Pengiriman email belum diatur di server. Hubungi admin SeeGaji.", status.HTTP_503_SERVICE_UNAVAILABLE)
    last = AccountLink.objects.filter(user=user, purpose=AccountLink.Purpose.INVITE).order_by("-created_at").first()
    if gap and last and last.created_at > timezone.now() - timedelta(seconds=RESEND_GAP_SECONDS):
        raise LinkError("Undangan baru saja dikirim. Tunggu 1 menit sebelum mengirim lagi.", status.HTTP_429_TOO_MANY_REQUESTS)
    try:
        with transaction.atomic():
            raw = make(user, AccountLink.Purpose.INVITE, membership.organization, by)
            expires_at = timezone.now() + timedelta(hours=LINK_HOURS)
            masked = mask_email(user.email)
            record_audit(organization=membership.organization, actor=by, action="user.invite", target=membership,
                         summary=f"Undangan untuk {user.full_name} dikirim ke {masked} (berlaku {LINK_HOURS} jam)",
                         after={"email": masked, "expires_at": expires_at.isoformat()})
            _deliver(_invite_message(membership, by, raw, expires_at))     # raises -> the link and the log roll back
    except EmailSendError as err:
        raise LinkError(f"Email undangan gagal dikirim, tidak ada yang disimpan. {err}", status.HTTP_502_BAD_GATEWAY) from None
    return {"email": masked, "expires_at": expires_at}


def _invite_or_none(raw):
    link = find(raw, AccountLink.Purpose.INVITE)
    if link is None or not link.user.is_active or link.user.has_usable_password():
        return None, None
    m = link.user.memberships.filter(organization=link.organization, is_active=True).first()
    return (link, m) if m else (None, None)


class InviteView(APIView):
    """Public: the page /undangan. No login (the person has no password yet); the token is the key."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        link, m = _invite_or_none(request.query_params.get("t"))
        if link is None:
            return Response({"success": False, "message": DEAD}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"success": True, "full_name": link.user.full_name, "email": link.user.email,
                         "organization": link.organization.name, "role_label": ROLE_LABELS.get(m.role, m.role),
                         "expires_at": link.expires_at.isoformat()})

    def post(self, request):
        with transaction.atomic():
            link, m = _invite_or_none(request.data.get("t"))
            if link is None:
                return Response({"success": False, "message": DEAD}, status=status.HTTP_400_BAD_REQUEST)
            link = AccountLink.objects.select_for_update().get(pk=link.pk)            # two clicks: one wins
            if link.used_at:
                return Response({"success": False, "message": DEAD}, status=status.HTTP_400_BAD_REQUEST)
            user, new = link.user, request.data.get("password") or ""
            problems = password_problems(user, new)
            if problems:
                return Response({"success": False, "errors": {"password": problems}}, status=status.HTTP_400_BAD_REQUEST)
            set_password(user, new, temporary=False)
            link.used_at = timezone.now()
            link.save(update_fields=["used_at"])
            void_all(user)
            record_audit(organization=link.organization, actor=user, action="user.invite_accept", target=m,
                         summary=f"{user.full_name} menerima undangan dan membuat password sendiri")
        return Response({"success": True, "email": user.email})
