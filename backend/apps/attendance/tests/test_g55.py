"""
G55 (2 Jan 2027): Ringkasan per pay period for a company whose taps come by machine file. Before the file is in nobody is
"Tidak hadir" and nothing is "beres"; once it is in, everything odd of the whole period shows, not only the last 7 days.
Made-up people; period 26-25, today 2 Jan 2027 unless a test says otherwise.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from rest_framework.test import APITestCase

from apps.attendance import period_summary as P
from apps.attendance.models import AttendanceDay, AttendanceSettings, ClockEvent, FingerprintMachine
from apps.authentication.models import CustomUser
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll.models import PayRun
from apps.sites.models import Shift

WIB = ZoneInfo("Asia/Jakarta")
D = date
SUMMARY, PERIOD = "/api/hr/summary/", "/api/hr/summary/period/"
DAILY, CHECK, LOG = "/api/hr/attendance/daily/", "/api/hr/attendance/checklist/", "/api/hr/attendance/log/"


def days(a, b):
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


class PeriodSummaryTests(APITestCase):
    def setUp(self):
        self.on(D(2027, 1, 2), 12)
        self.org = Organization.objects.create(name="PT Contoh")
        self.hr = CustomUser.objects.create_user(email="hr@contoh.id", password="Pass-12345!", full_name="Hr Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="owner")
        self.client.force_authenticate(self.hr)
        self.shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17),
                                          working_days="123456")
        self.eko, self.sari, self.tono = [
            Employee.objects.create(organization=self.org, employee_no=f"C-{i}", full_name=n, join_date=D(2026, 1, 5),
                                    default_shift=self.shift, base_rate=Decimal("4690000"), fixed_allowance=Decimal("0"))
            for i, n in enumerate(["Eko", "Sari", "Tono"], 1)]

    def on(self, d, hour=12):
        p = mock.patch("django.utils.timezone.now", return_value=datetime(d.year, d.month, d.day, hour, tzinfo=WIB))
        p.start()
        self.addCleanup(p.stop)

    def tap(self, emp, d, come=time(7, 55), go=time(17, 2), source="fingerprint", received=None, machine=None):
        day, _ = AttendanceDay.objects.get_or_create(organization=emp.organization, employee=emp, date=d,
                                                     defaults={"shift": emp.default_shift})
        for kind, t in (("in", come), ("out", go)):
            if t:
                when = datetime.combine(d, t, tzinfo=WIB)
                got = datetime.combine(received, time(9), tzinfo=WIB) if received else when
                ClockEvent.objects.create(organization=emp.organization, day=day, employee=emp, kind=kind, source=source,
                                          occurred_at=when, received_at=got, machine=machine)
        return day

    def file(self, a, b, received, skip=(), people=None):
        """A machine file: everyone taps on time on every working day, except skip = {(employee, date)}."""
        for emp in people or (self.eko, self.sari, self.tono):
            for d in days(a, b):
                if d.isoweekday() < 7 and (emp, d) not in skip:
                    self.tap(emp, d, received=received)

    def december(self, **kw):
        self.file(D(2026, 11, 26), D(2026, 12, 25), D(2026, 12, 26), **kw)

    def run_(self, end=D(2026, 12, 25), status="draft"):
        return PayRun.objects.create(organization=self.org, name="Payroll Desember 2026", period_start=D(2026, 11, 26),
                                     period_end=end, status=status)

    def get(self, url, **params):
        r = self.client.get(url, params)
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        return r.data

    def period(self, month):
        return self.get(PERIOD, month=month)["period"]

    def lines(self, rows):
        return {x["key"]: (x["count"], x["people"]) for x in rows}

    # ── before the file ──

    def test_before_the_file_nobody_is_accused_and_december_comes_first(self):
        self.december(skip={(self.sari, D(2026, 12, 9))})
        run = self.run_()
        s = self.get(SUMMARY)
        a = s["attendance"]
        self.assertEqual((a["mode"], a["last_data_text"]), ("file", "25 Des"))
        self.assertEqual([(p["month"], p["has_data"], p["over"]) for p in a["periods"]],
                         [("2026-12", True, True), ("2027-01", False, False)])
        self.assertEqual(a["periods"][0]["run"], {"id": str(run.pk), "name": "Payroll Desember 2026", "locked": False})
        self.assertEqual((a["periods"][1]["day_no"], a["periods"][1]["days"], a["periods"][1]["dates"]),
                         (8, 31, "26 Des – 25 Jan"))
        self.assertEqual((s["counters"]["absent"], s["counters"]["no_data"]), (0, 3))
        self.assertEqual(s["overtime"]["month"], "2026-12")                          # the period HR works on
        jan = self.period("2027-01")
        self.assertEqual((jan["state"], jan["decide"], jan["rules"]), ("empty", [], []))

        rows = {r["employee"]["full_name"]: r for r in self.get(DAILY, date="2027-01-02")["rows"]}
        self.assertEqual({(r["status"], r["status_label"], tuple(r["tags"])) for r in rows.values()},
                         {("not_yet", "Belum ada data", ("no_data",))})
        real = {r["employee"]["full_name"]: r["status"] for r in self.get(DAILY, date="2026-12-09")["rows"]}
        self.assertEqual((real["Sari"], real["Eko"]), ("absent", "on_time"))         # the file has that day: really absent
        sunday = self.get(DAILY, date="2026-12-27")["rows"]
        self.assertEqual({r["status"] for r in sunday}, {"day_off"})
        ahead = self.get(DAILY, date="2027-01-04")["rows"]
        self.assertEqual({r["status_label"] for r in ahead}, {"Belum masuk"})        # the future is not "data missing"

    def test_the_holiday_reminder_accuses_nobody_either(self):
        self.december(skip={(self.sari, D(2026, 12, 25))})
        seen = lambda: {m["date"]: (m["absent"], m["worked"], m["no_data"])
                        for month in ("2026-12", "2027-01")
                        for m in self.get("/api/hr/holidays/missing/", month=month)["missing"]}
        self.assertEqual(seen(), {"2026-12-25": (1, 2, 0), "2027-01-01": (0, 0, 3), "2027-01-05": (None, None, None),
                                  **{k: v for k, v in seen().items() if k > "2027-01-05"}})
        self.file(D(2026, 12, 26), D(2027, 1, 1), D(2027, 1, 2), skip={(self.sari, D(2027, 1, 1))})
        self.assertEqual(seen()["2027-01-01"], (1, 2, 0))                            # the file is in: really not there

    def test_what_hr_decided_or_corrected_stays(self):
        self.december()
        mk = lambda emp, **kw: AttendanceDay.objects.create(organization=self.org, employee=emp, date=D(2027, 1, 2),
                                                            shift=self.shift, **kw)
        mk(self.eko, decision="rejected")
        mk(self.sari, hr_in=datetime(2027, 1, 2, 8, tzinfo=WIB))
        rows = {r["employee"]["full_name"]: r for r in self.get(DAILY, date="2027-01-02")["rows"]}
        self.assertEqual((rows["Eko"]["status"], rows["Sari"]["first_in"], rows["Sari"]["tags"] == ["no_data"],
                          rows["Tono"]["tags"]), ("rejected", "08:00", False, ["no_data"]))

    def test_half_a_file_is_not_forgot_to_tap(self):
        self.december()
        self.on(D(2027, 1, 2), 23)
        self.tap(self.eko, D(2027, 1, 2), go=None, received=D(2027, 1, 2))           # the file was taken at 9 that morning
        r = next(r for r in self.get(DAILY, date="2027-01-02")["rows"] if r["employee"]["full_name"] == "Eko")
        self.assertEqual((r["status_label"], r["first_in"], r["needs_review"]), ("Data belum lengkap", "07:55", False))

    def test_an_old_file_still_accuses_nobody_today(self):
        self.december()
        self.on(D(2027, 3, 20))                                                      # 85 days later
        self.assertEqual(self.get(SUMMARY)["counters"]["absent"], 0)

    def test_a_locked_december_steps_aside(self):
        self.december()
        run = self.run_()
        PayRun.objects.filter(pk=run.pk).update(status="locked")
        self.assertEqual([p["month"] for p in self.get(SUMMARY)["attendance"]["periods"]], ["2027-01"])
        dec = self.period("2026-12")
        self.assertEqual((dec["state"], dec["decide"], dec["rules"]), ("locked", [], []))

    def test_an_older_draft_is_not_forgotten(self):
        self.december()
        mk = lambda name, a, b, status="draft", org=None: PayRun.objects.create(
            organization=org or self.org, name=name, period_start=a, period_end=b, status=status)
        nov = mk("Payroll November 2026", D(2026, 10, 26), D(2026, 11, 25))
        sep = mk("Payroll September 2026", D(2026, 8, 26), D(2026, 9, 25))
        mk("Payroll Oktober 2026", D(2026, 9, 26), D(2026, 10, 25), "locked")
        mk("Tetangga", D(2026, 9, 26), D(2026, 10, 25), org=Organization.objects.create(name="PT Tetangga"))
        dec = self.run_()                                                            # has its own card
        old = lambda: [(d["id"], d["name"]) for d in self.get(SUMMARY)["attendance"]["old_drafts"]]
        want = [(str(nov.pk), "Payroll November 2026"), (str(sep.pk), "Payroll September 2026")]
        self.assertEqual(old(), want)
        PayRun.objects.filter(pk=dec.pk).update(status="locked")                     # its card goes, the older ones stay
        self.assertEqual(old(), want)
        PayRun.objects.filter(pk__in=[nov.pk, sep.pk]).update(status="locked")
        self.assertEqual(old(), [])

    def test_a_missing_december_is_asked_for(self):
        self.file(D(2026, 10, 26), D(2026, 11, 25), D(2026, 11, 26))
        periods = self.get(SUMMARY)["attendance"]["periods"]
        self.assertEqual([(p["month"], p["has_data"], p["over"]) for p in periods],
                         [("2026-12", False, True), ("2027-01", False, False)])

    # ── who taps how ──

    def test_a_phone_company_keeps_today(self):
        for d in days(D(2026, 12, 28), D(2027, 1, 2)):
            self.tap(self.eko, d, source="app")
        s = self.get(SUMMARY)
        self.assertEqual((s["attendance"]["mode"], s["attendance"]["periods"]), ("phone", []))
        self.assertEqual((s["present"], s["counters"]["absent"], s["counters"]["no_data"]), (1, 2, 0))
        self.assertEqual(s["overtime"]["month"], "2027-01")

    def test_both_today_is_only_who_taps_on_the_phone(self):
        self.december(people=(self.eko, self.sari))
        self.tap(self.tono, D(2026, 12, 30), source="app")
        s = self.get(SUMMARY)
        self.assertEqual((s["attendance"]["mode"], s["attendance"]["phone_people"]), ("mixed", 1))
        self.assertEqual([(r["employee"]["full_name"], r["status"]) for r in s["today"]], [("Tono", "absent")])
        self.assertEqual((s["today_total"], s["counters"]["absent"], s["counters"]["no_data"]), (1, 1, 0))
        rows = {r["employee"]["full_name"]: r["status_label"] for r in self.get(DAILY, date="2027-01-02")["rows"]}
        self.assertEqual(rows, {"Tono": "Tidak hadir", "Eko": "Belum ada data", "Sari": "Belum ada data"})

    def test_the_latest_tap_says_how_somebody_taps(self):
        self.tap(self.eko, D(2026, 12, 10), source="app")                            # tried the phone once...
        self.december()                                                              # ...and uses the machine
        self.assertEqual(self.get(SUMMARY)["attendance"]["mode"], "file")
        self.tap(self.eko, D(2026, 12, 30), source="app")
        self.assertEqual(self.get(SUMMARY)["attendance"]["mode"], "mixed")
        cfg = AttendanceSettings.for_org(self.org)                                   # «Absen lewat HP» off: not live any more
        cfg.phone_clock = False
        cfg.save()
        self.assertEqual(self.get(SUMMARY)["attendance"]["mode"], "file")

    def test_a_company_that_moved_to_the_phone(self):
        self.december()
        for d in days(D(2027, 3, 1), D(2027, 3, 20)):
            self.tap(self.eko, d, source="app")
        self.on(D(2027, 3, 20))
        self.assertEqual(self.get(SUMMARY)["attendance"]["mode"], "phone")

    def test_a_new_company_and_its_neighbour(self):
        other = Organization.objects.create(name="PT Tetangga")
        o = Employee.objects.create(organization=other, employee_no="T-1", full_name="Umar", join_date=D(2026, 1, 5))
        self.tap(o, D(2026, 12, 30), source="app")
        self.tap(o, D(2026, 12, 1))
        PayRun.objects.create(organization=other, name="x", period_start=D(2026, 11, 26), period_end=D(2026, 12, 25))
        s = self.get(SUMMARY)
        self.assertEqual((s["attendance"]["mode"], s["attendance"]["last_data"], s["counters"]["absent"]), ("none", None, 0))
        self.assertEqual([(p["month"], p["run"]) for p in s["attendance"]["periods"]], [("2027-01", None)])
        AttendanceDay.objects.create(organization=self.org, employee=self.eko, date=D(2026, 12, 30), shift=self.shift,
                                     hr_in=datetime(2026, 12, 30, 8, tzinfo=WIB))
        self.assertEqual(self.get(SUMMARY)["attendance"]["mode"], "phone")           # HR types the hours: as it was

    # ── after the file ──

    def test_everything_of_the_whole_period_shows_and_matches_the_pages(self):
        self.december(skip={(self.sari, D(2026, 12, 9)), (self.eko, D(2026, 12, 1)), (self.eko, D(2026, 12, 2)),
                            (self.tono, D(2026, 12, 3))})
        self.tap(self.eko, D(2026, 12, 1), come=time(8, 40))                         # a month ago: far past "7 hari"
        self.tap(self.eko, D(2026, 12, 2), go=time(20, 0))
        self.tap(self.tono, D(2026, 12, 3), go=None)
        self.run_()
        p = self.period("2026-12")
        ck, log = self.get(CHECK, month="2026-12"), self.get(LOG, month="2026-12")
        self.assertEqual(p["state"], "decide")
        self.assertEqual(self.lines(p["decide"]), {"overtime": (1, 1)})
        rules = self.lines(p["rules"])
        self.assertEqual({k: rules[k] for k in ("missing", "late", "absent")},
                         {"missing": (1, 1), "late": (1, 1), "absent": (1, 1)})
        self.assertEqual((rules["missing"][0], rules["late"][0], p["decide"][0]["count"]),
                         (ck["missing"]["open"], ck["late"]["open"], ck["overtime"]["open_days"]))
        self.assertEqual(rules["absent"], (log["absent"]["summary"]["days"], log["absent"]["summary"]["people"]))
        self.assertEqual((p["until_text"], p["filled"], p["missing"], p["run"]["locked"]), ("25 Des", 100, None, False))
        self.assertEqual(self.get(SUMMARY)["review"]["count"], 0)                    # what the old card would have said

    def test_a_late_day_hr_settled_is_not_asked_again(self):
        self.december(skip={(self.eko, D(2026, 12, 1)), (self.sari, D(2026, 12, 1))})
        a = self.tap(self.eko, D(2026, 12, 1), come=time(8, 40))
        self.tap(self.sari, D(2026, 12, 1), come=time(8, 40))
        self.assertEqual(self.lines(self.period("2026-12")["rules"])["late"], (2, 2))
        AttendanceDay.objects.filter(pk=a.pk).update(late_confirmed=True)
        self.assertEqual(self.lines(self.period("2026-12")["rules"])["late"], (1, 1))

    def test_ready_only_when_the_data_is_complete(self):
        self.december()
        p = self.period("2026-12")
        self.assertEqual((p["state"], p["decide"], p["missing"], p["filled"]), ("ready", [], None, 100))

        ClockEvent.objects.filter(day__date=D(2026, 12, 25)).delete()                # the last day is everybody's day off:
        AttendanceDay.objects.filter(date=D(2026, 12, 25)).delete()                  # nothing is missing
        Shift.objects.filter(pk=self.shift.pk).update(working_days="12346")
        p = self.period("2026-12")
        self.assertEqual((p["missing"], p["until_text"], p["filled"]), (None, "24 Des", 100))
        Shift.objects.filter(pk=self.shift.pk).update(working_days="123456")

        ClockEvent.objects.filter(day__date__gt=D(2026, 12, 20)).delete()
        AttendanceDay.objects.filter(date__gt=D(2026, 12, 20)).delete()
        p = self.period("2026-12")                                                   # 20 Des is a Sunday
        self.assertEqual((p["state"], p["until_text"], p["missing"]["text"]), ("incomplete", "19 Des", "21–25 Des"))
        self.on(D(2027, 2, 20))                                                      # the payroll's warning stops after 45
        p = self.period("2026-12")                                                   # days; "siap" must not take its place
        self.assertEqual(p["state"], "incomplete")
        self.assertNotIn("absent", self.lines(p["rules"]))                           # and those days still accuse nobody

    def test_nobody_tapped_on_the_last_day(self):
        self.file(D(2026, 11, 26), D(2026, 12, 24), D(2026, 12, 26))                 # a file of the 26th, and no tap on the 25th
        p = self.period("2026-12")
        self.assertEqual((p["state"], p["missing"]), ("incomplete", {"text": "25 Des", "people": 3, "after": True}))
        self.client.post("/api/hr/holidays/", {"answers": {"2026-12-25": {"choice": "libur"}}}, format="json")
        self.assertEqual(self.period("2026-12")["state"], "ready")                   # it was a day off: nothing is missing

    def test_one_machine_behind(self):
        office = FingerprintMachine.objects.create(organization=self.org, name="Kantor")
        self.december(people=(self.eko, self.sari), skip={(self.eko, D(2026, 12, 23))})
        for d in days(D(2026, 11, 26), D(2026, 12, 18)):
            if d.isoweekday() < 7:
                self.tap(self.tono, d, received=D(2026, 12, 19), machine=office)
        p = self.period("2026-12")
        self.assertEqual((p["state"], p["until_text"], p["missing"]), ("incomplete", "18 Des", {"text": "19–25 Des", "people": 1, "after": True}))
        self.assertEqual(self.lines(p["rules"])["absent"], (1, 1))                   # Eko's 23 Des is known, Tono's days not

    def test_a_weekly_file_in_the_middle_of_the_period(self):
        self.december()
        self.file(D(2026, 12, 26), D(2026, 12, 31), D(2027, 1, 1))
        p = self.period("2027-01")
        self.assertEqual((p["state"], p["until_text"], p["over"], p["decide"]), ("running", "31 Des", False, []))
        self.assertNotIn("absent", self.lines(p["rules"]))                           # 1 and 2 Jan: not in the file yet
        self.assertTrue(0 < p["filled"] < 30)

    def test_a_waiting_leave_is_not_ready(self):
        from apps.leave.models import LeaveRequest
        self.december()
        LeaveRequest.objects.create(organization=self.org, employee=self.eko, kind="annual", start_date=D(2026, 12, 21),
                                    end_date=D(2026, 12, 21), status="pending")
        p = self.period("2026-12")
        self.assertEqual((p["state"], self.lines(p["decide"])), ("decide", {"leave": (1, None)}))

    def test_a_period_of_a_calendar_month_and_a_wrong_month(self):
        from apps.payroll.models import PayrollSettings
        cfg = PayrollSettings.for_org(self.org)
        cfg.period_start_day = 1
        cfg.save()
        self.december()
        a = self.get(SUMMARY)["attendance"]["periods"]
        self.assertEqual([(p["month"], p["start"], p["end"]) for p in a],
                         [("2026-12", "2026-12-01", "2026-12-31"), ("2027-01", "2027-01-01", "2027-01-31")])
        self.assertEqual(self.period("besok")["month"], "2027-01")

    def test_who_may_read_it(self):
        self.client.force_authenticate(CustomUser.objects.create_user(email="w@contoh.id", password="Pass-12345!",
                                                                      full_name="Worker", role="employee"))
        self.assertEqual(self.client.get(PERIOD).status_code, 403)

    def test_no_names_and_no_money(self):
        self.december(skip={(self.sari, D(2026, 12, 9))})
        text = str(self.period("2026-12"))
        for word in ("Sari", "Eko", "Tono", "Rp", "4690000", "rupiah"):
            self.assertNotIn(word, text)

    def test_source_is_asked_per_company(self):
        self.december()
        other = Organization.objects.create(name="PT Tetangga")
        self.assertEqual((P.source(self.org, D(2027, 1, 2))[0], P.source(other, D(2027, 1, 2))[0]), ("file", "none"))
