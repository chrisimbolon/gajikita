"""
G43-2b (24 Des 2026): «Kolom di Daftar gaji» per rate — where a rate's slip line goes in the Daftar gaji (Excel and
Laporan), like the company's own book: DKCB puts Ismet's bagi hasil under Gaji Pokok and his uang makan harian under
Uang Makan. Empty = automatic, as before. Presentation only: the slip and the net never change.
"""
from decimal import Decimal as D

from django.test import SimpleTestCase

from apps.payroll import daftar_gaji as G
from apps.payroll import piece_rates as P
from apps.payroll.tests import test_g43_2a as base

EARN = [{"code": "hari_fuso", "label": "Hari Fuso (21 trip)", "amount": "1312500"},
        {"code": "uang_makan_harian", "label": "Uang makan harian", "amount": "250000"}]


class ColumnRuleTests(SimpleTestCase):
    def test_the_column_moves_the_amount_only(self):
        plain = G.row_amounts({"earnings": EARN, "deductions": []}, D("1562500"))
        chosen = G.row_amounts({"earnings": EARN, "deductions": []}, D("1562500"),
                               {"hari_fuso": "base", "uang_makan_harian": "meal"})
        self.assertEqual((plain["base"], plain["meal"], plain["other_earning"], plain["check"]),
                         (D("0"), D("0"), D("1562500"), D("0")))                         # automatic: as before
        self.assertEqual((chosen["base"], chosen["meal"], chosen["other_earning"], chosen["A"], chosen["check"]),
                         (D("1312500"), D("250000"), D("0"), D("1562500"), D("0")))       # same total, other columns
        rate = {"label": "Hari Fuso", "unit": "hari", "rate": "175000"}
        self.assertNotIn("column", P.parse_rates([rate])[0].as_json())
        self.assertEqual(P.parse_rates([{**rate, "column": "base"}])[0].as_json()["column"], "base")
        self.assertEqual(P.daftar_columns([{**rate, "column": "base"}, {"label": "Kubikasi TM", "unit": "m3",
                                                                        "rate": "6000"}]), {"hari_fuso": "base"})
        with self.assertRaises(P.RateError) as e:
            P.parse_rates([{**rate, "column": "gaji"}])
        self.assertIn("kolom di Daftar gaji", str(e.exception))


class DaftarColumnTests(base.ShareTests):
    def ismet_values(self):
        d = self.client.get(f"/api/hr/payroll/runs/{self.run['id']}/daftar-gaji/data/").data
        row = next(r for s in d["sections"] for r in s["rows"] if r["employee"]["id"] == str(self.ismet.pk))
        return {k: D(v or "0") for k, v in row["values"].items()}, row["check"]

    def test_ismet_lands_where_the_company_book_has_him(self):
        self.record_ismet()
        before, check = self.ismet_values()
        self.assertIsNone(check)
        self.assertEqual(before["other_earning"], D("1691650"))                             # 1.441.650 + 250.000
        rates = base.rates_json(str(self.ismet.pk))
        rates[0]["column"], rates[1]["column"] = "base", "meal"
        self.set_rates(rates)
        after, check = self.ismet_values()
        self.assertIsNone(check)                                                            # the row still closes
        self.assertEqual((after["base"] - before["base"], after["meal"] - before["meal"], after["other_earning"]),
                         (D("1441650"), D("250000"), D("0")))
        self.assertEqual(after["net"], before["net"])                                       # the pay never moves


for _name in [n for n in dir(base.ShareTests) if n.startswith("test_")]:
    if _name not in DaftarColumnTests.__dict__:
        setattr(DaftarColumnTests, _name, None)
