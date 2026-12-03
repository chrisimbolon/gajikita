"""
G26-2 (3 Des 2026): Produksi. The operator (an employee, on the phone) enters each day's quantity for the people
entitled to it; payroll adds up the period by itself; Item manual shows it read-only. Made-up people: test_item_grid's
PT Contoh Item, with Andi as the operator ("Feny") and Budi as the one entitled ("Riduan"); "today" is 26 Oct 2026.
"""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.payroll import piece_rates as P
from apps.payroll.models import PayRun, PayRunItem, PayRunLine, ProductionEntry
from apps.payroll.production import entry_problem, period_containing
from apps.payroll.tests import test_item_grid as base

SETTINGS = "/api/hr/payroll/settings/"
PHONE = "/api/worker/production/"
HR = "/api/hr/production/"
TODAY = date(2026, 10, 26)
A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"


class ProductionRuleTests(SimpleTestCase):
    def test_a_produksi_rate_names_its_people(self):
        row = {"label": "Bongkar Semen", "unit": "truk", "rate": "200000", "source": "produksi",
               "operators": [A.upper()], "eligible": [A, A]}
        [r] = P.parse_rates([row])
        self.assertEqual((r.source, r.operators, r.eligible, r.from_production), ("produksi", (A,), (A,), True))
        with self.assertRaises(P.RateError) as e:
            P.parse_rates([{**row, "eligible": []}])
        self.assertIn("siapa saja yang berhak", str(e.exception))
        for bad in ({**row, "source": "excel"}, {**row, "operators": ["Feny"]}, {**row, "eligible": "semua"}):
            with self.assertRaises(P.RateError):
                P.parse_rates([bad])
        self.assertFalse(P.parse_rates([{"label": "Kubikasi TM", "unit": "m3", "rate": "6000"}])[0].from_production)

    def test_periods_and_entry_rules(self):
        self.assertEqual(period_containing(date(2026, 10, 20), 26), (date(2026, 9, 26), date(2026, 10, 25)))
        self.assertEqual(period_containing(date(2026, 10, 26), 26), (date(2026, 10, 26), date(2026, 11, 25)))
        self.assertEqual(period_containing(date(2026, 12, 30), 26), (date(2026, 12, 26), date(2027, 1, 25)))
        self.assertEqual(period_containing(date(2026, 12, 30), 1), (date(2026, 12, 1), date(2026, 12, 31)))
        r = P.PieceRate("bongkar_semen", "Bongkar Semen", "truk", Decimal("200000"), "produksi", (), (A,))
        self.assertIsNone(entry_problem(r, A, TODAY, TODAY, True))
        self.assertIn("belum lewat", entry_problem(r, A, date(2026, 10, 27), TODAY, True))
        self.assertIn("40 hari", entry_problem(r, A, date(2026, 9, 15), TODAY, True))
        self.assertIsNone(entry_problem(r, A, date(2026, 9, 15), TODAY, False))                 # HR: any past date
        self.assertIn("tidak ada di daftar", entry_problem(r, B, TODAY, TODAY, True))


