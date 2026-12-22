"""
G37-2 (21 Des 2026) — changing a login e-mail safely: from Akun saya (with one's own password) and from Pengguna
(an Owner / Admin). The e-mail changes only when the NEW address confirms a one-time link; the old address gets a
notice. A still-invited person's address is corrected at once with a fresh invitation. Made-up company and people
(test_g22_1's PT Contoh Beton).
"""
import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.utils import timezone
from rest_framework import status

from apps.authentication.models import AccountLink, CustomUser
from apps.core.email_backends import EmailSendError
from apps.core.models import AuditEntry
from apps.organizations.tests import test_g22_1 as base
from apps.organizations.tests import test_g37_1 as g37

MY_EMAIL = "/api/auth/email/"
CONFIRM = "/api/auth/email/confirm/"
OWNER = base.OWNER
NEW = "budi.baru@contoh.id"


class EmailChangeTests(g37.InviteTests):
    def ask(self, new_email=NEW, password=OWNER["password"], expect=status.HTTP_200_OK):
        r = self.client.post(MY_EMAIL, {"new_email": new_email, "password": password}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def link(self, n=-1):
        return re.search(r"/email-baru\?t=([\w-]+)", mail.outbox[n].body).group(1)

    def confirm(self, token, expect=status.HTTP_200_OK):
        self.client.credentials()
        r = self.client.post(CONFIRM, {"t": token}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def row(self, member_id):
        return [x for x in self.client.get(base.MEMBERS).data["members"] if x["id"] == member_id][0]

    # ── Akun saya ──
    def test_my_own_email_changes_only_after_the_new_address_confirms(self):
        session = self.login(OWNER["email"], OWNER["password"])
        self.assertIn("password", self.ask(password="salah", expect=status.HTTP_400_BAD_REQUEST)["errors"])
        self.assertIn("belum benar", self.ask("bukan-email", expect=status.HTTP_400_BAD_REQUEST)["errors"]["new_email"][0])
        self.assertIn("sudah email login", self.ask(OWNER["email"].upper(), expect=status.HTTP_400_BAD_REQUEST)["errors"]["new_email"][0])
        self.add(email="sari@contoh.id")
        self.assertIn("sudah dipakai", self.ask("Sari@Contoh.id", expect=status.HTTP_400_BAD_REQUEST)["errors"]["new_email"][0])
        out = self.ask("  Budi.Baru@Contoh.ID ")
        self.assertEqual((out["email"], out["pending"]["new_email"]), (OWNER["email"], NEW))
        self.assertEqual(self.client.get(MY_EMAIL).data["pending"]["new_email"], NEW)
        self.assertEqual(mail.outbox[-1].to, [NEW])
        self.assertIn("Konfirmasi email baru", mail.outbox[-1].subject)
        token = self.link()
        self.assertNotIn(token, str(list(AuditEntry.objects.values_list("summary", "data"))))
        self.login(OWNER["email"], OWNER["password"])                              # nothing changed yet
        self.client.credentials()
        info = self.client.get(CONFIRM, {"t": token}).data                         # reading changes nothing
        self.assertEqual((info["new_email"], info["old_email"], info["organization"]), (NEW, "p•••@contoh.id", "PT Contoh Beton"))
        self.assertEqual(CustomUser.objects.get(full_name=OWNER["full_name"]).email, OWNER["email"])
        self.assertEqual(self.confirm(token)["email"], NEW)
        self.assertIn("tidak berlaku", self.confirm(token, expect=status.HTTP_400_BAD_REQUEST)["message"])  # once only
        self.login(OWNER["email"], OWNER["password"], expect=status.HTTP_401_UNAUTHORIZED)
        self.login(NEW, OWNER["password"])
        r = self.client.post("/api/auth/refresh/", {"refresh": session["refresh"]}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)             # every device signed out
        notice = mail.outbox[-1]
        self.assertEqual(notice.to, [OWNER["email"]])                               # the OLD address is told
        self.assertIn("b•••@contoh.id", notice.body)
        self.assertIn("Bukan Anda", notice.body)
        e = AuditEntry.objects.get(action="user.email_change")
        self.assertEqual((e.data["before"]["email"], e.data["after"]["email"]), (OWNER["email"], NEW))
        self.assertTrue(AuditEntry.objects.filter(action="user.email_request").exists())
        self.assertIsNone(self.client.get(MY_EMAIL).data["pending"])

    def test_cancel_a_newer_request_and_the_one_minute_wait(self):
        self.ask()
        first = self.link()
        self.assertEqual(self.ask(expect=status.HTTP_429_TOO_MANY_REQUESTS)["success"], False)   # same address, again
        self.ask("budi.lain@contoh.id")                                             # another address: fine
        self.confirm(first, expect=status.HTTP_400_BAD_REQUEST)                    # the newer one replaced it
        second = self.link()
        self.login(OWNER["email"], OWNER["password"])
        self.assertIsNone(self.client.delete(MY_EMAIL).data["pending"])
        self.confirm(second, expect=status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CustomUser.objects.filter(email=OWNER["email"]).count(), 1)

    def test_a_refused_email_changes_nothing(self):
        with mock.patch("apps.employees.pin_email._deliver", side_effect=EmailSendError("Ditolak.")):
            self.assertIn("tidak ada yang berubah", self.ask(expect=status.HTTP_502_BAD_GATEWAY)["message"])
        self.assertFalse(AccountLink.objects.exists())
        self.assertFalse(AuditEntry.objects.filter(action="user.email_request").exists())

    def test_taken_in_the_meantime(self):
        self.ask()
        token = self.link()
        self.add(email=NEW, name="Orang Lain")                                     # someone took it first
        self.assertIn("sudah dipakai", self.confirm(token, expect=status.HTTP_400_BAD_REQUEST)["message"])
        self.assertTrue(CustomUser.objects.filter(email=OWNER["email"]).exists())

    def test_a_worker_has_no_email_login(self):
        worker = CustomUser.objects.create_user(email="w1@pekerja.local", password="x-Pekerja-1",
                                                full_name="Pekerja", role=CustomUser.Role.EMPLOYEE)
        self.client.force_authenticate(worker)
        self.assertEqual(self.client.get(MY_EMAIL).status_code, status.HTTP_403_FORBIDDEN)

    # ── Pengguna ──
    def test_owner_changes_an_hr_users_email(self):
        sari = self.add()["member"]
        self.assertIn("sudah dipakai", self.act(sari["id"], "change_email", email=OWNER["email"],
                                                expect=status.HTTP_400_BAD_REQUEST)["message"])
        out = self.act(sari["id"], "change_email", email="sari.hr@gmail.com")
        self.assertEqual((out["member"]["user"]["email"], out["member"]["email_change"]["new_email"]),
                         ("sari@contoh.id", "sari.hr@gmail.com"))
        self.assertEqual(mail.outbox[-1].to, ["sari.hr@gmail.com"])
        self.assertIn("Budi Pemilik meminta", mail.outbox[-1].body)
        token = self.link()
        self.act(sari["id"], "reset_password")                                    # a reset keeps the pending change
        self.assertIsNotNone(self.row(sari["id"])["email_change"])
        self.act(sari["id"], "cancel_email")
        self.assertIsNone(self.row(sari["id"])["email_change"])
        self.confirm(token, expect=status.HTTP_400_BAD_REQUEST)
        self.login(OWNER["email"], OWNER["password"])
        self.older_email()
        self.act(sari["id"], "change_email", email="sari.hr@gmail.com")
        self.confirm(self.link())
        self.assertEqual(CustomUser.objects.get(full_name="Sari HR").email, "sari.hr@gmail.com")
        self.assertEqual(mail.outbox[-1].to, ["sari@contoh.id"])                    # the notice

    def older_email(self):
        AccountLink.objects.update(created_at=timezone.now() - timedelta(minutes=2))

    def test_a_wrong_invitation_address_is_corrected_with_a_new_invitation(self):
        m = self.invite(email="antony@salah.com", name="Anthony HR")["member"]
        old_token = self.token()
        out = self.act(m["id"], "change_email", email="anthony@benar.com")         # at once, no 1-minute wait
        self.assertEqual((out["member"]["user"]["email"], out["invite"]["email"]), ("anthony@benar.com", "a•••@benar.com"))
        self.assertEqual(mail.outbox[-1].to, ["anthony@benar.com"])
        self.accept(old_token, expect=status.HTTP_400_BAD_REQUEST)                 # the old invitation is dead
        self.accept(self.token())
        self.login("anthony@benar.com", "Rina-Kantor-2026")
        self.assertTrue(AuditEntry.objects.filter(action="user.email_fix").exists())

    def test_a_refused_invitation_keeps_the_old_address(self):
        m = self.invite(email="antony@salah.com", name="Anthony HR")["member"]
        with mock.patch("apps.employees.pin_email._deliver", side_effect=EmailSendError("Ditolak.")):
            self.act(m["id"], "change_email", email="anthony@benar.com", expect=status.HTTP_502_BAD_GATEWAY)
        self.assertTrue(CustomUser.objects.filter(email="antony@salah.com").exists())
        self.accept(self.token())                                                  # the first invitation still works

    def test_who_may_change_whose_email(self):
        me = [x for x in self.client.get(base.MEMBERS).data["members"] if x["is_me"]][0]
        self.assertIn("Akun saya", self.act(me["id"], "change_email", email="x@contoh.id",
                                            expect=status.HTTP_400_BAD_REQUEST)["message"])
        adm = self.add(email="andi@contoh.id", name="Andi Admin", role="admin")
        other = self.add(email="dewi@contoh.id", name="Dewi Admin", role="admin")["member"]
        self.login("andi@contoh.id", adm["temp_password"])
        self.client.post(base.PASSWORD, {"old_password": adm["temp_password"], "new_password": "Andi-Kantor-88"}, format="json")
        self.login("andi@contoh.id", "Andi-Kantor-88")
        self.act(other["id"], "change_email", email="dewi2@contoh.id", expect=status.HTTP_403_FORBIDDEN)
        self.act(me["id"], "change_email", email="x@contoh.id", expect=status.HTTP_403_FORBIDDEN)   # the owner


for _name in [n for n in dir(g37.InviteTests) if n.startswith("test_")]:
    if _name not in EmailChangeTests.__dict__:
        setattr(EmailChangeTests, _name, None)
