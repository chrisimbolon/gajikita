"""
G45-5a (29 Des 2026): official holidays. DKCB's first December: nobody entered Christmas, so everybody who stayed home
was "Tidak hadir" on 25 Des. HR now chooses from the official list and is told what was forgotten. Made-up people.
"""
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.attendance import public_holidays as P
from apps.attendance.models import AttendanceDay, ClockEvent, CompanyEvent, HolidayDecision
from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.leave.models import LeaveRequest
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll.models import PayrollSettings, PayRun, PayRunLine
from apps.sites.models import Shift, Site

WIB = ZoneInfo("Asia/Jakarta")
URL, MISSING, EVENTS = "/api/hr/holidays/", "/api/hr/holidays/missing/", "/api/hr/attendance/events/"
XMAS, EVE, NEW_YEAR, ISRA = "2026-12-25", "2026-12-24", "2027-01-01", "2027-01-05"


class ListTests(SimpleTestCase):
    def test_the_counts_of_the_decrees(self):
        for year, national, collective in ((2026, 17, 8), (2027, 18, 8)):
            rows = P.of_year(year)
            self.assertEqual((sum(h.kind == P.NATIONAL for h in rows), sum(h.kind == P.COLLECTIVE for h in rows)),
                             (national, collective), year)
        for year in P.YEARS:                                                          # a year added later too
            rows = P.of_year(year)
            self.assertEqual(len({h.key for h in rows}), len(rows))                   # one holiday per date
            self.assertTrue(P.source(year))
            self.assertTrue({(1, 1), (5, 1), (6, 1), (8, 17), (12, 25)} <= {(h.date.month, h.date.day) for h in rows
                                                                          if h.kind == P.NATIONAL})
            self.assertTrue(all(h.date.isoweekday() != 7 for h in rows if h.kind == P.COLLECTIVE))

    def test_look_ups(self):
        self.assertEqual([h.key for h in P.between(date(2026, 12, 20), date(2027, 1, 10))], [EVE, XMAS, NEW_YEAR, ISRA])
        self.assertEqual(P.by_key(XMAS).name, "Hari Natal")
        self.assertIsNone(P.by_key("2026-12-26"))
        self.assertIsNone(P.by_key("x"))
        self.assertEqual(P.of_year(2050), [])


