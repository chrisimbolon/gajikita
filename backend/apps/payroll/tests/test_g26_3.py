"""
G26-3 (3 Des 2026): "Isi per hari" — one date, every entitled person, the day's quantity each (DKCB's TM sheet).
A cell is the person's total for the day: added, changed or (emptied) deleted; a day of several tickets or with a
No. DO is never rewritten. Made-up people: test_g26_2's PT Contoh Item ("today" 26 Oct 2026).
"""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.core.models import AuditEntry
from apps.payroll.models import PayRun, ProductionEntry
from apps.payroll.production import plan_day
from apps.payroll.tests import test_g26_2 as base

DAY = "/api/worker/production/day/"
HR_DAY = "/api/hr/production/day/"
D = Decimal


class PlanDayTests(SimpleTestCase):
    def test_add_change_delete_and_leave_alone(self):
        current = {"a": [("x1", D("6.00"), "")], "b": [], "c": [("x3", D("7.00"), "")],
                   "d": [("x4", D("3.00"), ""), ("x5", D("4.00"), "")], "e": [("x6", D("5.00"), "DO-9")]}
        actions, problems = plan_day(current, {"a": D("6.5"), "b": D("12"), "c": D("0"), "d": D("7"), "e": D("6")})
        self.assertEqual(actions, [("change", "a", "x1", D("6.00"), D("6.5")), ("add", "b", D("12")),
                                   ("delete", "c", "x3", D("7.00"))])
        self.assertEqual([(emp, "satu per satu" in m) for emp, m in problems], [("e", True)])   # d unchanged: 3 + 4 = 7
        self.assertEqual(plan_day({"a": [("x1", D("6.00"), "")]}, {"a": D("6"), "b": D("0")}), ([], []))
        _, problems = plan_day({"d": [("x4", D("3"), ""), ("x5", D("4"), "")]}, {"d": D("8")})
        self.assertIn("2 catatan", problems[0][1])


class DayTests(base.ProductionTests):
    def setUp(self):
        super().setUp()
        self.rate["eligible"] = [str(self.riduan.pk), str(self.feny.pk)]               # two drivers this time
        r = self.client.patch(base.SETTINGS, {"piece_rates": [self.rate]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def day(self, rows, status=200, who=None, url=DAY, date="2026-10-20"):
        self.as_(who or self.feny)
        r = self.client.post(url, {"code": "bongkar_semen", "date": date,
                                   "rows": [{"employee": str(e.pk), "quantity": q} for e, q in rows]}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def qty(self, e):
        return [x.quantity for x in ProductionEntry.objects.filter(employee=e).order_by("created_at")]

    def test_a_whole_day_at_once(self):
        d = self.day([(self.riduan, "6,5"), (self.feny, "12")])
        self.assertIn("2 perubahan", d["message"])
        self.assertEqual((self.qty(self.riduan), self.qty(self.feny)), ([D("6.50")], [D("12.00")]))
        self.assertEqual(self.slip_line()["amount"], "1300000")                          # Riduan 6,5 x 200.000
        d = self.day([(self.riduan, "7"), (self.feny, "")])                               # change one, empty the other
        self.assertEqual((self.qty(self.riduan), self.qty(self.feny)), ([D("7.00")], []))
        self.assertEqual(AuditEntry.objects.filter(action="payroll.production_change").count(), 1)
        self.assertEqual(AuditEntry.objects.filter(action="payroll.production_delete").count(), 1)
        self.assertIn("Tidak ada yang berubah", self.day([(self.riduan, "7,0")])["message"])
        self.assertEqual(self.slip_line()["amount"], "1400000")

    def test_tickets_are_never_rewritten_and_all_or_nothing(self):
        self.enter(ref="DO-1")                                                            # Riduan: 2 with a No. DO
        d = self.day([(self.feny, "5"), (self.riduan, "9")], status=400)
        self.assertIn("satu per satu", d["message"])
        self.assertEqual((self.qty(self.feny), self.qty(self.riduan)), ([], [D("2.00")]))   # nothing saved
        d = self.day([(self.feny, "5"), (self.riduan, "abc")], status=400)
        self.assertIn("bukan jumlah", d["message"])
        self.assertIn("belum lewat", self.day([(self.feny, "5")], status=400, date="2026-10-27")["message"])
        self.assertFalse(ProductionEntry.objects.filter(employee=self.feny).exists())

    def test_only_operators_and_a_locked_payroll(self):
        self.day([(self.feny, "5")], status=403, who=self.riduan)
        PayRun.objects.filter(organization=self.org).update(status=PayRun.Status.LOCKED)
        self.assertIn("dikunci", self.day([(self.feny, "5")], status=400)["message"])

    def test_hr_fills_a_day_too(self):
        d = self.day([(self.riduan, "3")], who=self.hr, url=HR_DAY, date="2026-09-10")    # HR: 46 days back is fine
        self.assertEqual(d["changed"], 1)
        x = ProductionEntry.objects.get()
        self.assertEqual((x.source, x.quantity), ("hr", D("3.00")))


for _name in [n for n in dir(base.ProductionTests) if n.startswith("test_")]:
    setattr(DayTests, _name, None)
