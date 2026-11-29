"""
G24-1 (29 Nov 2026) — "Daftar gaji (Excel)": the pay run in the layout of the company's payroll book, with
Karyawan Tetap and Karyawan Tidak Tetap, book-style columns, subtotals, and A - B + C = Penerimaan on every row.
Made-up people and amounts (test_payrun's PT Beton Bintan).
"""
import io
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS

from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.employees.models import Employee
from apps.payroll import daftar_gaji as G
from apps.payroll.tests import test_payrun as base

END = date(2026, 10, 25)


class PureTests(SimpleTestCase):
    def emp(self, kind="pkwtt", probation=None):
        return NS(employment_type=kind, probation_end_date=probation)

    def test_tetap_or_tidak_tetap(self):
        self.assertEqual(G.section_of(self.emp(), END), G.TETAP)
        self.assertEqual(G.section_of(self.emp(probation=date(2026, 10, 25)), END), G.TETAP)          # passed that day
        self.assertEqual(G.section_of(self.emp(probation=date(2026, 12, 3)), END), G.TIDAK_TETAP)     # still magang
        self.assertEqual(G.section_of(self.emp(probation=date(2026, 12, 3)), date(2026, 12, 25)), G.TETAP)  # by itself
        for kind in ("pkwt", "harian_lepas", "borongan"):
            self.assertEqual(G.section_of(self.emp(kind), END), G.TIDAK_TETAP)

    def test_numbering_like_people_do(self):
        self.assertEqual(sorted(["DK10", "DK2", "DK1"], key=G.natural_key), ["DK1", "DK2", "DK10"])

    def test_a_row_closes_with_what_the_company_pays(self):
        # like a manager whose JHT 2% and PPh 21 (no gross-up) the company pays: the book shows both in B
        result = {"earnings": [{"code": "base", "amount": "10000000"}],
                  "deductions": [],
                  "employer": [{"code": "jht_employee_company", "amount": "200000"},
                               {"code": "pph21_company", "amount": "151785"}, {"code": "jkk", "amount": "89000"}]}
        row = G.row_amounts(result, D("10000000"))
        self.assertEqual((row["A"], row["jht"], row["pph21"], row["B"], row["C"], row["check"]),
                         (D("10000000"), D("200000"), D("151785"), D("351785"), D("351785"), D("0")))

    def test_items_land_in_the_book_columns(self):
        result = {"earnings": [{"code": "base", "amount": "3000000"}, {"code": "meal", "amount": "300000"},
                               {"code": "item", "label": "Kubikasi TM", "amount": "663000"},
                               {"code": "attendance_bonus", "amount": "150000"}],
                  "deductions": [{"code": "late", "amount": "500"}, {"code": "jht_employee", "amount": "60000"},
                                 {"code": "loan", "amount": "500000"},
                                 {"code": "item", "label": "Potongan seragam", "amount": "241625"}]}
        row = G.row_amounts(result, D("3310875"))
        self.assertEqual((row["piece"], row["other_earning"], row["other_deduction"], row["check"]),
                         (D("663000"), D("150000"), D("241625"), D("0")))


class SheetTests(base.PayRunTests):
    def sheet(self, run_id):
        r = self.client.get(f"/api/hr/payroll/runs/{run_id}/daftar-gaji/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Daftar_Gaji_Payroll_Oktober_2026.xlsx", r["Content-Disposition"])
        ws = load_workbook(io.BytesIO(r.content)).active
        return [[c for c in row] for row in ws.iter_rows(values_only=True)]

    def find(self, rows, text):
        return next(i for i, row in enumerate(rows) if any(isinstance(c, str) and c.startswith(text) for c in row))

    def test_two_sections_and_the_totals(self):
        Employee.objects.filter(pk=self.budi.pk).update(probation_end_date=date(2026, 12, 1))       # still magang
        Employee.objects.filter(pk=self.citra.pk).update(employment_type="harian_lepas")
        run = self.make_run()
        rows = self.sheet(run["id"])
        self.assertIn("(DRAFT, belum dikunci)", rows[1][1])
        tetap, tidak = self.find(rows, "1. Karyawan Tetap"), self.find(rows, "2. Karyawan Tidak Tetap")
        names = lambda a, b: [row[2] for row in rows[a:b] if isinstance(row[0], int)]
        self.assertEqual(names(tetap, tidak), ["Andi"])
        self.assertEqual(names(tidak, len(rows)), ["Budi", "Citra"])
        head = rows[tetap + 2]
        net_col = head.index("PENERIMAAN (A-B+C)")
        by_name = {row[2]: row for row in rows if isinstance(row[0], int)}
        self.assertEqual(by_name["Andi"][net_col], 4133750)                         # the same as the slip
        total = rows[self.find(rows, "TOTAL Karyawan Tetap")]
        lines, data = self.rows(run["id"])
        self.assertEqual(D(str(total[net_col])), sum((D(x["net"]) for x in lines.values()), D("0")))
        self.assertFalse(any(isinstance(c, str) and c.startswith("Cek:") for row in rows for c in row))

    def test_no_identity_numbers_in_the_sheet(self):
        run = self.make_run()
        head = self.sheet(run["id"])
        flat = " ".join(str(c) for row in head for c in row if c is not None)
        for word in ("NIK", "NPWP", "No Rek", "Rekening"):
            self.assertNotIn(word, flat)

    def test_other_companies_cannot_download_it(self):
        run = self.make_run()
        from apps.authentication.models import CustomUser
        from apps.organizations.models import Organization, OrganizationMembership
        other = Organization.objects.create(name="PT Lain")
        u = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="Lain")
        OrganizationMembership.objects.create(organization=other, user=u, role="hr")
        self.client.force_authenticate(u)
        self.assertEqual(self.client.get(f"/api/hr/payroll/runs/{run['id']}/daftar-gaji/").status_code, 404)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(SheetTests, _name, None)
