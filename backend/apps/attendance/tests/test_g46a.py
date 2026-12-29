"""
G46a (29 Des 2026): uang makan per day: the company rule, or HR's own answer (Anthony: a supervisor from kas kecil, the
plant manager or a customer often pays the food of a night's work). Made-up people.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.attendance import meal_choice as M
from apps.attendance.models import AttendanceDay, ClockEvent, MealDecision
from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.leave.models import LeaveRequest
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll.models import PayrollSettings, PayRun, PayRunLine
from apps.sites.models import Shift

WIB = ZoneInfo("Asia/Jakarta")
URL = "/api/hr/attendance/meals/"
NIGHT, LATE, EARLY = "2026-12-10", "2026-12-11", "2026-12-14"          # home 00:34 (2x), 20:00 (1x), 17:00 (0x)


class ParseTests(SimpleTestCase):
    def test_the_three_answers(self):
        self.assertIsNone(M.parse("rule", 3, "customer", "x"))
        self.assertEqual(M.parse("none", 4, "supervisor", "  nasi   kotak "), (0, "supervisor", "nasi kotak"))
        self.assertEqual(M.parse("set", 1, "customer", "customer beli satu"), (1, "", "customer beli satu"))
        for bad in (("none", None, "", ""), ("none", None, "bos", ""), ("none", None, "other", " "), ("set", 0, "", "x"), ("set", 6, "", "x"),
                    ("set", None, "", "x"), ("set", True, "", "x"), ("set", 1, "", ""), ("x", 1, "", "x"), ("set", 1, "", "x" * 201)):
            with self.assertRaises(M.Refused, msg=bad):
                M.parse(*bad)

    def test_the_words(self):
        self.assertEqual(M.Choice(0, "customer", "nasi kotak").text(2), "Keputusan HR: ditanggung customer, «nasi kotak» (aturan 2×)")
        self.assertEqual(M.Choice(1).text(2), "Keputusan HR (aturan 2×)")


class MealTests(APITestCase):
    def setUp(self):
        p = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 29, 10, tzinfo=WIB))
        p.start()
        self.addCleanup(p.stop)
        self.org = Organization.objects.create(name="PT Contoh Makan")
        self.hr = CustomUser.objects.create_user(email="hr@makan.id", password="pass12345!", full_name="HR Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="hr")
        self.client.force_authenticate(self.hr)
        PayrollSettings.objects.create(organization=self.org, meal_rule="late_out", meal_allowance=Decimal("15000"), meal_midnight_extra=True,
                                       breakfast_allowance=Decimal("10000"), breakfast_before=time(7, 0))
        shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17), working_days="123456")
        mk = lambda no, name, **k: Employee.objects.create(
            organization=self.org, employee_no=no, full_name=name, bpjs_tk_enrolled=False,
            **{"join_date": date(2025, 1, 6), "default_shift": shift, "base_rate": Decimal("3000000"), **k})
        self.rama, self.dedi = mk("M-1", "Rama Contoh"), mk("M-2", "Dedi Contoh")
        self.job = mk("M-3", "Supir Contoh", pay_type="piece", base_rate=Decimal("0"), default_shift=None)
        self.new = mk("M-4", "Baru Contoh", join_date=date(2026, 12, 14))
        for n in range(30):
            d = date(2026, 11, 26) + timedelta(days=n)
            if d.isoweekday() == 7:
                continue
            for e in (self.rama, self.dedi):
                out = {NIGHT: (1, 0, 34), LATE: (0, 20, 0)}.get(d.isoformat(), (0, 17, 0))
                self.tap(e, d, (6, 50) if d.isoformat() == LATE else (7, 58), out)

    def tap(self, emp, d, start, out):
        day = AttendanceDay.objects.create(organization=self.org, employee=emp, date=d)
        for kind, at in (("in", datetime(d.year, d.month, d.day, *start, tzinfo=WIB)),
                         ("out", datetime(d.year, d.month, d.day, out[1], out[2], tzinfo=WIB) + timedelta(days=out[0]))):
            ClockEvent.objects.create(organization=self.org, employee=emp, day=day, kind=kind, source="fingerprint", occurred_at=at, received_at=at)

    def save(self, day, mode, *people, code=200, **k):
        r = self.client.post(URL, {"date": day, "employees": [str(e.pk) for e in people or (self.rama,)], "mode": mode, **k}, format="json")
        self.assertEqual(r.status_code, code, r.data)
        return r.data

    def day(self, emp=None, day=NIGHT):
        r = self.client.get("/api/hr/attendance/ringkasan/", {"employee": str((emp or self.rama).pk), "month": "2026-12"})
        self.assertEqual(r.status_code, 200)
        return next(x for x in r.data["days"] if x["date"] == day)

    def run_december(self):
        r = self.client.post("/api/hr/payroll/runs/", {"month": "2026-12"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        return PayRun.objects.get(organization=self.org)

    def line(self, emp=None):
        return PayRunLine.objects.get(employee=emp or self.rama)

    def slip(self, code, emp=None):
        return next((Decimal(e["amount"]) for e in self.line(emp).result["earnings"] if e["code"] == code), Decimal("0"))

    # ── nobody touches it ──
    def test_without_an_answer_nothing_changes(self):
        self.run_december()
        self.assertEqual((self.line().auto["meal_days"], self.slip("meal"), self.slip("breakfast")), (3, Decimal("45000"), Decimal("10000")))
        d = self.day()
        self.assertEqual((d["meals"], d["meal_ruled"], d["meal_hr"]), (2, 2, None))
        before = (dict(self.line().auto), self.line().result, self.line().net)
        self.save(NIGHT, "none", paid_by="supervisor")
        self.save(NIGHT, "rule")                                                      # there and back: exactly as it was
        self.assertEqual((dict(self.line().auto), self.line().result, self.line().net), before)
        self.assertEqual(MealDecision.objects.count(), 0)

    # ── the three answers ──
    def test_somebody_else_paid(self):
        self.run_december()
        net, other = self.line().net, self.line(self.dedi).net
        r = self.save(NIGHT, "none", paid_by="supervisor", note="nasi kotak")
        self.assertEqual((r["changed"], r["message"]), (1, "Uang makan 10-12-2026 disimpan."))
        self.assertEqual({k: r["people"][0][k] for k in ("before", "after")}, {"before": 2, "after": 0})
        self.assertEqual((self.line().net, self.line(self.dedi).net), (net - 30000, other))      # only this person
        self.assertEqual(self.slip("breakfast"), Decimal("10000"))
        d = self.day()
        self.assertEqual((d["meals"], d["meal_ruled"], d["meal_hr"]["mode"], d["meal_hr"]["by"]), (0, 2, "none", "HR Contoh"))
        self.assertIn("Uang makan 0×: keputusan HR: ditanggung supervisor / manager (kas kecil), «nasi kotak» (aturan 2×).", d["why"])
        self.assertFalse([m for m in d["money"] if "Makan" in m["label"]])

    def test_hr_says_how_many(self):
        self.run_december()
        self.save(NIGHT, "set", count=1, note="customer beli satu")
        self.assertEqual(self.line().auto["meal_days"], 2)
        self.save(EARLY, "set", count=3, note="lembur di luar")                       # also where the rule gives nothing
        self.assertEqual((self.line().auto["meal_days"], self.slip("meal")), (5, Decimal("75000")))
        d = self.day(day=EARLY)
        self.assertEqual((d["meals"], d["meal_ruled"], Decimal(d["rupiah"])), (3, 0, Decimal("45000")))
        self.assertTrue(any("Uang makan 3×: keputusan HR: «lembur di luar» (aturan 0×). Rp 45.000." == w for w in d["why"]), d["why"])

    def test_breakfast_stays(self):
        self.save(LATE, "none", paid_by="customer")
        d = self.day(day=LATE)
        self.assertEqual((d["meals"], d["breakfast"], Decimal(d["rupiah"])), (0, True, Decimal("10000")))

    def test_the_answer_wins_whatever_happens_later(self):
        self.save(LATE, "none", paid_by="customer")
        ClockEvent.objects.filter(employee=self.rama, day__date=LATE, kind="out").update(occurred_at=datetime(2026, 12, 12, 1, tzinfo=WIB))
        d = self.day(day=LATE)
        self.assertEqual((d["meals"], d["meal_ruled"]), (0, 2))                       # the rule's number moves, the answer not

    # ── everywhere the same ──
    def test_log_recap_and_payroll_agree(self):
        self.save(NIGHT, "none", paid_by="customer")
        self.save(EARLY, "set", count=2, note="x")
        self.run_december()
        log = self.client.get("/api/hr/attendance/log/", {"month": "2026-12"}).data
        tab = next(p for p in log["meal"]["people"] if p["employee"]["employee_no"] == "M-1")
        rekap = self.client.get("/api/hr/attendance/rekap/", {"month": "2026-12"}).data
        summary = next(r["summary"] for r in rekap["rows"] if r["employee"]["employee_no"] == "M-1")
        self.assertEqual(self.line().auto["meal_days"], 3)
        self.assertIn(3, [v for k, v in summary.items() if "meal" in k])
        self.assertEqual(tab["meals"], 3)
        rows = {i["date"]: i for i in tab["items"]}
        self.assertEqual((rows[NIGHT]["hr"], rows[NIGHT]["missed"], rows[EARLY]["hr"], rows[LATE]["hr"]), (True, True, True, False))
        self.assertIn("aturan 2×", rows[NIGHT]["label"])
        self.assertEqual(tab["slip"], next(p for p in log["meal"]["people"] if p["employee"]["employee_no"] == "M-2")["slip"])

    def test_the_history(self):
        self.save(NIGHT, "none", paid_by="supervisor", note="nasi kotak")
        self.save(NIGHT, "none", paid_by="supervisor", note="nasi kotak")             # the same again: no line
        self.save(NIGHT, "rule")
        rows = self.client.get("/api/hr/history/", {"from": "2026-12-01", "to": "2027-01-10", "q": "uang makan"}).data
        a, b = AuditEntry.objects.filter(action="attendance.meal").order_by("created_at", "pk")
        entries = {e.summary: e.data["changes"][0] for e in (a, b)}
        first = entries["Rama Contoh: uang makan Kamis 10-12-2026 2× -> 0×"]
        self.assertEqual((first["before"], first["after"]), ("2× · aturan", "0× · Supervisor / manager (kas kecil) · nasi kotak"))
        self.assertIn("Rama Contoh: uang makan Kamis 10-12-2026 0× -> 2× (kembali ke aturan)", entries)
        self.assertIn("Absensi", str(rows))

    # ── the crew, the preview ──
    def test_a_whole_crew_at_once_or_nobody(self):
        self.run_december()
        r = self.save(NIGHT, "none", self.rama, self.dedi, paid_by="customer")
        self.assertEqual((r["changed"], r["message"]), (2, "Uang makan 10-12-2026 disimpan untuk 2 orang."))
        self.assertEqual((self.line().auto["meal_days"], self.line(self.dedi).auto["meal_days"]), (1, 1))
        r = self.save(LATE, "none", self.rama, self.new, paid_by="customer", code=400)            # not employed yet
        self.assertEqual([p["name"] for p in r["problems"]], ["Baru Contoh"])
        self.assertEqual(MealDecision.objects.filter(date=LATE).count(), 0)

    def test_the_preview_is_what_saving_does(self):
        self.run_december()
        k = dict(paid_by="customer")
        dry = self.save(NIGHT, "none", dry_run=True, **k)
        self.assertEqual((MealDecision.objects.count(), AuditEntry.objects.filter(action="attendance.meal").count(), self.line().auto["meal_days"]), (0, 0, 3))
        self.assertEqual(dry["people"], self.save(NIGHT, "none", **k)["people"])
        slip = dry["people"][0]["slip"]
        self.assertEqual((slip["meals_before"], slip["meals_after"], Decimal(slip["net_before"]) - Decimal(slip["net_after"])), (3, 1, 30000))

    def test_the_screen(self):
        self.save(NIGHT, "none", self.dedi, paid_by="customer")
        d = self.client.get(URL, {"employee": str(self.rama.pk), "date": NIGHT}).data
        self.assertEqual((d["person"]["out"], d["person"]["ruled"], d["person"]["count"], d["person"]["blocked"]), ("00:34", 2, 2, ""))
        self.assertEqual([(t["name"], t["count"], t["choice"]["mode"]) for t in d["team"]], [("Dedi Contoh", 0, "none")])   # who was there
        self.assertEqual([m["key"] for m in d["modes"]], ["rule", "none", "set"])
        self.assertEqual(self.client.get(URL, {"employee": str(self.rama.pk), "date": "x"}).status_code, 400)

    # ── what is refused ──
    def test_a_locked_payroll_never_changes(self):
        run = self.run_december()
        PayRun.objects.filter(pk=run.pk).update(status=PayRun.Status.LOCKED)
        net = self.line().net
        self.assertIn("sudah dikunci", self.save(NIGHT, "none", paid_by="customer", code=400)["message"])
        self.assertEqual((self.line().net, MealDecision.objects.count()), (net, 0))
        self.assertIn("sudah dikunci", self.client.get(URL, {"employee": str(self.rama.pk), "date": NIGHT}).data["person"]["blocked"])

    def test_no_meal_for_a_day_nobody_came(self):
        AttendanceDay.objects.filter(employee=self.rama, date=EARLY).delete()
        self.assertIn("Tidak masuk", self.save(EARLY, "set", count=1, note="x", code=400)["message"])
        self.assertIn("Produksi", self.save(EARLY, "set", self.job, count=1, note="x", code=400)["message"])
        self.save("2026-12-30", "set", count=1, note="x", code=400)                   # tomorrow
        self.save(NIGHT, "set", count=6, note="x", code=400)
        self.save(NIGHT, "none", code=400)
        self.client.post(URL, {"date": NIGHT, "employees": [], "mode": "rule"}, format="json")
        self.assertEqual(MealDecision.objects.count(), 0)

    def test_a_meal_on_a_day_that_became_leave_is_told(self):
        self.save(NIGHT, "set", count=1, note="x")
        AttendanceDay.objects.filter(employee=self.rama, date=NIGHT).delete()
        LeaveRequest.objects.create(organization=self.org, employee=self.rama, kind="annual", status="approved",
                                    start_date=date(2026, 12, 10), end_date=date(2026, 12, 10), days=1)
        log = self.client.get("/api/hr/attendance/log/", {"month": "2026-12"}).data
        row = next(i for p in log["meal"]["people"] if p["employee"]["employee_no"] == "M-1" for i in p["items"] if i["date"] == NIGHT)
        self.assertTrue(row["warn"])

    def test_a_total_typed_in_the_payroll_is_told(self):
        self.run_december()
        line = self.line()
        line.override = {"meal_days": 9}
        line.save()
        slip = self.save(NIGHT, "none", paid_by="customer")["people"][0]["slip"]
        self.assertTrue(slip["fixed_total"])
        self.assertEqual(self.slip("meal"), Decimal("135000"))

    # ── who may ──
    def test_staff_counts_only_and_never_their_own_day(self):
        self.run_december()
        staff = CustomUser.objects.create_user(email="staf@makan.id", password="pass12345!", full_name="Staf Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=staff, role="staff", employee=self.dedi)
        self.client.force_authenticate(staff)
        d = self.client.get(URL, {"employee": str(self.rama.pk), "date": NIGHT})
        self.assertEqual(d.status_code, 200)
        self.assertTrue(next(t for t in d.data["team"] if t["name"] == "Dedi Contoh")["own"])
        r = self.save(NIGHT, "none", paid_by="customer")
        self.assertNotIn("net", str(r))
        self.assertEqual(self.line().auto["meal_days"], 1)                             # and the draft payroll follows
        self.save(NIGHT, "none", self.dedi, paid_by="customer", code=400)
        self.assertEqual(AuditEntry.objects.get(action="attendance.meal").actor_role, "staff")

    def test_one_company_never_touches_another(self):
        other = Organization.objects.create(name="PT Lain")
        hr = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="HR Lain")
        OrganizationMembership.objects.create(organization=other, user=hr, role="hr")
        self.client.force_authenticate(hr)
        self.assertEqual(self.client.get(URL, {"employee": str(self.rama.pk), "date": NIGHT}).status_code, 404)
        self.save(NIGHT, "none", paid_by="customer", code=400)
