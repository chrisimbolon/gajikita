"""
G24-4 (29 Nov 2026) — the SPL page shows lembur the way the payroll pays it (each day rounded, DKCB blok 15/45; a rest
day on a flat rate as "hari libur"), like "Siap gajian?" and the Lembur page. The UU 4 h / 18 h check keeps the
minutes before rounding. Made-up people and times.
"""
from datetime import date

from django.test import SimpleTestCase

from apps.attendance import spl as S
from apps.payroll.engine import FLAT, HALF_DOWN, NEAREST_HALF, PP35
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_g17_e3 as e3


class PaidTimeTests(SimpleTestCase):
    def test_blok_15_45_per_day(self):
        # 2 j 37 -> 2 j 30, 6 j 15 -> 6 j, 3 j 12 -> 3 j (each day on its own, never the month's total)
        self.assertEqual(S.paid_time([(157, False), (375, False), (192, False)], FLAT, HALF_DOWN), (150 + 360 + 180, 0))

    def test_a_flat_rest_day_is_a_day_not_hours(self):
        self.assertEqual(S.paid_time([(544, True), (153, True), (120, False)], FLAT, HALF_DOWN), (120, 2))

    def test_pp35_pays_the_minutes(self):
        self.assertEqual(S.paid_time([(157, False), (544, True)], PP35, HALF_DOWN), (157 + 544, 0))

    def test_nothing_and_rounding_twice(self):
        self.assertEqual(S.paid_time([(0, False), (None, True), (10, False)], FLAT, HALF_DOWN), (0, 0))
        once, _ = S.paid_time([(256, False)], FLAT, NEAREST_HALF)
        self.assertEqual(S.paid_time([(once, False)], FLAT, NEAREST_HALF), (once, 0))


class SplPageTests(e3.SplLogTests):
    def test_the_page_gets_the_rules_and_the_rest_day_flags(self):
        PayrollSettings.objects.filter(organization=self.org).update(overtime_rounding=HALF_DOWN)
        page = self.client.get(e3.URL, {"month": "2026-10"}).data
        self.assertEqual((page["rules"]["overtime_mode"], page["rules"]["overtime_rounding"]), (FLAT, HALF_DOWN))
        self.assertEqual([(u["date"], u["minutes"], u["rest_day"]) for u in page["unmatched"]],
                         [(date(2026, 10, 15).isoformat(), 120, False)])
        s = page["summary"]
        people = {p["employee"]["full_name"]: p for p in s["by_person"]}
        # blok 15/45: 276 -> 270, 256 -> 270, 337 -> 330; the 4-hour check still sees 276 / 256 / 337
        self.assertEqual((people["Andi"]["minutes"], people["Andi"]["rest_days"]), (870, 0))
        self.assertEqual(people["Andi"]["long_days"], ["2026-10-03", "2026-10-15", "2026-10-17"])
        self.assertEqual((s["total_rest_days"], s["no_spl_minutes"], s["no_spl_rest_days"]), (0, 120, 0))


for _name in [n for n in dir(e3.SplLogTests) if n.startswith("test_")]:
    setattr(SplPageTests, _name, None)
