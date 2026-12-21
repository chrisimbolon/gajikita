"""
G31-1 (11 Des 2026) — "Kirim PIN ke email": a new temporary PIN to the karyawan's own e-mail.

  - the PIN travels only in the e-mail (not in the answer to HR, not in the audit log) and it works;
  - all or nothing: when sending fails, the old PIN still works and nothing is recorded;
  - an e-mailed PIN stops working after 72 hours unless the worker set his own; a PIN handed over in person
    and the worker's own PIN never expire;
  - the guards: no e-mail, resigned, another company, twice within a minute, server without e-mail;
  - the Resend backend: the JSON it sends, and readable errors.
"""
import json
import re
import urllib.error
from datetime import date, timedelta
from io import BytesIO
from unittest import mock

from django.core import mail
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.core.email_backends import EmailSendError, ResendBackend
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.tests.test_hr_api import EMP, HrTestCase
from apps.employees.worker_login import EXPIRED, change_pin, enable_login

LOGIN = "/api/worker/login/"


class PinEmailTests(HrTestCase):
    def setUp(self):
        super().setUp()
        self.emp = Employee.objects.create(organization=self.org, employee_no="DK03", full_name="Feny Saputra",
                                           join_date=date(2026, 1, 5), email="feny@example.com")
        self.url = f"{EMP}{self.emp.id}/login/email/"

    def _send(self, phone="0812 7777 1234"):
        return self.client.post(self.url, {"phone": phone}, format="json")

    def _login(self, pin, phone="081277771234"):
        self.client.force_authenticate(None)
        resp = self.client.post(LOGIN, {"phone": phone, "pin": pin}, format="json")
        self.client.force_authenticate(self.hr)
        return resp

    @staticmethod
    def _pin_in(message):
        return re.search(r"PIN\s+:\s+(\d{6})", message.body).group(1)

    def test_the_pin_goes_only_by_email_and_works(self):
        resp = self._send()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertNotIn("pin", resp.data)
        self.assertEqual(resp.data["email"], "f•••@example.com")
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["feny@example.com"])
        self.assertIn("PT Bangun Wira Indah", msg.subject)
        self.assertIn("081277771234", msg.body)
        self.assertIn("/karyawan", msg.body)                                         # G36-7
        pin = self._pin_in(msg)
        self.assertIn(pin, msg.alternatives[0][0])                                   # the HTML part too
        self.emp.refresh_from_db()
        self.assertTrue(self.emp.must_change_pin)
        left = self.emp.pin_expires_at - timezone.now()
        self.assertTrue(timedelta(hours=71, minutes=59) < left <= timedelta(hours=72), left)
        self.assertEqual(self._login(pin).status_code, 200)
        entry = AuditEntry.objects.get(action="employee.pin_email")
        self.assertIn("f•••@example.com", entry.summary)
        self.assertNotIn(pin, json.dumps(entry.data) + entry.summary)                # never the PIN

    def test_a_failed_send_changes_nothing(self):
        old = enable_login(self.emp, "081277771234")
        for failure in (EmailSendError("domain not verified"), RuntimeError("boom")):
            with mock.patch("django.core.mail.EmailMessage.send", side_effect=failure):
                resp = self._send()
            self.assertEqual(resp.status_code, 502, resp.data)
            self.assertIn("PIN lama masih berlaku", resp.data["message"])
            self.emp.refresh_from_db()
            self.assertIsNone(self.emp.pin_expires_at)
            self.assertEqual(self._login(old).status_code, 200)
        self.assertFalse(AuditEntry.objects.filter(action="employee.pin_email").exists())

    def test_an_emailed_pin_expires_but_the_workers_own_does_not(self):
        self._send()
        pin = self._pin_in(mail.outbox[0])
        Employee.objects.filter(pk=self.emp.pk).update(pin_expires_at=timezone.now() - timedelta(minutes=1))
        resp = self._login(pin)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["message"], EXPIRED)
        self.emp.refresh_from_db()
        change_pin(self.emp, pin, "482913")                                           # his own PIN: no expiry
        self.emp.refresh_from_db()
        self.assertIsNone(self.emp.pin_expires_at)
        self.assertEqual(self._login("482913").status_code, 200)

    def test_a_wrong_pin_never_hears_about_expiry(self):
        self._send()
        Employee.objects.filter(pk=self.emp.pk).update(pin_expires_at=timezone.now() - timedelta(minutes=1))
        resp = self._login("482913")
        self.assertTrue(resp.data["message"].startswith("No. HP atau PIN salah."), resp.data)

    def test_a_pin_handed_over_in_person_clears_the_expiry(self):
        self._send()
        resp = self.client.post(f"{EMP}{self.emp.id}/login/", {"phone": "081277771234"}, format="json")
        self.emp.refresh_from_db()
        self.assertIsNone(self.emp.pin_expires_at)
        self.assertEqual(self._login(resp.data["pin"]).status_code, 200)

    def test_the_guards(self):
        self.assertEqual(self._send().status_code, 200)
        again = self._send()
        self.assertEqual(again.status_code, 429, again.data)                         # twice within a minute
        Employee.objects.filter(pk=self.emp.pk).update(email="")
        self.assertEqual(self._send().status_code, 400)                               # no e-mail
        Employee.objects.filter(pk=self.emp.pk).update(email="feny@example.com", status="resigned")
        self.assertEqual(self._send().status_code, 400)                               # left
        other = Employee.objects.create(organization=self.other, employee_no="X1", full_name="Lain",
                                        join_date=date(2026, 1, 5), email="x@example.com")
        self.assertEqual(self.client.post(f"{EMP}{other.id}/login/email/", {}, format="json").status_code, 404)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(RESEND_API_KEY="", DEBUG=False, EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_a_server_without_email_says_so(self):
        resp = self._send()
        self.assertEqual(resp.status_code, 503, resp.data)
        self.emp.refresh_from_db()
        self.assertFalse(self.emp.user_id)

    def test_the_email_field(self):
        resp = self.client.patch(f"{EMP}{self.emp.id}/", {"email": " Feny.Saputra@Gmail.com "}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["employee"]["email"], "feny.saputra@gmail.com")
        bad = self.client.patch(f"{EMP}{self.emp.id}/", {"email": "w-1@pekerja.gajikita.id"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.patch(f"{EMP}{self.emp.id}/", {"email": ""}, format="json").status_code, 200)


@override_settings(RESEND_API_KEY="")
class ResendBackendTests(SimpleTestCase):
    def _message(self):
        from django.core.mail import EmailMultiAlternatives
        msg = EmailMultiAlternatives("Halo", "teks", "SeeGaji <noreply@mail.seegaji.com>", ["a@example.com"],
                                     reply_to=["hr@example.com"])
        msg.attach_alternative("<p>teks</p>", "text/html")
        return msg

    def test_the_json_it_sends(self):
        body = ResendBackend.payload(self._message())
        self.assertEqual(body, {"from": "SeeGaji <noreply@mail.seegaji.com>", "to": ["a@example.com"], "subject": "Halo",
                                "text": "teks", "reply_to": ["hr@example.com"], "html": "<p>teks</p>"})

    def test_success_and_readable_errors(self):
        backend = ResendBackend(api_key="re_test")
        ok = mock.MagicMock()
        ok.__enter__.return_value.read.return_value = b'{"id": "abc"}'
        with mock.patch("urllib.request.urlopen", return_value=ok) as call:
            self.assertEqual(backend.send_messages([self._message()]), 1)
        request = call.call_args[0][0]
        self.assertEqual(request.get_header("Authorization"), "Bearer re_test")
        self.assertEqual(json.loads(request.data)["to"], ["a@example.com"])

        refused = urllib.error.HTTPError("https://api.resend.com/emails", 403, "Forbidden", {},
                                         BytesIO(b'{"statusCode":403,"message":"The mail.seegaji.com domain is not verified."}'))
        with mock.patch("urllib.request.urlopen", side_effect=refused):
            with self.assertRaisesMessage(EmailSendError, "domain is not verified"):
                backend.send_messages([self._message()])
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaisesMessage(EmailSendError, "tidak bisa dihubungi"):
                backend.send_messages([self._message()])
            self.assertEqual(ResendBackend(api_key="re_test", fail_silently=True).send_messages([self._message()]), 0)
        with self.assertRaisesMessage(EmailSendError, "RESEND_API_KEY"):
            ResendBackend(api_key="").send_messages([self._message()])
