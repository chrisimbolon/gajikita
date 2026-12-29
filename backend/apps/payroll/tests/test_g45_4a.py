"""
G45-4a (29 Des 2026): Laporan → Daftar gaji with the columns HR chooses. The numbers never change, whatever is shown.
Made-up people (test_payrun's PT Beton Bintan) and made-up NIK, NPWP and account numbers.
"""
import io
from datetime import date
from decimal import Decimal as D

from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll import report_columns as C
from apps.payroll.models import PayRunItem, PayRunLine, PayrollSettings
from apps.payroll.payrun import calculate_line
from apps.payroll.r1_compare import item_amounts, read_book, seegaji_amounts
from apps.payroll.tests import test_payrun as base

VIEWS = "/api/hr/payroll/report-views/"
NIK, NPWP, ACCOUNT = "2101010101010001", "12.345.678.9-215.000", "0012345678"


class PureTests(SimpleTestCase):
    FIXED = {"base": "Gaji Pokok", "meal": "Uang Makan", "A": "Total (A)", "late": "Keterlambatan", "net": "PENERIMAAN"}

    def parse(self, **k):
        return C.parse({"name": "Buku", "columns": [{"key": "base"}], **k}, self.FIXED, {"base", "meal"}, {"late"})

    def test_parse(self):
        v = self.parse(name="  Buku   gaji ", columns=[{"key": "late"}, {"key": "a:kubikasi_tm", "title": "Kubikasi TM"}, {"key": "nik"},
                                                       {"key": "base", "title": "Gaji Pokok"}, {"key": "nik"}])
        self.assertEqual(v, {"name": "Buku gaji", "columns": [{"key": "name"}, {"key": "nik"}, {"key": "a:kubikasi_tm", "title": "Kubikasi TM"},
                                                              {"key": "base"}, {"key": "late"}, {"key": "net"}]})
        for bad in ({"name": ""}, {"name": "x" * 41}, {"name": "standar seegaji"}, {"columns": []}, {"columns": "x"}, {"columns": [{"key": "gaji"}]},
                    {"columns": [{"key": 3}]}, {"columns": [{"key": "base", "title": "x" * 41}]}, {"columns": [{"key": "a:x"}]},
                    {"columns": [{"key": "base"}] * 81}):
            with self.assertRaises(C.ViewError, msg=bad):
                self.parse(**bad)

    def test_mask(self):
        self.assertEqual(C.mask("nik", NIK), "2101••••••••0001")
        self.assertEqual(C.mask("bank_account_no", ACCOUNT), "00••••••78")
        self.assertEqual((C.mask("nik", "123"), C.mask("nik", ""), C.mask("gender", "L")), ("•••", "", "L"))

    def test_an_item_moves_and_nothing_counts_twice(self):
        result = {"earnings": [{"code": "base", "amount": "100"}, {"code": "kubikasi_tm", "label": "Kubikasi TM", "amount": "30"},
                               {"code": "kubikasi_cp", "label": "Kubikasi CP", "amount": "20"}, {"code": "breakfast", "label": "Uang sarapan", "amount": "5"}],
                  "deductions": [{"code": "sepatu", "label": "Sepatu Safety", "amount": "7"}, {"code": "late", "amount": "1"}]}
        items = item_amounts(result)
        self.assertEqual({k: v[:2] for k, v in items.items()}, {"a:kubikasi_tm": ("piece", D("30")), "a:kubikasi_cp": ("piece", D("20")),
                                                                "a:breakfast": ("meal", D("5")), "d:sepatu": ("other_deduction", D("7"))})
        row = C.take_items(seegaji_amounts(result), {k: v[:2] for k, v in items.items()}, ["a:kubikasi_tm", "a:nobody"])
        self.assertEqual((row["a:kubikasi_tm"], row["piece"], row["a:nobody"]), (D("30"), D("20"), D("0")))

    def test_a_broken_saved_view_is_left_out(self):
        self.assertEqual(C.safe([{"id": "a"}, 3, {"id": "b", "name": "B", "columns": [{"key": "net"}]}, {"id": "c", "name": "C", "columns": ["x"]}]),
                         [{"id": "b", "name": "B", "columns": [{"key": "net"}]}])
        self.assertEqual(C.safe(None), [])


class ViewTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        Employee.objects.filter(pk=self.andi.pk).update(nik=NIK, npwp=NPWP, bank_name="BNI", bank_account_no=ACCOUNT, bank_account_name="Andi",
                                                        gender="L", join_date=date(2024, 6, 2))
        Employee.objects.filter(pk=self.citra.pk).update(employment_type="harian_lepas")
        self.run = self.make_run()
        for emp, code, label, amount, kind in ((self.andi, "kubikasi_tm", "Kubikasi TM", "480000", "earning"),
                                               (self.andi, "bongkar_semen", "Bongkar Semen", "90000", "earning"),
                                               (self.budi, "kubikasi_cp", "Kubikasi CP", "150000", "earning"),
                                               (self.budi, "sepatu_safety", "Sepatu Safety", "75000", "deduction")):
            line = PayRunLine.objects.get(run_id=self.run["id"], employee=emp)
            PayRunItem.objects.create(line=line, code=code, label=label, amount=D(amount), kind=kind)
            calculate_line(line, PayrollSettings.for_org(line.run.organization))
            line.save()

    def data(self, view=None, code=200):
        r = self.client.get(f"/api/hr/payroll/runs/{self.run['id']}/daftar-gaji/data/", {"view": view} if view else {})
        self.assertEqual(r.status_code, code)
        return r.data

    def sheet(self, view=None):
        r = self.client.get(f"/api/hr/payroll/runs/{self.run['id']}/daftar-gaji/", {"view": view} if view else {})
        self.assertEqual(r.status_code, 200)
        return load_workbook(io.BytesIO(r.content)).active, r["Content-Disposition"]

    def titles(self, ws):
        """A title beside the two groups is one cell over both header rows."""
        return [b.value or a.value for a, b in zip(ws[5], ws[6])]

    def catalog(self):
        return self.client.get(VIEWS, {"run": self.run["id"]}).data

    def save(self, name, columns, code=200, **k):
        r = self.client.post(VIEWS, {"name": name, "columns": [c if isinstance(c, dict) else {"key": c} for c in columns], **k}, format="json")
        self.assertEqual(r.status_code, code, r.data)
        return r.data

    def full(self):
        return self.save("Buku gaji HR", self.catalog()["templates"]["full"])["saved"]

    def test_the_columns_offered(self):
        d = self.catalog()
        a = {c["key"]: c for g in d["groups"] for c in g["columns"]}
        self.assertEqual((a["a:kubikasi_tm"]["title"], a["a:kubikasi_tm"]["parent"], a["d:sepatu_safety"]["parent"]), ("Kubikasi TM", "piece", "other_deduction"))
        self.assertEqual({k for k, c in a.items() if c["personal"]}, {"nik", "npwp", "bank_account_no", "bank_account_name"})
        self.assertEqual({k for k, c in a.items() if c["always"]}, {"name", "net"})
        self.assertFalse(C.PERSONAL & {c["key"] for c in d["templates"]["standard"]})

    def test_the_same_thing_is_not_offered_twice(self):
        """G45-4c: «Pinjaman / kasbon» IS Pinjaman; a view that already has it keeps it."""
        line = PayRunLine.objects.get(run_id=self.run["id"], employee=self.andi)
        for code, label, kind in (("pinjaman", "Pinjaman / kasbon", "deduction"), ("insentif_bpjs_kesehatan", "Insentif BPJS Kesehatan", "earning")):
            PayRunItem.objects.create(line=line, code=code, label=label, amount=D("35000"), kind=kind)
        calculate_line(line, PayrollSettings.for_org(line.run.organization))
        line.save()
        keys = lambda d: {c["key"] for g in d["groups"] for c in g["columns"]}
        self.assertFalse({"d:pinjaman", "a:insentif_bpjs_kesehatan"} & keys(self.catalog()))
        self.assertIn("a:kubikasi_tm", keys(self.catalog()))
        d = self.save("Lama", ["name", "loan", {"key": "d:pinjaman", "title": "Pinjaman / kasbon"}])
        self.assertIn("d:pinjaman", keys(d))
        self.assertEqual(D(self.data(d["saved"])["total"]["d:pinjaman"]), D("35000"))

    def test_the_full_book_has_the_same_money(self):
        view = self.full()
        plain, full = self.data(), self.data(view)
        self.assertEqual(full["view"]["name"], "Buku gaji HR")
        self.assertEqual(full["total"]["net"], plain["total"]["net"])
        for s, t in zip(plain["sections"], full["sections"]):
            for x, y in zip(s["rows"], t["rows"]):
                self.assertEqual((x["employee"], x["values"]["net"], x["check"]), (y["employee"], y["values"]["net"], None))
        tot = {k: D(v or 0) for k, v in full["total"].items()}
        self.assertEqual((tot["a:kubikasi_tm"], tot["a:kubikasi_cp"], tot["a:bongkar_semen"], tot["piece"]), (480000, 150000, 90000, 0))
        self.assertEqual(D(plain["total"]["piece"]), 720000)
        bands = {b: sum(tot[c["key"]] for c in full["columns"] if c["band"] == b) for b in ("A", "B")}
        self.assertEqual((bands["A"], bands["B"]), (D(plain["total"]["A"]), D(plain["total"]["B"])))      # what is shown adds up
        self.assertEqual(full["hidden"], [])

    def test_personal_data_masked_on_screen_full_in_excel(self):
        view = self.full()
        text = str(self.data(view))
        self.assertIn("2101••••••••0001", text)
        for secret in (NIK, NPWP, ACCOUNT):
            self.assertNotIn(secret, text)
        ws, name = self.sheet(view)
        self.assertIn("Daftar_Gaji_Payroll_Oktober_2026_Buku_gaji_HR.xlsx", name)
        head = self.titles(ws)
        row = next(r for r in ws.iter_rows(min_row=7) if r[1].value == "Andi")
        cell = lambda title: row[head.index(title)]
        self.assertEqual((cell("NIK").value, cell("NIK").data_type, cell("No. Rekening").value), (NIK, "s", ACCOUNT))   # leading zeros stay
        self.assertEqual(cell("Tanggal Join").value.date(), date(2024, 6, 2))
        log = AuditEntry.objects.get(action="payroll.report_download")
        self.assertIn("NIK, NPWP, No. Rekening", log.summary)
        self.assertNotIn(NIK, str(log.data) + log.summary)

    def test_the_standard_sheet_leaves_no_trace_and_no_personal_data(self):
        ws, name = self.sheet()
        self.assertIn('"Daftar_Gaji_Payroll_Oktober_2026.xlsx"', name)
        self.assertNotIn(NIK, str([[c.value for c in r] for r in ws.iter_rows()]))
        self.assertFalse(AuditEntry.objects.filter(action="payroll.report_download").exists())
        self.assertEqual([c.value for c in ws[6]][:4], ["No.", "No. Karyawan", "Nama", "Posisi"])

    def test_screen_and_excel_have_the_same_columns(self):
        view = self.save("Urutan sendiri", ["net", "loan", "jht", {"key": "overtime", "title": "Lembur 12.5k/jam"}, "base", "nik", "name", "A"])["saved"]
        d = self.data(view)
        titles = ["Lembur 12.5k/jam", "Gaji Pokok", "Total (A)", "Pinjaman", "BPJSTK JHT 2%", "PENERIMAAN (A-B+C)"]
        self.assertEqual(([c["title"] for c in d["identity"]], [c["title"] for c in d["columns"]]), (["NIK"], titles))
        ws, _ = self.sheet(view)
        self.assertEqual(self.titles(ws), ["No.", "NIK", "Nama"] + titles)
        self.assertEqual([c.value for c in ws[5] if c.value and "(A)" in c.value or c.value and "(B)" in c.value], ["PENGHASILAN (A)", "PENGURANGAN (B)"])

    def test_the_company_can_read_it_as_its_own_book(self):
        ws, _ = self.sheet(self.full())
        book = {r.name: r.amounts for r in read_book(ws.iter_rows(values_only=True))}
        self.assertEqual({n: a["net"] for n, a in book.items()},
                         {l.employee.full_name: l.net for l in PayRunLine.objects.filter(run_id=self.run["id"]).select_related("employee")})
        self.assertEqual(book["Andi"]["piece"], D("570000"))

    def test_hidden_money_is_told(self):
        view = self.save("Untuk pimpinan", ["name", "base", {"key": "a:kubikasi_tm", "title": "Kubikasi TM"}, "net"])["saved"]
        hidden = {h["key"]: (D(h["amount"]), h["people"]) for h in self.data(view)["hidden"]}
        self.assertEqual(hidden["piece"], (D("240000"), 2))                           # semen + CP; TM is shown
        self.assertEqual(hidden["other_deduction"], (D("75000"), 1))
        ws, _ = self.sheet(view)
        self.assertTrue(any("Rp 240.000 (2 karyawan)" in str(c.value) for r in ws.iter_rows() for c in r))

    def test_thr_shows_itself(self):
        view = self.save("Tanpa THR", ["name", "base", "A", "jht", "net"])["saved"]
        self.assertNotIn("thr", [c["key"] for c in self.data(view)["columns"]])
        line = PayRunLine.objects.get(run_id=self.run["id"], employee=self.andi)
        PayRunItem.objects.create(line=line, code="thr", label="THR", amount=D("4000000"), kind="earning")
        calculate_line(line, PayrollSettings.for_org(line.run.organization))
        line.save()
        self.assertEqual([c["key"] for c in self.data(view)["columns"]], ["base", "thr", "A", "jht", "net"])

    def test_formulas_are_only_text(self):
        Employee.objects.filter(pk=self.andi.pk).update(full_name="=1+1")
        ws, _ = self.sheet(self.save("X", ["name", {"key": "base", "title": "=HYPERLINK(1)"}])["saved"])
        self.assertEqual((ws["B7"].data_type, ws["C6"].data_type), ("s", "s"))

    def test_change_rename_and_delete(self):
        d = self.save("Untuk pimpinan", ["name", "base"])
        self.save("untuk PIMPINAN", ["name"], code=400)
        self.save("Pimpinan", ["name", "base", "meal"], id=d["saved"])
        self.assertEqual([v["name"] for v in self.catalog()["views"]], ["Pimpinan"])
        self.save("Pimpinan", ["name", "base", "meal"], id=d["saved"])                # nothing changed: no line in the log
        self.assertEqual(AuditEntry.objects.filter(action="payroll.report_view").count(), 2)
        self.assertEqual(self.client.delete(f"{VIEWS}{d['saved']}/").data["views"], [])
        self.assertEqual(self.client.delete(f"{VIEWS}{d['saved']}/").status_code, 200)
        self.data(d["saved"], code=404)
        self.save("Pimpinan", ["name"], code=400, id=d["saved"])
        for n in range(C.MAX_VIEWS):
            self.save(f"V{n}", ["name"])
        self.save("Satu lagi", ["name"], code=400)

    def test_saving_settings_keeps_the_views(self):
        self.full()
        self.assertEqual(self.client.patch("/api/hr/payroll/settings/", {"meal_allowance": "25000"}, format="json").status_code, 200)
        self.assertEqual(len(self.catalog()["views"]), 1)

    def test_staff_and_other_companies(self):
        view = self.full()
        other = Organization.objects.create(name="PT Lain")
        for email, org, role in (("hr@lain.id", other, "hr"), ("staf@beton.id", PayRunLine.objects.first().run.organization, "staff")):
            u = CustomUser.objects.create_user(email=email, password="pass12345!", full_name="X")
            OrganizationMembership.objects.create(organization=org, user=u, role=role)
            self.client.force_authenticate(u)
            r = self.client.get(VIEWS)
            if role == "hr":
                self.assertEqual(r.data["views"], [])
                self.client.delete(f"{VIEWS}{view}/")
                self.data(view, code=404)
            else:
                self.assertEqual(r.status_code, 403)
                self.assertEqual(self.client.post(VIEWS, {"name": "x", "columns": [{"key": "net"}]}, format="json").status_code, 403)
        self.assertEqual(len(PayrollSettings.for_org(PayRunLine.objects.first().run.organization).report_views), 1)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(ViewTests, _name, None)
