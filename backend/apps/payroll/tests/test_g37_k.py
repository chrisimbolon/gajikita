"""
G37-K (21 Des 2026): the Excel of approved kasbon / pinjaman for finance, and the last day of each period a worker
may ask on his phone (Anthony: "max pengajuan tgl 10 per periodenya, lebih dari itu hanya HR yang bisa input").
Made-up people from test_g29_1 / test_item_grid (PT Contoh Item, Andi I-1, Budi I-2); "today" is 26 Oct 2026, so
the period is November (26 Okt - 25 Nov).
"""
import io
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.payroll import kasbon_rules as K
from apps.payroll.models import EmployeeLoan
from apps.payroll.tests import test_g29_1 as g29
from apps.payroll.tests.test_item_grid import WIB

EXPORT = "/api/hr/payroll/kasbon/export/"


def at(y, m, d):
    return mock.patch("django.utils.timezone.now", return_value=datetime(y, m, d, 10, tzinfo=WIB))


class AskUntilRuleTests(SimpleTestCase):
    def test_periods(self):
        self.assertEqual(K.period_of(date(2026, 12, 21), 26), (date(2026, 11, 26), date(2026, 12, 25)))
        self.assertEqual(K.period_of(date(2026, 12, 26), 26), (date(2026, 12, 26), date(2027, 1, 25)))
        self.assertEqual(K.period_of(date(2026, 12, 5), 1), (date(2026, 12, 1), date(2026, 12, 31)))

    def test_the_last_day_to_ask(self):
        self.assertEqual(K.ask_until(date(2026, 12, 21), 26, 10), date(2026, 12, 10))
        self.assertEqual(K.ask_until(date(2026, 11, 26), 26, 10), date(2026, 12, 10))
        self.assertEqual(K.ask_until(date(2026, 12, 26), 26, 10), date(2027, 1, 10))
        self.assertEqual(K.ask_until(date(2026, 11, 27), 26, 28), date(2026, 11, 28))     # still the first month
        self.assertEqual(K.ask_until(date(2026, 12, 5), 1, 10), date(2026, 12, 10))       # BKP: 1st - month end
        self.assertEqual(K.ask_until(date(2027, 2, 5), 1, 31), date(2027, 2, 28))         # a short month
        self.assertIsNone(K.ask_until(date(2026, 12, 21), 26, None))

    def test_the_window(self):
        w = K.ask_window(date(2026, 12, 21), 26, 10)
        self.assertEqual((w["until"], w["closed"], w["reopens_text"], w["next_until_text"]),
                         ("2026-12-10", True, "26 Des", "10 Jan"))
        self.assertFalse(K.ask_window(date(2026, 12, 10), 26, 10)["closed"])            # the 10th itself: still open
        self.assertFalse(K.ask_window(date(2026, 12, 21), 26, None)["closed"])
        on = K.parse({"enabled": True, "ask_until_day": 10})
        self.assertIn("mulai 26 Des", K.deadline_problem(on, date(2026, 12, 21), 26))
        self.assertIsNone(K.deadline_problem(on, date(2026, 12, 26), 26))
        self.assertIsNone(K.deadline_problem(K.parse({"enabled": True}), date(2026, 12, 21), 26))

    def test_settings(self):
        self.assertEqual(K.parse({"ask_until_day": "10"}).ask_until_day, 10)
        self.assertIsNone(K.parse({"ask_until_day": ""}).ask_until_day)
        self.assertEqual(K.parse({"ask_until_day": 10}).as_json()["ask_until_day"], 10)
        for bad in (0, 32, "abc", True):
            with self.assertRaises(K.KasbonRuleError):
                K.parse({"ask_until_day": bad})


