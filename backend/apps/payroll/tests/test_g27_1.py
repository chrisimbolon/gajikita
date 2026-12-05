"""
G27-1 (5 Des 2026): Laporan → Daftar gaji on the screen. The page reads the same rows and columns as "Daftar gaji
(Excel)" (daftar_gaji.report() uses build() and money_columns() like the workbook), so the two can never differ.
Made-up people and amounts (test_payrun's PT Beton Bintan, through test_g24_1).
"""
import io
from datetime import date
from decimal import Decimal as D

from openpyxl import load_workbook

from apps.employees.models import Employee
from apps.payroll.tests import test_g24_1 as sheet

DATA = "/api/hr/payroll/runs/{}/daftar-gaji/data/"


class LaporanTests(sheet.SheetTests):
    def setUp(self):
        super().setUp()
        Employee.objects.filter(pk=self.budi.pk).update(probation_end_date=date(2026, 12, 1))   # still magang
        Employee.objects.filter(pk=self.citra.pk).update(employment_type="harian_lepas")
        self.run = self.make_run()

    def data(self):
        r = self.client.get(DATA.format(self.run["id"]))
        self.assertEqual(r.status_code, 200)
        return r.data

    def test_sections_rows_and_totals(self):
        d = self.data()
        names = {s["key"]: [r["employee"]["full_name"] for r in s["rows"]] for s in d["sections"]}
        self.assertEqual(names, {"tetap": ["Andi"], "tidak_tetap": ["Budi", "Citra"]})
        andi = d["sections"][0]["rows"][0]
        self.assertEqual((D(andi["values"]["net"]), andi["check"], d["run"]["is_locked"]), (D("4133750"), None, False))
        lines, _ = self.rows(self.run["id"])
        self.assertEqual(D(d["total"]["net"]), sum((D(x["net"]) for x in lines.values()), D("0")))
        sub = sum((D(s["subtotal"]["net"]) for s in d["sections"]), D("0"))
        self.assertEqual(sub, D(d["total"]["net"]))

    def test_the_same_columns_and_numbers_as_the_excel(self):
        d = self.data()
        rows = self.sheet(self.run["id"])
        head = rows[self.find(rows, "1. Karyawan Tetap") + 2]
        self.assertEqual([c["title"] for c in d["columns"]], [h for h in head[4:] if h])
        self.assertEqual([c["group"] for c in d["columns"] if c["key"] in ("base", "jht", "A", "net")],
                         ["A", "total", "B", "total"])                    # base, Total (A), JHT, Penerimaan
        total = rows[self.find(rows, "TOTAL Karyawan Tetap")]
        for i, c in enumerate(d["columns"], start=4):
            self.assertEqual(D(str(total[i] or 0)), D(d["total"][c["key"]]), c["key"])

    def test_no_identity_numbers(self):
        andi = self.data()["sections"][0]["rows"][0]["employee"]
        self.assertEqual(set(andi), {"id", "employee_no", "full_name", "position"})

    def test_other_companies_cannot_read_it(self):
        from apps.authentication.models import CustomUser
        from apps.organizations.models import Organization, OrganizationMembership
        other = Organization.objects.create(name="PT Lain")
        u = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="Lain")
        OrganizationMembership.objects.create(organization=other, user=u, role="hr")
        self.client.force_authenticate(u)
        self.assertEqual(self.client.get(DATA.format(self.run["id"])).status_code, 404)


for _name in [n for n in dir(sheet.SheetTests) if n.startswith("test_")]:
    setattr(LaporanTests, _name, None)
