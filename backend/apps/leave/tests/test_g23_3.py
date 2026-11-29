"""
G23-3 (29 Nov 2026) — a paid ½-day cuti ("½ hari cuti dibayar", set by HR on the day) takes ½ day of the year's cuti
tahunan (Anthony, 27 Nov visit, F9 d). The phone, HR and the slip show 11,5. Made-up people.
"""
from datetime import date

from django.test import SimpleTestCase

from apps.attendance.models import AttendanceDay
from apps.leave import rules
from apps.leave.services import annual_balance, tidy_days
from apps.leave.tests import test_leave_api as base


class TidyTests(SimpleTestCase):
    def test_whole_days_stay_whole(self):
        self.assertEqual([tidy_days(x) for x in (12, 12.0, 11.5, 0)], [12, 12, 11.5, 0])
        self.assertIsInstance(tidy_days(11.0), int)

    def test_the_message_uses_a_comma(self):
        errors = rules.check_request(kind=rules.ANNUAL, special_reason="", start=date(2026, 12, 7),
                                     end=date(2026, 12, 7), days=1, annual_left=0.5, today=date(2026, 11, 29),
                                     by_worker=True)
        self.assertIn("Sisa cuti tahunan 0,5 hari", errors["end_date"])


class HalfDayLeaveTests(base.LeaveApiTests):
    def half(self, emp, d, kind="paid"):
        return AttendanceDay.objects.create(organization=self.org, employee=emp, date=d, decision="approved",
                                            waive_late=True, half_day_leave=kind)

    def test_paid_half_days_take_annual_leave(self):
        self.half(self.budi, date(2026, 11, 3))
        bal = annual_balance(self.budi, date(2026, 11, 29))
        self.assertEqual((bal["used"], bal["left"]), (0.5, 11.5))
        self.half(self.budi, date(2026, 11, 4))
        self.assertEqual(annual_balance(self.budi, date(2026, 11, 29))["left"], 11)    # two halves = one day
        self.as_(self.budi)
        annual = self.client.get(base.MINE).data["annual"]
        self.assertEqual((annual["used"], annual["left"]), (1, 11))

    def test_unpaid_half_days_and_other_years_do_not(self):
        self.half(self.budi, date(2026, 11, 3), kind="unpaid")                          # pay cut instead
        self.half(self.budi, date(2025, 12, 3))                                          # last year's cuti
        self.assertEqual(annual_balance(self.budi, date(2026, 11, 29))["left"], 12)

    def test_leave_can_still_be_asked_with_half_a_day_gone(self):
        self.half(self.budi, date(2026, 11, 10))
        bal = annual_balance(self.budi, date(2026, 11, 29))
        self.assertEqual(bal["left"], 11.5)
        r = self.ask(self.budi)                                          # Mon 2 - Sat 7 Nov: 6 working days, fine
        self.assertEqual(r.status_code, 201, r.data)


for _name in [n for n in dir(base.LeaveApiTests) if n.startswith("test_")]:
    setattr(HalfDayLeaveTests, _name, None)
