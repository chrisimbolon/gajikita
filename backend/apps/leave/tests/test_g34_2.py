"""
G34-2 (17 Des 2026): approve and reject from the phone. GET /api/hr/leave/waiting/ gives each waiting request what HR
needs to decide; deciding is the laptop's own endpoint. And a day HR forgave stays forgiven when its lembur is decided.
Made-up company: test_dashboard's PT Tol Bersih (today Wed 28 Oct 2026; Andi, Budi, Citra).
"""
from datetime import date

from apps.attendance.models import AttendanceDay
from apps.attendance.tests import test_dashboard as base
from apps.employees.models import Employee
from apps.leave.models import HalfDayRequest, LeaveRequest
from apps.organizations.models import Organization

URL = "/api/hr/leave/waiting/"
BULK = "/api/hr/attendance/review/bulk/"
N10, N12 = date(2026, 11, 10), date(2026, 11, 12)


class PhoneDecideTests(base.SummaryTests):
    def setUp(self):
        super().setUp()
        Employee.objects.filter(organization=self.org).update(join_date=date(2025, 1, 6))       # a year or more: 12 days
        for e in self.emps:
            e.refresh_from_db()

    def waiting(self):
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def leave(self, emp, start, end=None, days=1, org=None, **kw):
        return LeaveRequest.objects.create(**{"organization": org or self.org, "employee": emp, "kind": "annual", "start_date": start,
                                              "end_date": end or start, "days": days, **kw})

    def test_only_what_waits_earliest_first_with_the_balance(self):
        andi, budi, citra = self.emps
        self.leave(andi, N10, N12, days=3)
        self.leave(andi, date(2026, 3, 2), days=2, status="approved")
        self.leave(budi, date(2026, 11, 3), kind="sick")
        self.leave(budi, N12, status="rejected")
        HalfDayRequest.objects.create(organization=self.org, employee=citra, kind="paid", part="pm", date=date(2026, 11, 2),
                                      reason="Antar anak")
        d = self.waiting()
        self.assertEqual((d["total"], [r["employee"]["full_name"] for r in d["requests"]]), (3, ["Citra", "Budi", "Andi"]))
        half, sick, annual = d["requests"]
        self.assertEqual(annual["info"]["balance"], {"year": 2026, "left": 7, "over": False})            # 12 - 2 - 3
        self.assertEqual(float(half["info"]["balance"]["left"]), 11.5)
        self.assertIsNone(sick["info"]["balance"])
        same = self.client.get(f"/api/hr/leave/balance/{andi.pk}/").data["annual"]["left"]
        self.assertEqual(annual["info"]["balance"]["left"], same)                                        # the laptop's number
        self.assertEqual(d["total"], self.client.get("/api/hr/phone-home/").data["waiting"]["leave"]["count"])

    def test_more_than_he_has_is_said(self):
        self.leave(self.emps[0], N10, days=13)
        self.assertEqual(self.waiting()["requests"][0]["info"]["balance"], {"year": 2026, "left": 0, "over": True})

    def test_who_else_is_off_on_those_dates(self):
        andi, budi, citra = self.emps
        self.leave(andi, N10, N12, days=3)
        self.leave(andi, N12, status="cancelled")
        self.leave(budi, N12, date(2026, 11, 14), days=3, status="approved")
        self.leave(budi, date(2026, 11, 13), status="approved")                                          # not those dates
        HalfDayRequest.objects.create(organization=self.org, employee=citra, kind="unpaid", part="am", date=N10, reason="Ke bank")
        rows = {r["employee"]["full_name"]: r["info"]["others"] for r in self.waiting()["requests"]}
        self.assertEqual(rows["Andi"]["total"], 2)
        self.assertEqual([(o["name"], o["waiting"]) for o in rows["Andi"]["rows"]], [("Budi", False), ("Citra", True)])
        self.assertEqual([o["name"] for o in rows["Citra"]["rows"]], ["Andi"])                           # never himself

    def test_a_decided_request_leaves_the_list(self):
        x, y = self.leave(self.emps[0], N10), self.leave(self.emps[1], N12)
        self.assertEqual(self.client.post(f"/api/hr/leave/{x.pk}/decide/", {"action": "approve"}, format="json").status_code, 200)
        self.assertEqual(self.client.post(f"/api/hr/leave/{y.pk}/decide/", {"action": "reject"}, format="json").status_code, 400)
        self.assertEqual([r["id"] for r in self.waiting()["requests"]], [str(y.pk)])                     # no reason: still waits

    def test_only_my_company_and_only_hr(self):
        other = Organization.objects.create(name="PT Lain")
        emp = Employee.objects.create(organization=other, employee_no="L-1", full_name="Lain", join_date=date(2025, 1, 6), base_rate=1)
        self.leave(emp, N10, org=other)
        self.assertEqual((self.waiting()["total"], self.waiting()["requests"]), (0, []))
        self.leave(self.emps[0], N10)
        self.assertEqual(self.waiting()["requests"][0]["info"]["others"]["total"], 0)
        self.client.force_authenticate(base.CustomUser.objects.create_user(email="w3@tol.id", password="pass12345!",
                                                                           full_name="Worker", role="employee"))
        self.assertEqual(self.client.get(URL).status_code, 403)

    def test_a_forgiven_day_stays_forgiven_when_its_lembur_is_decided(self):
        days = []
        for emp, action in zip(self.emps, ("pay_overtime", "no_overtime", "approve")):
            d = date(2026, 10, 26)
            day = self._tap(emp, d, ("in", base.at(8, 40, d=d)), ("out", base.at(20, d=d)))              # late and 3 h lembur
            for body in ({"action": "forgive"}, {"action": action}):
                r = self.client.post(BULK, {"note": "", "waive_late": False, "ids": [str(day.pk)], **body}, format="json")
                self.assertEqual((r.status_code, r.data["decided"]), (200, 1), r.data)
            day.refresh_from_db()
            days.append((day.decision, day.waive_late, day.overtime_approved_minutes))
        self.assertEqual(days, [("approved", True, 180), ("approved", True, None), ("approved", True, 180)])
        d = date(2026, 10, 24)                                                                           # never forgiven: the fine stays
        day = self._tap(self.emps[0], d, ("in", base.at(8, 40, d=d)), ("out", base.at(20, d=d)))
        self.client.post(BULK, {"note": "", "waive_late": False, "ids": [str(day.pk)], "action": "pay_overtime"}, format="json")
        self.assertFalse(AttendanceDay.objects.get(pk=day.pk).waive_late)


for _name in [n for n in dir(base.SummaryTests) if n.startswith("test_")]:              # they run in test_dashboard
    setattr(PhoneDecideTests, _name, None)
