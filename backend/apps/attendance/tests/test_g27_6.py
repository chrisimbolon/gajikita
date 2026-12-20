"""
G27-6 (6 Des 2026): "Hari saya" on the worker's phone home: the pay period, my days with the same codes as HR's
Rekap (from the payroll's own loop), a missing tap opens Lupa finger, no rupiah, and days the machine file doesn't
cover yet are grey ("Belum ada data mesin"), never red. Made-up company and people (test_payrun's PT Beton Bintan
through test_g25_5b2: today Mon 26 Oct 2026, payroll period = the calendar month, Budi tapped in 07:55 on Thu 22 Oct
and forgot to tap out, Andi is his atasan, Citra has none).
"""
from datetime import date, datetime

from django.test import SimpleTestCase

from apps.attendance import my_days as M
from apps.attendance.models import AttendanceDay, ClockEvent, DutyRequest
from apps.attendance.tests import test_g25_5b2 as base
from apps.payroll.models import PayrollSettings
from apps.payroll.tests.test_payrun import at

URL = "/api/worker/my-days/"


def cell(d, c, fi=None, lo=None, ot=0, otp=0, late=0):
    return {"d": d.isoformat(), "c": c, "l": {"TP": "Tidak absen pulang", "H": "Tepat waktu", "A": "Tidak hadir"}.get(c, c),
            "fi": fi, "lo": lo, "ot": ot, "otp": otp, "late": late}


class PureTests(SimpleTestCase):
    def test_what_the_machine_file_covers(self):
        self.assertIsNone(M.covered_until(None, None))                                   # phone taps only
        self.assertEqual(M.covered_until(date(2026, 11, 27), date(2026, 11, 25)), date(2026, 11, 25))
        self.assertEqual(M.covered_until(date(2026, 12, 4), date(2026, 12, 4)), date(2026, 12, 3))   # the import day
        self.assertEqual(M.period_label(date(2026, 11, 26), date(2026, 12, 25)), "26 Nov – 25 Des 2026")
        self.assertEqual(M.period_label(date(2026, 12, 26), date(2027, 1, 25)), "26 Des 2026 – 25 Jan 2027")

    def test_days(self):
        today = date(2026, 12, 6)
        cells = [cell(date(2026, 12, 2), "H", datetime(2026, 12, 2, 7, 50), datetime(2026, 12, 3, 2, 30), ot=571),
                 cell(date(2026, 12, 3), "TP", datetime(2026, 12, 3, 8, 13)),
                 cell(date(2026, 12, 4), "A"), cell(date(2026, 12, 6), "A"), cell(date(2026, 12, 7), "")]
        half = lambda m: m // 30 * 30
        days = M.shape_days(cells, today, date(2026, 12, 3), True, {}, half)
        by = {x["date"]: x for x in days}
        self.assertEqual((by["2026-12-02"]["out"], by["2026-12-02"]["out_next_day"], by["2026-12-02"]["overtime"]),
                         ("02:30", True, 570))
        self.assertEqual((by["2026-12-03"]["code"], by["2026-12-03"]["fix"]), ("TP", "out"))
        self.assertEqual((by["2026-12-04"]["code"], by["2026-12-04"]["label"], by["2026-12-04"]["no_data"]),
                         ("?", "Belum ada data mesin", True))                             # not red: the file isn't in
        self.assertEqual((by["2026-12-06"]["code"], by["2026-12-06"]["label"]), ("", "Hari ini"))
        self.assertEqual((by["2026-12-07"]["code"], by["2026-12-07"]["future"]), ("", True))
        waiting = {(date(2026, 12, 3), "out"): {"status": "pending", "status_text": "Menunggu", "time": "02:30", "next_day": True}}
        x = {d["date"]: d for d in M.shape_days(cells, today, None, True, waiting, half)}["2026-12-03"]
        self.assertEqual((x["fix"], x["forgot"]["status"]), (None, "pending"))
        closed = {d["date"]: d for d in M.shape_days(cells, today, None, False, {}, half)}["2026-12-03"]
        self.assertIsNone(closed["fix"])
        s = M.summary(days, 7)
        self.assertEqual((s["present"], s["to_fix"], s["overtime"], s["annual_left"]), (1, 1, 570, 7))


