"""
G24-2 (29 Nov 2026) — "Lembur dibayar" shows what the payroll pays: "Siap gajian?" sends the company's overtime mode,
rounding and rest-day rate, and the pages round the same way as the payroll engine (blok 15/45 for DKCB).
Made-up company (test_checklist's).
"""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.attendance.tests import test_checklist as base
from apps.payroll.engine import HALF_DOWN, NEAREST_HALF, round_overtime
from apps.payroll.models import PayrollSettings


class RoundingTests(SimpleTestCase):
    def test_blocks_and_rounding_twice_changes_nothing(self):
        # the same table as frontend/lib/overtimeInput.paidMinutes
        self.assertEqual([round_overtime(m, HALF_DOWN) for m in (0, 15, 16, 45, 46, 157, 375, 192)],
                         [0, 0, 30, 30, 60, 150, 360, 180])
        self.assertEqual([round_overtime(m, NEAREST_HALF) for m in (14, 15, 44, 45)], [0, 30, 30, 60])
        for mode in (HALF_DOWN, NEAREST_HALF):
            for m in range(0, 24 * 60):
                once = round_overtime(m, mode)
                self.assertEqual(round_overtime(once, mode), once)   # paying the rounded box = the same rupiah


class RulesTests(base.ChecklistTests):
    def test_the_page_gets_the_rounding(self):
        PayrollSettings.objects.filter(organization=self.org).update(
            overtime_mode="flat", overtime_rounding=HALF_DOWN, flat_rest_day=Decimal("120000"))
        rules = self.get()["rules"]
        self.assertEqual((rules["overtime_mode"], rules["overtime_rounding"], Decimal(rules["rest_day_rate"])),
                         ("flat", HALF_DOWN, Decimal("120000")))
        PayrollSettings.objects.filter(organization=self.org).update(overtime_mode="pp35")
        self.assertIsNone(self.get()["rules"]["rest_day_rate"])                  # PP 35: no flat day rate


for _name in [n for n in dir(base.ChecklistTests) if n.startswith("test_")]:
    setattr(RulesTests, _name, None)
