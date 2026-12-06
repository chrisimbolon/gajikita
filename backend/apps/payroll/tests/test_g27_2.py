"""
G27-2 (6 Des 2026): Laporan → "BPJS & PPh 21". What a payroll owes BPJS Ketenagakerjaan and the tax office, read
from the slips as calculated (nothing calculated again). Made-up people and amounts (test_payrun's PT Beton Bintan:
Andi 4.000.000, Budi 3.000.000, Citra harian and not in BPJS TK; JKK 0,89%).
"""
import io
from decimal import Decimal as D
from types import SimpleNamespace as NS

from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.employees.models import Employee
from apps.payroll import bpjs_pph21 as B
from apps.payroll.models import PayRunLine, PayrollSettings
from apps.payroll.tests import test_payrun as base

DATA = "/api/hr/payroll/runs/{}/bpjs-pph21/data/"
XLSX = "/api/hr/payroll/runs/{}/bpjs-pph21/"
CFG = NS(pph21_late_reduces_bruto=True, pph21_company_jht_in_bruto=True, pph21_company_jp_in_bruto=True)


class PureTests(SimpleTestCase):
    def test_withheld_from_the_pay(self):
        res = {"earnings": [{"code": "base", "amount": "10000000"}],
               "deductions": [{"code": "jht_employee", "amount": "200000"}, {"code": "pph21", "amount": "151785"}],
               "employer": [{"code": "jht_company", "amount": "370000"}, {"code": "jkk", "amount": "89000"},
                            {"code": "jkm", "amount": "30000"}], "bpjs_wage": "10000000"}
        v, how = B.amounts(res, CFG)
        self.assertEqual((v["tk_total"], v["bruto"], v["pph21"], v["pph_total"], v["bpjs_wage"], how),
                         (D("689000"), D("10119000"), D("151785"), D("151785"), D("10000000"), ""))

    def test_paid_by_the_company_without_gross_up(self):
        res = {"earnings": [{"code": "base", "amount": "10000000"}], "deductions": [],
               "employer": [{"code": "jht_employee_company", "amount": "200000"}, {"code": "jkk", "amount": "89000"},
                            {"code": "jkm", "amount": "30000"}, {"code": "pph21_company", "amount": "151785"}]}
        v, how = B.amounts(res, CFG)
        self.assertEqual((v["pph21"], v["pph21_company"], v["pph_total"], v["jht_employee_company"], how),
                         (D("0"), D("151785"), D("151785"), D("200000"), "ditanggung"))
        self.assertIsNone(v["bpjs_wage"])                                       # slip from before G27-2

    def test_gross_up_and_a_december_refund(self):
        up = {"earnings": [{"code": "base", "amount": "10000000"}, {"code": "pph21_allowance", "amount": "154096"}],
              "deductions": [{"code": "pph21", "amount": "154096"}], "employer": []}
        v, how = B.amounts(up, CFG)
        self.assertEqual((v["bruto"], v["pph21"], v["pph_total"], how), (D("10154096"), D("154096"), D("154096"), "gross-up"))
        back = {"earnings": [{"code": "base", "amount": "5000000"}, {"code": "pph21_refund", "amount": "40000"}],
                "deductions": [], "employer": []}
        v, _ = B.amounts(back, CFG)
        self.assertEqual((v["pph21_refund"], v["pph_total"]), (D("40000"), D("-40000")))


