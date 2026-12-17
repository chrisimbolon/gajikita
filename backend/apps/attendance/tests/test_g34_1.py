"""
G34-1 (17 Des 2026): GET /api/hr/phone-home/, HR's home screen on a phone. The numbers are those of the pages they
open; what an atasan decides never counts as waiting for HR. Made-up company: test_dashboard's PT Tol Bersih (today
Wed 28 Oct 2026, pay period 26 Okt - 25 Nov; Andi, Budi, Citra).
"""
from datetime import date, time

from apps.attendance.models import ForgotTapRequest
from apps.attendance.tests import test_dashboard as base
from apps.employees.models import Employee
from apps.leave.models import HalfDayRequest, LeaveRequest
from apps.organizations.models import Organization
from apps.payroll.models import KasbonRequest, PayRun

URL = "/api/hr/phone-home/"
TODAY = base.TODAY


class PhoneHomeTests(base.SummaryTests):
    def home(self):
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def leave(self, emp, start, end=None, org=None, **kw):
        return LeaveRequest.objects.create(organization=org or self.org, employee=emp, kind="annual", start_date=start,
                                           end_date=end or start, days=1, **kw)

    def test_what_waits_for_hr(self):
        andi, budi, citra = self.emps
        self.leave(andi, date(2026, 10, 29))                                   # tomorrow: urgent
        self.leave(budi, date(2026, 11, 10))
        self.leave(budi, date(2026, 11, 12), status="rejected")
        HalfDayRequest.objects.create(organization=self.org, employee=citra, kind="paid", part="pm",
                                      date=date(2026, 10, 29), reason="Antar anak")
        for status in ("hr", "approved", "atasan", "paid"):
            KasbonRequest.objects.create(organization=self.org, employee=andi, amount=100000, status=status)
        d = self.home()
        self.assertEqual(d["waiting"]["leave"], {"count": 3, "urgent": 2})
        self.assertEqual(d["waiting"]["kasbon"], {"decide": 1, "pay": 1})
        self.assertEqual(d["waiting"]["leave"]["count"], self.client.get(base.URL).data["leave"]["pending"])
        self.assertEqual(sum(d["waiting"]["kasbon"].values()),
                         self.client.get("/api/hr/payroll/kasbon/", {"brief": "1"}).data["to_handle"])

    def test_the_same_numbers_as_the_review_page(self):
        d27 = date(2026, 10, 27)
        self._tap(self.emps[1], d27, ("in", base.at(8, d=d27)), ("out", base.at(20, d=d27)))     # Budi: 3 h, undecided
        page = self.client.get("/api/hr/attendance/review/period/").data
        d = self.home()
        self.assertEqual(d["payroll"]["to_review"], page["all"])
        self.assertEqual(d["waiting"]["overtime"]["count"], {k["key"]: k["count"] for k in page["kinds"]}["overtime"])
        self.assertEqual(d["waiting"]["overtime"]["count"], 1)

    def test_lupa_finger_waits_for_the_atasan_not_for_hr(self):
        ForgotTapRequest.objects.create(organization=self.org, employee=self.emps[0], date=date(2026, 10, 27), kind="out",
                                        time=time(17), occurred_at=base.at(17, d=date(2026, 10, 27)), reason="Lupa")
        d = self.home()
        self.assertEqual(d["with_atasan"], {"forgot": 1, "late_permit": 0, "duty": 0})
        self.assertNotIn("forgot", d["waiting"])

    def test_the_pay_period_and_an_earlier_draft(self):
        p = self.home()["payroll"]
        self.assertEqual((p["name"], p["start"], p["end"]), ("November 2026", "2026-10-26", "2026-11-25"))
        self.assertEqual((p["day_no"], p["days"], p["days_left"]), (3, 31, 28))
        self.assertEqual((p["machine_until"], p["earlier_draft"]), (None, None))          # phone taps only, no payroll yet
        run = PayRun.objects.create(organization=self.org, name="Payroll Oktober 2026", period_start=date(2026, 9, 26),
                                    period_end=date(2026, 10, 25))
        self.assertEqual(self.home()["payroll"]["earlier_draft"], "Payroll Oktober 2026")
        PayRun.objects.filter(pk=run.pk).update(status="locked")
        self.assertIsNone(self.home()["payroll"]["earlier_draft"])

    def test_who_is_off_today_and_what_comes_soon(self):
        andi, budi, citra = self.emps
        self.leave(citra, TODAY, status="approved")
        self.leave(andi, date(2026, 10, 30), status="approved")                # not today
        HalfDayRequest.objects.create(organization=self.org, employee=budi, kind="unpaid", part="am", date=TODAY,
                                      reason="Ke bank", status="approved")
        Employee.objects.filter(pk=andi.pk).update(probation_end_date=date(2026, 11, 10))
        Employee.objects.filter(pk=budi.pk).update(probation_end_date=date(2027, 3, 1))           # too far
        Employee.objects.filter(pk=citra.pk).update(end_date=date(2026, 11, 5))
        d = self.home()
        self.assertEqual((d["off_today"]["total"], [r["name"] for r in d["off_today"]["rows"]]), (2, ["Budi", "Citra"]))
        self.assertIn("½ hari", d["off_today"]["rows"][0]["label"])
        self.assertEqual(d["soon"], [{"kind": "leaving", "name": "Citra", "date": "2026-11-05"},
                                     {"kind": "probation", "name": "Andi", "date": "2026-11-10"}])

    def test_only_my_company_no_rupiah_and_only_hr(self):
        other = Organization.objects.create(name="PT Lain")
        emp = Employee.objects.create(organization=other, employee_no="L-1", full_name="Lain", join_date=date(2026, 1, 5),
                                      base_rate=1)
        self.leave(emp, date(2026, 10, 29), org=other)
        d = self.home()
        self.assertEqual(d["waiting"]["leave"]["count"], 0)
        for word in ("Rp", "amount", "base_rate"):
            self.assertNotIn(word, str(d))
        self.client.force_authenticate(base.CustomUser.objects.create_user(email="w2@tol.id", password="pass12345!",
                                                                           full_name="Worker", role="employee"))
        self.assertEqual(self.client.get(URL).status_code, 403)


for _name in [n for n in dir(base.SummaryTests) if n.startswith("test_")]:              # they run in test_dashboard
    setattr(PhoneHomeTests, _name, None)