class LegendTests(SimpleTestCase):
    def test_every_code_is_explained(self):                                               # G33-5
        from apps.attendance import rekap_codes as R
        words = {x["code"]: x["label"] for x in M.legend()}
        codes = (set(R.CODES.values()) | set(R.LEAVE_CODES.values()) | {R.OUTSIDE, "?"}) - {""}
        self.assertEqual(codes - set(words), set())
        self.assertTrue(all(words.values()))
        self.assertEqual((words["A"], words["L"], words["?"]), ("Tidak hadir", "Libur", "Belum ada data mesin"))
        self.assertIn("Tugas luar", words["DL"])


class MyDaysApiTests(base.ForgotApiTests):
    def get(self, e=None, **q):
        self.as_(e or self.budi)
        r = self.client.get(URL, q)
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        return r.data

    def test_my_period_and_the_missing_tap(self):
        d = self.get()
        p = d["period"]
        self.assertEqual((p["label"], p["current"], p["day_no"], p["days"], p["open"]), ("1 Okt – 31 Okt 2026", True, 26, 31, True))
        day = {x["date"]: x for x in d["days"]}["2026-10-22"]
        self.assertEqual((day["code"], day["in"], day["out"], day["fix"]), ("TP", "07:55", None, "out"))
        self.assertEqual((d["atasan"], d["summary"]["to_fix"]), ("Andi", 1))
        self.assertNotIn("Rp", str(d))                                                    # never rupiah
        for word in ("amount", "rupiah", "salary", "base_rate"):
            self.assertNotIn(word, str(d))

        self.assertEqual(self.ask(at="17:00").status_code, 201)                          # sent: waiting, no button
        day = {x["date"]: x for x in self.get()["days"]}["2026-10-22"]
        self.assertEqual((day["fix"], day["forgot"]["status"]), (None, "pending"))

    def test_a_day_can_be_asked_as_tugas_luar(self):                                      # G36-2
        see = lambda: {x["date"]: x for x in self.get()["days"]}["2026-10-22"]
        self.assertEqual((see()["ask_duty"], see()["duty"]), (True, None))
        r = self.client.post("/api/worker/overtime/dl/", {"start_date": "2026-10-22", "end_date": "2026-10-22",
                                                          "task": "Belanja alat"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((see()["ask_duty"], see()["duty"]["status"], see()["duty"]["task"]), (False, "pending", "Belanja alat"))
        DutyRequest.objects.update(status="rejected")                                     # refused: said so, offered again
        self.assertEqual((see()["ask_duty"], see()["duty"]["status"]), (True, "rejected"))
        self.assertFalse(any(x["ask_duty"] for x in self.get(self.citra)["days"]))        # no atasan

    def test_the_buttons_stay_until_the_companys_last_day_for_asking(self):               # G36-2
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=26, pay_day=5, ask_days_after=0)
        day = lambda: {x["date"]: x for x in self.get(month="2026-10")["days"]}["2026-10-22"]     # 26 Sep - 25 Okt, today 26 Okt
        self.assertEqual((day()["fix"], day()["ask_duty"]), (None, False))
        PayrollSettings.objects.filter(organization=self.org).update(ask_days_after=3)
        self.assertEqual((day()["fix"], day()["ask_duty"]), ("out", True))

    def test_the_calendar_comes_with_its_legend(self):                                    # G33-5
        d = self.get()
        self.assertEqual({x["code"] for x in d["days"]} - {""} - {x["code"] for x in d["legend"]}, set())

    def test_a_late_machine_file_is_grey_not_red(self):
        d20 = date(2026, 10, 20)
        andi_day, _ = AttendanceDay.objects.get_or_create(employee=self.andi, date=d20, defaults={"organization": self.org})
        ClockEvent.objects.create(organization=self.org, day=andi_day, employee=self.andi, kind="in", source="fingerprint",
                                  occurred_at=at(d20, 7, 50), received_at=at(date(2026, 10, 21), 9, 0))
        d = self.get()
        self.assertEqual(d["machine"]["covered_until"], "2026-10-20")
        day = {x["date"]: x for x in d["days"]}["2026-10-22"]
        self.assertEqual((day["code"], day["no_data"], day["fix"]), ("?", True, None))

    def test_no_atasan_no_button_and_an_old_period_is_read_only(self):
        self.assertFalse(self.get(self.citra)["can_fix"])
        old = self.get(month="2026-09")
        self.assertEqual((old["period"]["current"], old["period"]["open"], old["period"]["next"]), (False, False, "2026-10"))
        self.assertTrue(all(x["fix"] is None for x in old["days"]))
        self.assertEqual(self.get(month="2027-03")["period"]["month"], "2026-10")         # never a period to come


for _name in [n for n in dir(base.ForgotApiTests) if n.startswith("test_")]:
    setattr(MyDaysApiTests, _name, None)
