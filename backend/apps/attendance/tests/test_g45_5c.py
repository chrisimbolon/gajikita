"""
G45-5c (29 Des 2026): people paid per job without a shift are not «Tidak hadir» all month; and the reminder about a
forgotten holiday comes even before the payroll of that period is made. Made-up people.
"""
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from rest_framework.test import APITestCase

from apps.attendance.models import AttendanceDay, ClockEvent
from apps.authentication.models import CustomUser
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll.models import PayrollSettings, PayRun, PayRunLine
from apps.sites.models import Shift

WIB = ZoneInfo("Asia/Jakarta")
REKAP, MISSING = "/api/hr/attendance/rekap/", "/api/hr/holidays/missing/"


class PerJobTests(APITestCase):
    def setUp(self):
        p = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 29, 10, tzinfo=WIB))
        p.start()
        self.addCleanup(p.stop)
        self.org = Organization.objects.create(name="PT Contoh Borongan")
        self.hr = CustomUser.objects.create_user(email="hr@borong.id", password="pass12345!", full_name="HR Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="hr")
        self.client.force_authenticate(self.hr)
        PayrollSettings.objects.create(organization=self.org)
        self.shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17), working_days="123456")
        mk = lambda no, name, **k: Employee.objects.create(
            organization=self.org, employee_no=no, full_name=name, join_date=date(2025, 1, 6), bpjs_tk_enrolled=False, **k)
        self.job = mk("B-1", "Supir Cadangan", pay_type="piece", base_rate=Decimal("0"))
        self.job_shift = mk("B-2", "Supir Bershift", pay_type="piece", base_rate=Decimal("0"), default_shift=self.shift)
        self.month_free = mk("B-3", "Bulanan Tanpa Shift", base_rate=Decimal("3000000"))
        day = AttendanceDay.objects.create(organization=self.org, employee=self.job, date=date(2026, 12, 2))
        for kind, h in (("in", 8), ("out", 17)):
            at = datetime(2026, 12, 2, h, tzinfo=WIB)
            ClockEvent.objects.create(organization=self.org, employee=self.job, day=day, kind=kind, source="fingerprint", occurred_at=at, received_at=at)

    def rekap(self):
        d = self.client.get(REKAP, {"month": "2026-12"}).data
        return d, {r["employee"]["employee_no"]: r for r in d["rows"]}

    def run_december(self):
        r = self.client.post("/api/hr/payroll/runs/", {"month": "2026-12"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        return {l.employee_id: l for l in PayRunLine.objects.all()}

    def test_the_recap(self):
        d, rows = self.rekap()
        codes = {c["d"]: c["c"] for c in rows["B-1"]["cells"]}
        self.assertEqual(codes.pop("2026-12-02"), "H")                                # he came: Hadir, as before
        self.assertEqual(set(codes.values()), {"PK"})
        self.assertEqual((rows["B-1"]["summary"]["present"], rows["B-1"]["summary"]["absent"], rows["B-1"]["summary"]["problem"]), (1, 0, False))
        self.assertIn("A", {c["c"] for c in rows["B-2"]["cells"]})                    # a shift = he is expected
        self.assertEqual({c["c"] for c in rows["B-3"]["cells"]}, {"A"})               # paid by the month: absent
        self.assertIn("per pekerjaan", dict((x["code"], x["label"]) for x in d["legend"])["PK"])
        self.assertEqual(self.client.get(REKAP + "export/", {"month": "2026-12"}).status_code, 200)

    def test_leave_and_holiday_stay_what_they_are(self):
        self.client.post("/api/hr/holidays/", {"answers": {"2026-12-25": {"choice": "libur"}}}, format="json")
        self.assertEqual(self.rekap()[1]["B-1"]["cells"][-1]["c"], "L")

    def test_payroll_reads_better_and_pays_the_same(self):
        line = self.run_december()[self.job.pk]
        self.assertEqual((line.auto["absent_days"], line.auto["free_days"], line.auto["working_days"], line.auto["unpaid_days"]), (0, 29, 1, 0))
        self.assertFalse([w for w in line.result["warnings"] if "Tidak hadir" in w])
        self.assertEqual(line.net, Decimal("0"))

    def test_an_allowance_or_bonus_is_paid_as_before(self):
        """The rule changes what HR reads. With G45-5c switched off the same person gets the same money."""
        Employee.objects.filter(pk=self.job.pk).update(fixed_allowance=Decimal("600000"), attendance_bonus=Decimal("150000"))
        new = self.run_december()[self.job.pk]
        PayRun.objects.all().delete()
        with mock.patch("apps.attendance.review.per_job", side_effect=lambda e, r: r):
            old = self.run_december()[self.job.pk]
        self.assertEqual(old.auto["absent_days"], 29)
        self.assertEqual((new.net, new.gross, new.deductions), (old.net, old.gross, old.deductions))

    def test_the_other_pages(self):
        d = self.client.get("/api/hr/summary/").data
        today = {r["employee"]["employee_no"]: r["status"] for r in d["today"]}
        self.assertNotEqual(today["B-1"], "absent")
        r = self.client.get("/api/hr/attendance/daily/", {"date": "2026-12-10"})
        row = next(x for x in r.data["rows"] if x["employee"]["employee_no"] == "B-1")
        self.assertEqual((row["status"], row["status_label"]), ("free", "Per pekerjaan"))
        self.assertEqual({c["key"]: c["count"] for c in r.data["counters"]}["free"], 1)
        c = self.client.get("/api/hr/attendance/checklist/", {"month": "2026-12"}).data
        self.assertNotIn("Supir Cadangan", str(c["no_track"]) + str(c["events"]))     # nobody asks whether he left
        s = self.client.get("/api/hr/attendance/ringkasan/", {"employee": str(self.job.pk), "month": "2026-12"})
        self.assertEqual(s.status_code, 200)
        one = next(x for x in s.data["days"] if x["date"] == "2026-12-10")
        self.assertEqual(one["kind"], "off")
        self.assertIn("catatan Produksi", str(one["why"]))

    # ── the reminder ──
    def test_reminded_before_the_payroll_is_made(self):
        Organization.objects.filter(pk=self.org.pk).update(created_at=datetime(2026, 10, 1, tzinfo=WIB))
        self.assertEqual([m["key"] for m in self.client.get(MISSING).data["missing"]], ["2026-12-25", "2027-01-01", "2027-01-05"])

    def test_not_about_the_time_before_seegaji(self):
        self.assertEqual([m["key"] for m in self.client.get(MISSING).data["missing"]], ["2027-01-01", "2027-01-05"])

    def test_last_period_locked_is_quiet(self):
        Organization.objects.filter(pk=self.org.pk).update(created_at=datetime(2026, 10, 1, tzinfo=WIB))
        self.run_december()
        PayRun.objects.update(status=PayRun.Status.LOCKED)
        self.assertEqual([m["key"] for m in self.client.get(MISSING).data["missing"]], ["2027-01-01", "2027-01-05"])