class ProductionTests(base.ItemGridTests):
    def setUp(self):
        super().setUp()
        self.hr = CustomUser.objects.get(email="hr@item.id")
        self.feny = Employee.objects.get(employee_no="I-1")
        self.riduan = Employee.objects.get(employee_no="I-2")
        for e, phone in ((self.feny, "081200000011"), (self.riduan, "081200000012")):
            enable_login(e, phone)
            e.refresh_from_db()
        self.rate = {"label": "Bongkar Semen", "unit": "truk", "rate": "200000", "source": "produksi",
                     "operators": [str(self.feny.pk)], "eligible": [str(self.riduan.pk)]}
        r = self.client.patch(SETTINGS, {"piece_rates": [self.rate]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    # ── helpers ──
    def as_(self, who):
        self.client.force_authenticate(who if isinstance(who, CustomUser) else who.user)

    def enter(self, status=201, who=None, **body):
        self.as_(who or self.feny)
        data = {"code": "bongkar_semen", "date": "2026-10-20", "employee": str(self.riduan.pk), "quantity": "2", **body}
        r = self.client.post(PHONE, data, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def slip_line(self):
        result = PayRunLine.objects.get(pk=self.budi).result
        found = [e for e in result["earnings"] if e["code"] == "bongkar_semen"]
        return found[0] if len(found) == 1 else (None if not found else found)

    # ── tests ──
    def test_settings_refuse_strangers(self):
        r = self.client.patch(SETTINGS, {"piece_rates": [{**self.rate, "eligible": [B]}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("tidak dikenal", str(r.data))
        rate = self.client.get(SETTINGS).data["settings"]["piece_rates"][0]
        self.assertEqual((rate["source"], rate["eligible"]), ("produksi", [str(self.riduan.pk)]))

    def test_the_operator_enters_and_payroll_pays_by_itself(self):
        self.as_(self.feny)
        self.assertEqual(self.client.get(PHONE, {"brief": "1"}).data["jenis"], 1)
        home = self.client.get(PHONE).data
        self.assertEqual([(j["code"], j["unit"], [p["full_name"] for p in j["people"]]) for j in home["jenis"]],
                         [("bongkar_semen", "truk", ["Budi Contoh"])])
        self.assertNotIn("rate", home["jenis"][0])                                       # the operator sees no rupiah
        d = self.enter(ref="DO-77")
        self.assertIn("Tersimpan", d["message"])
        x = ProductionEntry.objects.get()
        self.assertEqual((x.quantity, x.unit, x.source, x.entered_by_name, x.ref), (Decimal("2.00"), "truk", "phone",
                                                                                     "Andi Contoh", "DO-77"))
        line = self.slip_line()                                                          # recalculated by itself
        self.assertEqual((line["label"], line["amount"], line["quantity"], line["unit"]),
                         ("Bongkar Semen", "400000", "2.00", "truk"))
        self.assertIn("sudah dicatat", self.enter(status=400, ref="do-77", date="2026-10-21")["message"])
        self.enter(date="2026-10-21", quantity="1,5")
        self.assertEqual((self.slip_line()["quantity"], self.slip_line()["amount"]), ("3.50", "700000"))
        self.assertEqual(AuditEntry.objects.filter(action="payroll.production_add").count(), 2)

        self.as_(self.hr)                                                                # Item manual: read-only
        g = self.client.get(self.url).data
        col = next(c for c in g["columns"] if c["code"] == "bongkar_semen")
        self.assertEqual((col["source"], col["unit"]), ("produksi", "truk"))
        row = next(r for r in g["rows"] if r["line"] == self.budi)
        self.assertEqual((row["qty"], row["cells"]), ({"bongkar_semen": "3.50"}, {"bongkar_semen": "700000.00"}))
        r = self.client.post(self.url, {"cells": [{"line": self.budi, "code": "bongkar_semen", "quantity": "9"}]},
                             format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("lewat Produksi", r.data["message"])

    def test_who_may_enter_what(self):
        self.as_(self.riduan)
        self.assertEqual(self.client.get(PHONE, {"brief": "1"}).data["jenis"], 0)
        self.enter(status=403, who=self.riduan)                                           # not an operator
        self.enter(status=403, code="kubikasi_tm")                                        # not his jenis
        self.assertIn("tidak ada di daftar", self.enter(status=400, employee=str(self.feny.pk))["message"])
        self.assertIn("belum lewat", self.enter(status=400, date="2026-10-27")["message"])
        self.assertIn("lebih dari 0", self.enter(status=400, quantity="0")["message"])
        self.assertIn("lebih dari 0", self.enter(status=400, quantity="1.234")["message"])
        self.assertFalse(ProductionEntry.objects.exists())

    def test_typed_items_never_pay_twice(self):
        PayRunItem.objects.create(organization=self.org, line_id=self.budi, kind="earning", code="bongkar_semen",
                                  label="Bongkar Semen", amount=Decimal("999000"))
        self.enter()
        self.assertEqual(self.slip_line()["amount"], "400000")

    def test_delete_and_a_locked_payroll(self):
        x_id = self.enter()["jenis"][0]["entries"][0]["id"]
        r = self.client.post(f"{PHONE}{x_id}/delete/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(self.slip_line())
        self.assertTrue(AuditEntry.objects.filter(action="payroll.production_delete").exists())
        x_id = self.enter()["jenis"][0]["entries"][0]["id"]
        PayRun.objects.filter(organization=self.org).update(status=PayRun.Status.LOCKED)
        self.assertIn("dikunci", self.client.post(f"{PHONE}{x_id}/delete/", {}, format="json").data["message"])
        self.assertIn("dikunci", self.enter(status=400, date="2026-10-22")["message"])
        self.as_(self.hr)
        self.assertEqual(self.client.delete(f"{HR}{x_id}/").status_code, 400)
        self.assertEqual(ProductionEntry.objects.count(), 1)

    def test_hr_sees_the_period_and_can_enter(self):
        self.as_(self.hr)
        d = self.client.get(HR, {"month": "2026-10"}).data
        self.assertEqual((d["period"]["start"], d["period"]["end"], d["period"]["locked"]),
                         ("2026-09-26", "2026-10-25", False))
        j = d["jenis"][0]
        self.assertEqual((j["operators"], [(p["employee"]["full_name"], p["quantity"]) for p in j["people"]]),
                         (["Andi Contoh"], [("Budi Contoh", "0")]))
        r = self.client.post(HR, {"code": "bongkar_semen", "date": "2026-10-01", "employee": str(self.riduan.pk),
                                  "quantity": "4"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        j = self.client.get(HR, {"month": "2026-10"}).data["jenis"][0]
        self.assertEqual((j["total_quantity"], j["total_amount"], j["entries"][0]["source"]), ("4.00", "800000", "hr"))
        self.assertEqual(self.slip_line()["amount"], "800000")
        self.assertEqual(self.client.delete(f"{HR}{r.data['id']}/").status_code, 200)
        self.assertIsNone(self.slip_line())


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:
    setattr(ProductionTests, _name, None)
