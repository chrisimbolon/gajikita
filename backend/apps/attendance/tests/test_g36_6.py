"""
G36-6 (20 Des 2026): lupa finger for a day whose machine file isn't in yet says "wait", not "no tap at all". Made-up
company of test_g25_5b2 ("now" is 26 Okt 2026 10:00, Andi is the atasan of Budi, who has no taps on 7 and 8 Okt), here
with a finger machine.
"""
from datetime import date, datetime

from django.test import SimpleTestCase

from apps.attendance import forgot_rules as F
from apps.attendance.models import AttendanceDay, ClockEvent
from apps.attendance.tests import test_g25_5b2 as base
from apps.payroll.models import PayrollSettings
from apps.payroll.tests.test_payrun import at

CHECK = "/api/worker/forgot/check/"
D7 = date(2026, 10, 7)
WAIT = "Data mesin finger baru sampai 6 Okt. Tunggu data berikutnya, lalu ajukan lagi."


class TextTests(SimpleTestCase):
    def test_the_words(self):
        self.assertEqual(F.no_data_text(date(2026, 10, 6)), WAIT)
        self.assertNotIn("HR", WAIT)
        self.assertIn("tidak ada tap sama sekali", F.day_problem(F.OUT, datetime(2026, 10, 7, 17), None, None))


class NoDataTests(base.ForgotApiTests):
    def machine(self, imported, last):
        """Budi's taps come from a machine file imported on that day; nothing after `last`."""
        AttendanceDay.objects.filter(employee=self.budi, date__gt=last).delete()
        ClockEvent.objects.filter(employee=self.budi).update(source="fingerprint", received_at=at(imported, 9))

    def check(self, d, time="17:00"):
        self.as_(self.budi)
        r = self.client.get(CHECK, {"date": d.isoformat(), "kind": "out", **({"time": time} if time else {})})
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_a_day_after_the_last_file_waits(self):
        self.machine(date(2026, 10, 10), date(2026, 10, 6))
        for d, t in ((D7, "17:00"), (D7, None), (base.TODAY, "17:00"), (base.TODAY, None)):       # also today, any time
            c = self.check(d, t)
            self.assertEqual((c["problem"], c["no_data"], c["no_tap"]), (WAIT, True, False), (d, t))
        r = self.ask(d=D7)
        self.assertEqual((r.status_code, r.data["message"]), (400, WAIT))                         # the same words
        AttendanceDay.objects.create(organization=self.org, employee=self.budi, date=D7, shift=self.shift,
                                     decision="rejected")                                         # HR decided: known
        self.assertEqual((self.check(D7)["no_data"], self.check(D7)["no_tap"]), (False, True))

    def test_a_day_inside_the_file_has_really_no_tap(self):
        self.machine(date(2026, 10, 26), date(2026, 10, 24))
        c = self.check(D7)
        self.assertEqual((c["no_data"], c["no_tap"]), (False, True))
        self.assertIn("tidak ada tap sama sekali", c["problem"])
        c = self.check(base.DAY)                                                                  # one tap: as before
        self.assertEqual((c["problem"], c["first_in"], c["no_data"], c["no_tap"]), (None, "07:55", False, False))
        self.assertEqual(self.ask().status_code, 201)

    def test_without_a_machine_or_in_a_closed_period_nothing_changes(self):
        c = self.check(D7)
        self.assertEqual((c["no_data"], c["no_tap"]), (False, True))
        self.machine(date(2026, 10, 10), date(2026, 10, 6))
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=26, ask_days_after=0)
        c = self.check(D7)
        self.assertIn("sudah selesai", c["problem"])
        self.assertEqual((c["no_data"], c["no_tap"]), (False, False))


for _name in [n for n in dir(base.ForgotApiTests) if n.startswith("test_")]:
    setattr(NoDataTests, _name, None)
