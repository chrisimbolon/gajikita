"""
G33-4 (16 Des 2026): a login is renewed again and again, survives a lost answer, and ends when it must.
Made-up people.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.models import CustomUser
from apps.authentication.passwords import set_password, sign_out_everywhere
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.organizations.models import Organization, OrganizationMembership


class RenewTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="PT Contoh")
        self.hr = CustomUser.objects.create_user(email="hr@contoh.id", password="pass12345!", full_name="HR")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="hr")
        self.refresh = self.client.post("/api/auth/login/", {"email": "hr@contoh.id", "password": "pass12345!"},
                                        format="json").data["refresh"]

    def renew(self, refresh, expect=200):
        r = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def later(self, seconds=61):
        """As if every token so far was made that much earlier."""
        for t in OutstandingToken.objects.all():
            t.created_at -= timedelta(seconds=seconds)
            t.save(update_fields=["created_at"])

    def test_a_login_is_renewed_many_times(self):
        token = self.refresh
        for _ in range(4):
            data = self.renew(token)
            self.later()
            token = data["refresh"]
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
            self.assertEqual(self.client.get("/api/auth/me/").data["user"]["email"], "hr@contoh.id")
            self.client.credentials()

    def test_the_old_token_works_for_a_moment_only(self):
        first = self.renew(self.refresh)
        second = self.renew(self.refresh)                               # the first answer got lost
        self.assertNotEqual(first["refresh"], second["refresh"])
        self.renew(second["refresh"])
        self.later()
        self.renew(self.refresh, expect=401)

    def test_sign_out_everywhere_ends_renewed_logins_too(self):
        renewed = self.renew(self.refresh)["refresh"]
        sign_out_everywhere(self.hr)
        self.renew(renewed, expect=401)
        self.renew(self.refresh, expect=401)                            # no second chance either

    def test_a_new_password_ends_old_logins_even_with_a_new_one_open(self):
        renewed = self.renew(self.refresh)["refresh"]
        set_password(self.hr, "lain12345!", temporary=False)
        RefreshToken.for_user(self.hr)                                  # the new login, seconds later
        self.renew(renewed, expect=401)
        self.renew(self.refresh, expect=401)

    def test_a_user_switched_off_cannot_renew(self):
        CustomUser.objects.filter(pk=self.hr.pk).update(is_active=False)
        self.renew(self.refresh, expect=401)

    def test_nonsense_and_access_tokens_are_refused(self):
        self.renew("bukan.token.sama-sekali", expect=401)
        self.renew(str(RefreshToken(self.refresh).access_token), expect=401)
        self.assertEqual(self.client.post("/api/auth/refresh/", {}, format="json").status_code, 400)

    def test_a_worker_stays_30_days_and_a_new_pin_ends_the_old_login(self):
        emp = Employee.objects.create(organization=self.org, employee_no="C-1", full_name="Contoh",
                                      join_date=date(2025, 1, 6), base_rate=Decimal("3000000"))
        enable_login(emp, "081200000001", "482913")
        login = self.client.post("/api/worker/login/", {"phone": "081200000001", "pin": "482913"}, format="json").data
        renewed = self.renew(login["refresh"])["refresh"]
        for raw in (login["refresh"], renewed):
            t = OutstandingToken.objects.get(token=raw)                  # recorded exactly as handed out
            self.assertGreater(t.expires_at, timezone.now() + timedelta(days=29))
        emp.refresh_from_db()
        enable_login(emp, "081200000001", "739164")                     # "Atur ulang PIN": the phone was lost
        self.renew(renewed, expect=401)
