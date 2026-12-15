# =============================================================================
# === backend/apps/core/email_backends.py ===
# =============================================================================
"""
G31-1 (11 Des 2026): Django e-mail through Resend's HTTPS API.

Why HTTPS and not SMTP: DigitalOcean blocks outgoing SMTP ports (25/465/587) on many droplets, so an SMTP
setup can work on a laptop and fail on the server. HTTPS (443) always goes out. Python's own urllib, so
nothing new to install.

Any Django code sends mail the normal way (django.core.mail.EmailMultiAlternatives / send_mail); this backend
is chosen in settings when RESEND_API_KEY is set. Without a key: the console backend (local) and, in tests,
Django's in-memory backend, so tests never send real mail.

A failure raises EmailSendError (unless fail_silently) with a short, readable reason, so a caller can keep
its database change from happening when the mail did not go out.
"""
import json
import logging
import socket
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger(__name__)

API_URL = "https://api.resend.com/emails"


class EmailSendError(Exception):
    """The provider did not accept the message. str(err) is safe to show to HR (no keys, no message body)."""


class ResendBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, api_key=None, timeout=None, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = api_key or getattr(settings, "RESEND_API_KEY", "")
        self.timeout = timeout or getattr(settings, "EMAIL_TIMEOUT", None) or 15

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or []:
            try:
                self._send(message)
                sent += 1
            except EmailSendError:
                if not self.fail_silently:
                    raise
        return sent

    @staticmethod
    def payload(message):
        """The JSON Resend expects. Attachments are not used by SeeGaji yet: refused rather than dropped."""
        if message.attachments:
            raise EmailSendError("Lampiran belum didukung.")
        body = {"from": message.from_email, "to": list(message.to), "subject": message.subject, "text": message.body}
        if message.cc:
            body["cc"] = list(message.cc)
        if message.bcc:
            body["bcc"] = list(message.bcc)
        if message.reply_to:
            body["reply_to"] = list(message.reply_to)
        for content, mimetype in getattr(message, "alternatives", None) or []:
            if mimetype == "text/html":
                body["html"] = content
        if message.extra_headers:
            body["headers"] = {str(k): str(v) for k, v in message.extra_headers.items()}
        return body

    def _send(self, message):
        if not self.api_key:
            raise EmailSendError("Pengiriman email belum diatur di server (RESEND_API_KEY kosong).")
        request = urllib.request.Request(
            API_URL, data=json.dumps(self.payload(message)).encode("utf-8"), method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                     "Accept": "application/json", "User-Agent": "SeeGaji/1.0 (+https://seegaji.com)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                answer = json.loads(response.read() or b"{}")
                message.extra_headers = {**(message.extra_headers or {}), "X-Resend-Id": str(answer.get("id", ""))}
                return answer.get("id")
        except urllib.error.HTTPError as err:
            reason = _reason(err)
            log.warning("Resend refused an e-mail (%s): %s", err.code, reason)
            raise EmailSendError(f"Server email menolak ({err.code}): {reason}") from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as err:
            log.warning("Resend could not be reached: %s", err)
            raise EmailSendError("Server email tidak bisa dihubungi. Coba lagi sebentar lagi.") from None


def _reason(err):
    """Resend answers {"statusCode": 403, "name": "...", "message": "..."}; keep only the message, short."""
    try:
        data = json.loads(err.read() or b"{}")
        text = data.get("message") or data.get("name") or ""
    except (ValueError, OSError):
        text = ""
    return (text or err.reason or "tanpa keterangan")[:200]
