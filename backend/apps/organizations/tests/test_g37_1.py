"""
G37-1 (21 Des 2026) — Pengguna v2: an invitation by e-mail (the person chooses their own password), resend and cancel,
edit name and phone, and handing the company to another owner. Made-up company and people (test_g22_1's PT Contoh Beton).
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
from apps.organizations.models import OrganizationMembership
from apps.organizations.tests import test_g22_1 as base

INVITE = "/api/auth/invite/"
MEMBERS = base.MEMBERS


class InviteTests(base.UsersTests):
    def invite(self, email="rina@contoh.id", name="Rina HR", role="hr", expect=status.HTTP_201_CREATED):
        r = self.client.post(MEMBERS, {"email": email, "full_name": name, "role": role, "invite": True}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def token(self, n=-1):
        return re.search(r"/undangan\?t=([\w-]+)", mail.outbox[n].body).group(1)

    def accept(self, token, password="Rina-Kantor-2026", expect=status.HTTP_200_OK):
        self.client.credentials()
        r = self.client.post(INVITE, {"t": token, "password": password}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def older(self):
        AccountLink.objects.update(created_at=timezone.now() - timedelta(minutes=2))

    def test_invited_person_chooses_their_own_password(self):
        data = self.invite()
        self.assertNotIn("temp_password", data)
        self.assertEqual((data["member"]["invite"]["open"], data["invite"]["email"]), (True, "r•••@contoh.id"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["rina@contoh.id"])
        self.assertIn("Undangan SeeGaji – PT Contoh Beton", mail.outbox[0].subject)
        token = self.token()
        link = AccountLink.objects.get()
        self.assertNotEqual(link.token_hash, token)                                    # only the hash is kept
        self.assertNotIn(token, str(list(AuditEntry.objects.values_list("summary", "data"))))
        self.login("rina@contoh.id", "anything-at-all", expect=status.HTTP_401_UNAUTHORIZED)   # no password yet
        self.client.credentials()
        info = self.client.get(INVITE, {"t": token}).data
        self.assertEqual((info["full_name"], info["organization"], info["role_label"]), ("Rina HR", "PT Contoh Beton", "HR"))
        self.assertIn("password", self.accept(token, "pendek", expect=status.HTTP_400_BAD_REQUEST)["errors"])
        self.assertEqual(self.accept(token)["email"], "rina@contoh.id")
        self.assertIn("tidak berlaku", self.accept(token, expect=status.HTTP_400_BAD_REQUEST)["message"])   # once only
        self.assertIn("tidak berlaku", self.client.get(INVITE, {"t": token}).data["message"])
        self.login("rina@contoh.id", "Rina-Kantor-2026")
        self.assertFalse(self.client.get("/api/auth/me/").data["user"]["must_change_password"])
        self.assertEqual(self.client.get(base.HR_SCREEN).status_code, status.HTTP_200_OK)
        self.assertTrue(AuditEntry.objects.filter(action="user.invite_accept").exists())

    def test_a_refused_email_saves_nobody(self):
        with mock.patch("apps.employees.pin_email._deliver", side_effect=EmailSendError("Ditolak.")):
            data = self.invite(expect=status.HTTP_502_BAD_GATEWAY)
        self.assertIn("tidak ada yang disimpan", data["message"])
        self.assertFalse(CustomUser.objects.filter(email="rina@contoh.id").exists())
        self.assertFalse(AccountLink.objects.exists())
        self.assertFalse(AuditEntry.objects.filter(action__in=["user.add", "user.invite"]).exists())

    def test_resend_voids_the_old_link_cancel_and_expiry(self):
        m = self.invite()["member"]
        first = self.token()
        self.assertEqual(self.act(m["id"], "resend_invite", expect=status.HTTP_429_TOO_MANY_REQUESTS)["success"], False)
        self.older()
        self.act(m["id"], "resend_invite")
        second = self.token()
        self.assertNotEqual(first, second)
        self.accept(first, expect=status.HTTP_400_BAD_REQUEST)                         # the old one stopped working
        self.login(base.OWNER["email"], base.OWNER["password"])
        self.act(m["id"], "deactivate")                                               # "Batalkan"
        self.accept(second, expect=status.HTTP_400_BAD_REQUEST)
        self.login(base.OWNER["email"], base.OWNER["password"])
        self.act(m["id"], "activate")
        self.older()
        self.act(m["id"], "resend_invite")
        AccountLink.objects.filter(used_at__isnull=True, voided_at__isnull=True).update(
            expires_at=timezone.now() - timedelta(minutes=1))
        self.accept(self.token(), expect=status.HTTP_400_BAD_REQUEST)                 # 72 hours passed
        self.login(base.OWNER["email"], base.OWNER["password"])
        row = [x for x in self.client.get(MEMBERS).data["members"] if x["id"] == m["id"]][0]
        self.assertEqual(row["invite"], {"open": False, "expires_at": None})         # "Undangan habis"
        self.older()
        self.act(m["id"], "resend_invite")
        self.accept(self.token())
        self.login(base.OWNER["email"], base.OWNER["password"])
        self.older()
        self.assertIn("sudah membuat password", self.act(m["id"], "resend_invite", expect=status.HTTP_400_BAD_REQUEST)["message"])
        self.assertIsNone([x for x in self.client.get(MEMBERS).data["members"] if x["id"] == m["id"]][0]["invite"])

    def test_without_invite_the_temporary_password_still_works(self):
        data = self.add()                                                             # no "invite": as before
        self.assertEqual(len(data["temp_password"]), 10)
        self.assertIsNone(data["member"]["invite"])
        self.assertEqual(len(mail.outbox), 0)

    def test_edit_name_and_phone(self):
        m = self.add()["member"]
        r = self.act(m["id"], "edit", full_name="  Sari Hartini ", phone="0812 1111 2222")
        self.assertEqual((r["member"]["user"]["full_name"], r["member"]["user"]["phone"]), ("Sari Hartini", "0812 1111 2222"))
        self.assertIn("Nama wajib", self.act(m["id"], "edit", full_name=" ", expect=status.HTTP_400_BAD_REQUEST)["message"])
        e = AuditEntry.objects.get(action="user.edit")
        self.assertEqual((e.data["before"]["full_name"], e.data["after"]["full_name"]), ("Sari HR", "Sari Hartini"))

    def test_handing_the_company_to_a_new_owner(self):
        hr = self.add()["member"]
        adm = self.add(email="andi@contoh.id", name="Andi Admin", role="admin")
        self.assertIn("Admin yang aktif", self.act(hr["id"], "make_owner", password=base.OWNER["password"],
                                                   expect=status.HTTP_400_BAD_REQUEST)["message"])
        self.login("andi@contoh.id", adm["temp_password"])
        self.client.post(base.PASSWORD, {"old_password": adm["temp_password"], "new_password": "Andi-Kantor-88"}, format="json")
        self.login(base.OWNER["email"], base.OWNER["password"])
        self.assertIn("salah", self.act(adm["member"]["id"], "make_owner", password="bukan-ini",
                                        expect=status.HTTP_400_BAD_REQUEST)["message"])
        r = self.act(adm["member"]["id"], "make_owner", password=base.OWNER["password"])
        self.assertEqual((r["member"]["role"], r["my_role"]), ("owner", "admin"))
        roles = dict(OrganizationMembership.objects.values_list("user__email", "role"))
        self.assertEqual((roles[base.OWNER["email"]], roles["andi@contoh.id"]), ("admin", "owner"))
        self.assertEqual(self.client.get(MEMBERS).data["my_role"], "admin")
        self.act(adm["member"]["id"], "make_owner", password=base.OWNER["password"], expect=status.HTTP_403_FORBIDDEN)
        self.login("andi@contoh.id", "Andi-Kantor-88")
        self.assertEqual(self.client.get(MEMBERS).data["can_assign"], ["admin", "hr", "staff"])        # G38-1
        self.assertTrue(AuditEntry.objects.filter(action="user.make_owner").exists())

    def test_admin_may_not_hand_over_or_edit_an_admin(self):
        adm = self.add(email="andi@contoh.id", name="Andi Admin", role="admin")
        other = self.add(email="dewi@contoh.id", name="Dewi Admin", role="admin")["member"]
        self.login("andi@contoh.id", adm["temp_password"])
        self.client.post(base.PASSWORD, {"old_password": adm["temp_password"], "new_password": "Andi-Kantor-88"}, format="json")
        self.login("andi@contoh.id", "Andi-Kantor-88")
        self.act(other["id"], "edit", full_name="X", expect=status.HTTP_403_FORBIDDEN)
        self.act(other["id"], "make_owner", password="Andi-Kantor-88", expect=status.HTTP_403_FORBIDDEN)

    def test_a_bad_or_missing_token(self):
        self.client.credentials()
        for t in ("", "x" * 300, "tidak-ada"):
            self.assertEqual(self.client.get(INVITE, {"t": t}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(INVITE, {"t": "tidak-ada", "password": "Rina-Kantor-2026"},
                                          format="json").status_code, status.HTTP_400_BAD_REQUEST)


for _name in [n for n in dir(base.UsersTests) if n.startswith("test_")]:
    setattr(InviteTests, _name, None)
