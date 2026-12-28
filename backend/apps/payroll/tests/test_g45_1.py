"""
G45-1 (28 Des 2026): "SISA CUTI" on the December slip after «Mulai dari 0» (Anthony, 27 Des: gajian 5 Jan, sisa cuti
2026 = 0). Period 26 Nov - 25 Des, the rule's first day is 26 Des, so it must not matter when HR saved the rule.
Made-up people.
"""
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from rest_framework.test import APITestCase

from apps.authentication.models import CustomUser
from apps.employees.models import Employee
from apps.leave.models import AnnualLeaveRule, LeaveRequest
from apps.leave.services import annual_balance, slip_left
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll.models import PayrollSettings, PayRun
from apps.payroll.slip_views import slip_line
from apps.sites.models import Shift

D, WIB = date, ZoneInfo("Asia/Jakarta")
END, PAID = D(2026, 12, 25), D(2027, 1, 5)


class SlipLeaveTests(APITestCase):
    def setUp(self):
        patcher = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 28, 14, tzinfo=WIB))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.org = Organization.objects.create(name="PT Contoh Slip")
        hr = CustomUser.objects.create_user(email="hr@slip.id", password="pass12345!", full_name="Hana")
        OrganizationMembership.objects.create(organization=self.org, user=hr, role="hr")
        self.client.force_authenticate(hr)
        self.shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17),
                                          working_days="123456")
        PayrollSettings.objects.create(organization=self.org)
        self.lama = self.person("S-1", "Lama", D(2022, 3, 1))
        self.baru = self.person("S-2", "Baru", D(2026, 9, 3))

    def person(self, no, name, join, **kw):
        return Employee.objects.create(organization=self.org, employee_no=no, full_name=name, join_date=join,
                                       default_shift=self.shift, base_rate=Decimal("3000000"), **kw)

    def rule(self, saved, **kw):
        return AnnualLeaveRule.objects.create(**{
            "organization": self.org, "start": D(2027, 1, 1), "monthly": True, "credit": "period", "period_day": 26,
            "carry_months": 6, "opening": "zero", "newcomer": "monthly", "zero_from": saved, **kw})

    def left(self, employee=None, end=END, paid=PAID):
        return slip_left(employee or self.lama, end, paid)

    def test_zero_whenever_hr_saved_the_rule(self):
        self.assertEqual(self.left(), 12)                                   # no rule: as before
        for saved in (D(2026, 12, 23), D(2026, 12, 28), D(2027, 1, 4)):     # before the period's end, after it
            with self.subTest(saved=saved):
                AnnualLeaveRule.objects.all().delete()
                self.rule(saved)
                self.assertEqual(self.left(), 0)

    def test_the_slip_itself_says_zero_and_a_new_worker_keeps_the_dash(self):
        self.rule(D(2026, 12, 28))
        r = self.client.post("/api/hr/payroll/runs/", {"month": "2026-12"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        run = PayRun.objects.get(pk=r.data["run"]["id"])
        self.assertEqual((run.period_end, run.pay_date), (END, PAID))
        data = self.client.get(f"/api/hr/payroll/runs/{run.pk}/slips/").data
        self.assertEqual({s["employee"]["full_name"]: s["leave_left"] for s in data["slips"]}, {"Lama": 0, "Baru": None})
        line = run.lines.get(employee=self.lama)
        self.assertEqual(slip_line(run, line)["leave_left"], 0)             # the phone reads this same function

    def test_other_months_do_not_move(self):
        LeaveRequest.objects.create(organization=self.org, employee=self.lama, kind="annual", days=2, status="approved",
                                    start_date=D(2026, 11, 2), end_date=D(2026, 11, 3))
        before = self.left(end=D(2026, 11, 25), paid=D(2026, 12, 5))
        self.rule(D(2026, 12, 28))
        self.assertEqual((before, self.left(end=D(2026, 11, 25), paid=D(2026, 12, 5))), (10, 10))   # paid before the rule
        self.assertEqual(self.left(), 0)
        self.assertEqual(self.left(end=D(2027, 1, 25), paid=D(2027, 2, 5)), 1)                      # the day of 26 Des
        self.assertEqual(annual_balance(self.lama, D(2026, 12, 28))["left"], 1)                     # balances untouched

    def test_carried_days_stay_and_a_leaver_keeps_his(self):
        r = self.rule(None, opening="carry")
        self.assertEqual(self.left(), 12)                                   # the company carries the old days over
        r.opening, r.zero_from = "zero", D(2026, 12, 28)
        r.save()
        gone = self.person("S-3", "Keluar", D(2022, 3, 1), end_date=D(2026, 12, 20))
        self.assertEqual(self.left(gone), 12)                               # for his hak akhir

    def test_a_rule_on_the_calendar_and_a_run_without_a_pay_date(self):
        r = self.rule(D(2026, 12, 28), credit="end", period_day=0)          # from 1 Jan
        self.assertEqual(self.left(), 0)
        self.assertEqual(self.left(paid=D(2026, 12, 28)), 12)               # paid before 1 Jan: still his
        self.assertEqual(self.left(paid=None), 12)
        r.credit, r.period_day = "period", 26
        r.save()
        self.assertEqual(self.left(paid=PAID), 0)