class KasbonDeadlineAndExportTests(g29.KasbonApiTests):
    # ── the phone's last day ──
    def test_the_phone_closes_after_the_day(self):
        self.rules(ask_until_day=10)
        self.as_(self.andi)
        ask = self.client.get(g29.PHONE).data["ask"]
        self.assertEqual((ask["until"], ask["closed"]), ("2026-11-10", False))
        self.ask(self.andi)                                                       # 26 Okt: open
        with at(2026, 11, 11):
            self.as_(self.budi)
            ask = self.client.get(g29.PHONE).data["ask"]
            self.assertEqual((ask["closed"], ask["reopens_text"], ask["next_until_text"]), (True, "26 Nov", "10 Des"))
            self.assertIn("Batas pengajuan periode ini sudah lewat (tanggal 10)", self.ask(self.budi, 400)["message"])
        with at(2026, 11, 26):
            self.ask(self.budi)                                                   # the next period: open again

    def test_no_day_no_limit(self):
        self.rules()
        with at(2026, 11, 24):
            self.assertIsNone(self.ask(self.andi)["ask"]["until"])

    def test_off_still_says_off(self):
        with at(2026, 11, 24):
            self.assertEqual(self.ask(self.budi, 403)["message"], K.DISABLED)

    def test_a_bad_day_is_refused(self):
        self.as_(self.hr)
        r = self.client.patch(g29.SETTINGS, {"kasbon_requests": {"enabled": True, "ask_until_day": 40}}, format="json")
        self.assertEqual(r.status_code, 400)

    # ── the Excel ──
    def sheet(self, month=None):
        self.as_(self.hr)
        r = self.client.get(EXPORT, {"month": month} if month else {})
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        return r, load_workbook(io.BytesIO(r.content)).active

    def test_what_finance_gets(self):
        self.rules()
        a = self.ask(self.andi, amount="500.000", reason="Biaya sekolah")["mine"][0]
        self.hr_post(a["id"], "decide", decision="approved")                         # approved, not handed over yet
        b = self.ask(self.budi, amount="300.000")["mine"][0]
        self.hr_post(b["id"], "decide", decision="rejected", note="belum bisa")      # rejected: not in it
        EmployeeLoan.objects.create(organization=self.org, employee=self.budi, amount=Decimal("1000000"),
                                    installment=Decimal("250000"), start_month=date(2026, 11, 1), note="Keluarga sakit",
                                    created_by=self.hr)
        EmployeeLoan.objects.create(organization=self.org, employee=self.budi, amount=Decimal("200000"),
                                    installment=Decimal("200000"), start_month=date(2026, 11, 1), note="salah",
                                    status=EmployeeLoan.Status.CANCELLED)              # stopped: not in it
        r, ws = self.sheet()
        self.assertIn("Kasbon_Pinjaman_November_2026.xlsx", r["Content-Disposition"])
        self.assertIn("PT Contoh Item", ws["A1"].value)
        self.assertIn("26 Okt 2026 – 25 Nov 2026", ws["A2"].value)
        body = [[c.value for c in row] for row in ws.iter_rows(min_row=5, max_row=6)]
        self.assertEqual([(x[1], x[4], x[6], x[7], x[12]) for x in body],
                         [(self.andi.full_name, "Kasbon", 500000, 500000, "Belum dicairkan"),
                          (self.budi.full_name, "Pinjaman cicilan", 1000000, 1000000, "Dicatat HR")])
        self.assertEqual(body[0][10], "Biaya sekolah")
        self.assertEqual(body[0][9], "Setelah dicairkan")
        self.assertTrue(ws["A7"].value.startswith("TOTAL (2 baris, 2 orang)"))
        self.assertEqual((ws["G7"].value, ws["H7"].value), (1500000, 1500000))
        self.assertIn("Belum dicairkan: Rp 500.000", ws["A8"].value)
        self.assertIn("Dicatat HR: Rp 1.000.000", ws["A8"].value)
        everything = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
        for secret in ("3000000", "3.000.000", "Gaji pokok"):                       # never the pay
            self.assertNotIn(secret, everything)

        self.hr_post(a["id"], "pay", paid_on="2026-10-26", via="tunai")             # handed over: one row, not two
        _, ws = self.sheet("2026-11")
        rows = [[c.value for c in row] for row in ws.iter_rows(min_row=5, max_row=6)]
        self.assertEqual(rows[0][12], "Dicairkan 26 Okt 2026, tunai")
        self.assertEqual(rows[0][9], "November 2026")
        self.assertTrue(ws["A7"].value.startswith("TOTAL (2 baris"))

        p = self.client.get(f"{EXPORT}periods/").data
        self.assertEqual((p["current"], p["periods"][0]["count"], p["periods"][0]["label"], len(p["periods"])),
                         ("2026-11", 2, "November 2026 (26 Okt – 25 Nov)", 6))
        self.assertEqual(p["periods"][1]["month"], "2026-10")

    def test_an_empty_period(self):
        _, ws = self.sheet("2026-10")
        self.assertIn("Tidak ada kasbon", ws["A5"].value)
        self.assertTrue(ws["A6"].value.startswith("TOTAL (0 baris, 0 orang)"))

    def test_hr_only(self):
        self.as_(self.andi)
        self.assertEqual(self.client.get(EXPORT).status_code, 403)
        self.assertEqual(self.client.get(f"{EXPORT}periods/").status_code, 403)


for _name in [n for n in dir(g29.KasbonApiTests) if n.startswith("test_")]:
    if not hasattr(KasbonDeadlineAndExportTests, _name) or _name not in KasbonDeadlineAndExportTests.__dict__:
        setattr(KasbonDeadlineAndExportTests, _name, None)