class ReportTests(base.PayRunTests):
    def data(self, run_id):
        r = self.client.get(DATA.format(run_id))
        self.assertEqual(r.status_code, 200)
        return r.data

    def test_bpjs_from_the_slips(self):
        run = self.make_run()
        d = self.data(run["id"])
        rows = {r["employee"]["full_name"]: r for r in d["rows"]}
        self.assertEqual(list(rows), ["Andi", "Budi", "Citra"])
        andi = rows["Andi"]["values"]
        # 4.000.000: JHT 2% 80.000, JHT 3,7% 148.000, JKK 0,89% 35.600, JKM 0,3% 12.000
        self.assertEqual([D(andi[k]) for k in ("bpjs_wage", "jht_employee", "jht_company", "jkk", "jkm", "tk_total")],
                         [D("4000000"), D("80000"), D("148000"), D("35600"), D("12000"), D("275600")])
        self.assertFalse(rows["Citra"]["bpjs_tk"])
        self.assertEqual(d["not_enrolled"], 1)
        self.assertEqual(d["missing_wage"], 0)
        # every number is what the slips say
        for name, r in rows.items():
            line = PayRunLine.objects.get(run_id=run["id"], employee__full_name=name)
            slip = {x["code"]: D(x["amount"]) for x in line.result["deductions"] + line.result["employer"]}
            for k in ("jht_employee", "jht_company", "jkk", "jkm"):
                self.assertEqual(D(r["values"][k] or 0), slip.get(k, D("0")), (name, k))
        total = sum((D(r["values"]["tk_total"]) for r in d["rows"]), D("0"))
        self.assertEqual((D(d["total"]["tk_total"]), D(d["summary"]["tk_total"])), (total, total))
        self.assertEqual(D(d["summary"]["tk_from_pay"]) + D(d["summary"]["tk_company"]), total)
        self.assertNotIn("jp_employee", [c["key"] for c in d["columns"]])           # nobody in JP: no empty column
        self.assertFalse(d["pph21_enabled"])

    def test_jp_shows_when_someone_has_it(self):
        Employee.objects.filter(pk=self.andi.pk).update(jp_enrolled=True)
        d = self.data(self.make_run()["id"])
        keys = [c["key"] for c in d["columns"]]
        self.assertIn("jp_employee", keys)
        self.assertIn("jp_company", keys)
        andi = d["rows"][0]["values"]
        self.assertEqual((D(andi["jp_employee"]), D(andi["jp_company"])), (D("40000"), D("80000")))

    def test_pph21_withheld_and_borne(self):
        Employee.objects.filter(pk=self.andi.pk).update(base_rate=D("10000000"))
        Employee.objects.filter(pk=self.budi.pk).update(base_rate=D("10000000"), pph21_by_company=True,
                                                        pph21_gross_up=False)
        PayrollSettings.objects.filter(organization=self.org).update(pph21_enabled=True)
        run = self.make_run()
        d = self.data(run["id"])
        rows = {r["employee"]["full_name"]: r for r in d["rows"]}
        andi_line = PayRunLine.objects.get(run_id=run["id"], employee=self.andi)
        taken = sum(D(x["amount"]) for x in andi_line.result["deductions"] if x["code"] == "pph21")
        self.assertGreater(taken, 0)
        self.assertEqual((D(rows["Andi"]["values"]["pph21"]), rows["Andi"]["pph21_how"]), (taken, ""))
        budi = rows["Budi"]
        self.assertEqual((D(budi["values"]["pph21"] or 0), budi["pph21_how"]), (D("0"), "ditanggung"))
        self.assertGreater(D(budi["values"]["pph21_company"]), 0)
        self.assertEqual(D(d["summary"]["pph_total"]), taken + D(budi["values"]["pph21_company"]))
        self.assertTrue(d["pph21_enabled"])
        self.assertTrue(d["masa"])

    def test_the_excel_has_the_same_totals(self):
        run = self.make_run()
        d = self.data(run["id"])
        r = self.client.get(XLSX.format(run["id"]))
        self.assertEqual(r.status_code, 200)
        self.assertIn("BPJS_PPh21_Payroll_Oktober_2026.xlsx", r["Content-Disposition"])
        ws = load_workbook(io.BytesIO(r.content)).active
        rows = [list(x) for x in ws.iter_rows(values_only=True)]
        total = next(x for x in rows if x[2] == "TOTAL")
        for i, c in enumerate(d["columns"], start=4):
            self.assertEqual(D(str(total[i] or 0)), D(d["total"][c["key"]]), c["key"])
        flat = " ".join(str(c) for x in rows for c in x if c is not None)
        for word in ("NIK", "NPWP", "Rekening"):
            self.assertNotIn(word, flat)

    def test_older_slips_say_the_wage_is_missing(self):
        run = self.make_run()
        line = PayRunLine.objects.get(run_id=run["id"], employee=self.andi)
        line.result.pop("bpjs_wage")
        line.save(update_fields=["result"])
        d = self.data(run["id"])
        self.assertIsNone(d["rows"][0]["values"]["bpjs_wage"])
        self.assertEqual(d["missing_wage"], 1)

    def test_other_companies_cannot_read_it(self):
        run = self.make_run()
        from apps.authentication.models import CustomUser
        from apps.organizations.models import Organization, OrganizationMembership
        other = Organization.objects.create(name="PT Lain")
        u = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="Lain")
        OrganizationMembership.objects.create(organization=other, user=u, role="hr")
        self.client.force_authenticate(u)
        self.assertEqual(self.client.get(DATA.format(run["id"])).status_code, 404)
        self.assertEqual(self.client.get(XLSX.format(run["id"])).status_code, 404)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(ReportTests, _name, None)