class HolidayTests(APITestCase):
    def setUp(self):
        p = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 29, 10, tzinfo=WIB))
        p.start()
        self.addCleanup(p.stop)
        self.org = Organization.objects.create(name="PT Contoh Natal")
        self.hr = CustomUser.objects.create_user(email="hr@natal.id", password="pass12345!", full_name="HR Natal")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="hr")
        self.client.force_authenticate(self.hr)
        PayrollSettings.objects.create(organization=self.org)
        self.plant = Site.objects.create(organization=self.org, name="Plant")
        shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17), working_days="123456")
        mk = lambda no, name, **k: Employee.objects.create(
            organization=self.org, employee_no=no, full_name=name, join_date=date(2025, 1, 6), bpjs_tk_enrolled=False,
            **{"default_shift": shift, "base_rate": Decimal("3000000"), **k})
        self.andi, self.sari = mk("N-1", "Andi Contoh"), mk("N-2", "Sari Contoh", default_site=self.plant)
        self.basri = mk("N-3", "Supir Contoh", pay_type="piece", base_rate=Decimal("0"), default_shift=None)
        for n in range(30):                                                          # both worked every day but Christmas
            d = date.fromordinal(date(2026, 11, 26).toordinal() + n)
            if d.isoweekday() != 7 and d != date(2026, 12, 25):
                self.tap(self.andi, d)
                self.tap(self.sari, d)

    def tap(self, emp, d):
        day = AttendanceDay.objects.create(organization=self.org, employee=emp, date=d)
        for kind, h in (("in", 8), ("out", 17)):
            at = datetime(d.year, d.month, d.day, h, tzinfo=WIB)
            ClockEvent.objects.create(organization=self.org, employee=emp, day=day, kind=kind, source="fingerprint",
                                      occurred_at=at, received_at=at)

    def save(self, code=200, **answers):
        r = self.client.post(URL, {"answers": {k.strip("_").replace("_", "-"): v if isinstance(v, dict) else {"choice": v}
                                               for k, v in answers.items()}}, format="json")
        self.assertEqual(r.status_code, code, r.data)
        return r.data

    def run_december(self):
        r = self.client.post("/api/hr/payroll/runs/", {"month": "2026-12"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        return PayRun.objects.get(organization=self.org)

    def net(self, emp):
        return PayRunLine.objects.get(employee=emp).net

    def missing(self, month="2026-12"):
        return {m["key"]: m for m in self.client.get(MISSING, {"month": month}).data["missing"]}

    def row(self, key, year=2026):
        return next(r for r in self.client.get(URL, {"year": year}).data["rows"] if r["key"] == key)

    # ── Christmas ──
    def test_christmas_forgotten_then_chosen(self):
        self.run_december()
        self.assertEqual(self.net(self.andi), Decimal("2900000"))                     # one day cut
        m = self.missing()
        self.assertEqual(list(m), [XMAS])                                             # 24 Des is cuti bersama: no nagging
        # the file ends on the 24th, so nobody knows yet (G55); Basri's kind isn't cut
        self.assertEqual((m[XMAS]["absent"], m[XMAS]["no_data"], m[XMAS]["worked"], m[XMAS]["day"]), (0, 2, 0, "Jum"))
        d = self.save(_2026_12_25="libur")
        self.assertEqual(d["message"], "1 hari libur disimpan. Payroll Desember 2026 dihitung ulang.")
        self.assertEqual((self.net(self.andi), self.net(self.sari)), (Decimal("3000000"), Decimal("3000000")))
        self.assertEqual(self.missing(), {})
        e = CompanyEvent.objects.get()
        self.assertEqual((e.start, e.end, e.kind, e.reason, e.everyone, e.collective_leave),
                         (date(2026, 12, 25), date(2026, 12, 25), "libur", "Hari Natal", True, False))
        rekap = self.client.get("/api/hr/attendance/rekap/", {"month": "2026-12"}).data
        self.assertEqual({x["d"]: x["holiday"] for x in rekap["days"] if x["holiday"]}, {XMAS: "Hari Natal"})
        self.assertEqual(rekap["rows"][0]["cells"][-1]["c"], "L")
        log = AuditEntry.objects.get(action="attendance.holidays")
        self.assertEqual(log.data["changes"][0]["after"], "Libur · Semua karyawan")

    def test_working_on_the_holiday_is_a_choice_too(self):
        self.save(_2026_12_25="masuk")
        self.assertEqual((self.missing(), self.row(XMAS)["choice"], CompanyEvent.objects.count()), ({}, "masuk", 0))
        self.save(_2026_12_25="libur")                                               # and back, and back again
        self.assertEqual(self.row(XMAS)["choice"], "libur")
        self.save(_2026_12_25="masuk")
        self.assertEqual((self.row(XMAS)["choice"], CompanyEvent.objects.count(), HolidayDecision.objects.count()), ("masuk", 0, 1))
        self.assertEqual(self.save(_2026_12_25="masuk")["message"], "Tidak ada yang berubah.")

    def test_who_worked_is_told(self):
        self.tap(self.sari, date(2026, 12, 25))
        ClockEvent.objects.update(received_at=datetime(2026, 12, 26, 9, tzinfo=WIB))             # G55: the file has that day
        self.assertEqual({k: self.missing()[XMAS][k] for k in ("absent", "worked")}, {"absent": 1, "worked": 1})

    # ── the list ──
    def test_a_whole_year(self):
        d = self.client.get(URL, {"year": 2027}).data
        self.assertEqual((d["year"], d["years"], len(d["rows"]), d["source"]), (2027, [2026, 2027], 26, "SKB 3 Menteri, 15 September 2026"))
        self.assertEqual({(r["kind"], r["suggested"], r["choice"]) for r in d["rows"]}, {("nasional", "libur", None), ("bersama", "masuk", None)})
        r = self.client.post(URL, {"year": 2027, "answers": {x["key"]: {"choice": x["suggested"]} for x in d["rows"]}}, format="json")
        self.assertEqual((r.data["changed"], CompanyEvent.objects.count()), (26, 18))
        self.assertEqual(AuditEntry.objects.filter(action="attendance.holidays").count(), 1)
        self.assertEqual(self.missing("2027-01"), {})

    def test_only_a_location_and_only_some_people(self):
        self.run_december()
        self.save(_2026_12_25={"choice": "libur", "who": {"everyone": False, "site_ids": [str(self.plant.pk)]}})
        self.assertEqual((self.net(self.andi), self.net(self.sari)), (Decimal("2900000"), Decimal("3000000")))
        self.assertEqual(self.row(XMAS)["event"]["who"], "Lokasi Plant")
        self.save(_2026_12_25={"choice": "libur", "who": {"everyone": True}})
        self.assertEqual(self.net(self.andi), Decimal("3000000"))
        self.save(400, _2026_12_25={"choice": "libur", "who": {"everyone": False}})
        other = Site.objects.create(organization=Organization.objects.create(name="PT Lain"), name="X")
        self.save(400, _2026_12_25={"choice": "libur", "who": {"everyone": False, "site_ids": [str(other.pk)]}})

    # ── together with Kejadian ──
    def kejadian(self, start, end, reason, **k):
        r = self.client.post(EVENTS, {"start": start, "end": end, "kind": "libur", "reason": reason, "everyone": True, **k}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["event"]["id"]

    def test_a_kejadian_entered_by_hand_counts_and_is_not_doubled(self):
        pk = self.kejadian(XMAS, XMAS, "Natal")                                      # what HR does before this page exists
        self.assertEqual((self.missing(), self.row(XMAS)["choice"]), ({}, "libur"))
        self.save(_2026_12_25="libur")
        self.assertEqual((CompanyEvent.objects.count(), str(HolidayDecision.objects.get().event_id)), (1, pk))
        self.client.delete(f"{EVENTS}{pk}/")                                          # deleted there: asked again
        self.assertEqual((list(self.missing()), self.row(XMAS)["choice"]), ([XMAS], None))

    def test_a_long_kejadian_is_changed_in_kejadian(self):
        self.kejadian("2026-12-24", "2026-12-28", "Libur akhir tahun")
        d = self.save(400, _2026_12_25="masuk")
        self.assertIn("Libur akhir tahun", d["message"])
        self.assertIn("Absensi → Kejadian", d["message"])

    def test_a_moved_holiday_stays_answered(self):
        self.save(_2027_01_05="libur")
        pk = CompanyEvent.objects.get().pk
        self.client.patch(f"{EVENTS}{pk}/", {"start": "2027-01-06", "end": "2027-01-06"}, format="json")
        r = self.row(ISRA, 2027)
        self.assertEqual((r["choice"], r["moved"], r["event"]["start"]), ("libur", True, "2027-01-06"))
        self.assertNotIn(ISRA, self.missing("2027-01"))

    def test_own_days_off_are_listed(self):
        self.kejadian("2026-12-28", "2026-12-28", "HUT perusahaan")
        self.save(_2026_12_25="libur")
        self.assertEqual([x["reason"] for x in self.client.get(URL, {"year": 2026}).data["own"]], ["HUT perusahaan"])

    # ── safety ──
    def test_a_locked_payroll_never_changes_and_nothing_is_half_saved(self):
        run = self.run_december()
        PayRun.objects.filter(pk=run.pk).update(status=PayRun.Status.LOCKED)
        self.assertEqual(self.missing(), {})                                          # nothing HR could still do
        d = self.save(400, _2026_12_25="libur", _2027_01_01="libur")
        self.assertEqual([p["key"] for p in d["problems"]], [XMAS])
        self.assertIn("sudah dikunci", d["message"])
        self.assertEqual((CompanyEvent.objects.count(), HolidayDecision.objects.count()), (0, 0))
        self.assertEqual(self.net(self.andi), Decimal("2900000"))
        self.assertEqual(self.row(XMAS)["locked"], "Payroll Desember 2026")

    def test_leave_on_a_holiday_gives_the_day_back(self):
        leave = LeaveRequest.objects.create(organization=self.org, employee=self.andi, kind="annual", status="approved",
                                            start_date=date(2027, 1, 4), end_date=date(2027, 1, 6), days=3)
        self.save(_2027_01_05="libur")
        leave.refresh_from_db()
        self.assertEqual(leave.days, 2)

    def test_the_open_periods_without_a_month(self):
        self.run_december()
        d = self.client.get(MISSING).data
        self.assertEqual([(m["key"], m["no_data"]) for m in d["missing"]], [(XMAS, 2), (NEW_YEAR, None), (ISRA, None)])

    def test_bad_input_and_who_may(self):
        for body in ({}, {"answers": {}}, {"answers": {XMAS: {"choice": "x"}}}, {"answers": {"2026-12-26": {"choice": "libur"}}}, {"answers": 3}):
            self.assertEqual(self.client.post(URL, body, format="json").status_code, 400, body)
        self.assertEqual(self.client.get(URL, {"year": "abc"}).data["year"], 2026)
        self.assertEqual(self.client.get(URL, {"year": 2040}).data["year"], 2027)
        OrganizationMembership.objects.filter(user=self.hr).update(role="staff")
        self.client.force_authenticate(CustomUser.objects.get(pk=self.hr.pk))
        for url in (URL, MISSING):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(URL, {"answers": {XMAS: {"choice": "libur"}}}, format="json").status_code, 403)

    def test_one_company_never_sees_another(self):
        self.save(_2026_12_25="libur")
        other = Organization.objects.create(name="PT Lain")
        hr = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="HR Lain")
        OrganizationMembership.objects.create(organization=other, user=hr, role="hr")
        self.client.force_authenticate(hr)
        self.assertIsNone(self.row(XMAS)["choice"])
