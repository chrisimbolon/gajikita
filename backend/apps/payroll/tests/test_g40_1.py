"""
G40-1 (22 Des 2026): "Upload buku pinjaman" — HR's own loan book (DKCB's "Pinjaman bulanan" layout, any other
company's columns, or SeeGaji's template) becomes SeeGaji's loans, after a preview, never twice, and can be undone.
Made-up people (PT Contoh Buku: Iqbal Contoh P-1, Andi Contoh P-2, Budi Contoh P-3); "today" is 26 Oct 2026, so the
oldest draft payroll is October.
"""
import io
import json
from datetime import date, datetime
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from openpyxl import Workbook, load_workbook
from rest_framework.test import APITestCase

from apps.authentication.models import CustomUser
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll import loan_book as B
from apps.payroll.models import EmployeeLoan, LoanBookUpload, PayrollSettings, PayRun, PayRunItem, PayRunLine

WIB = ZoneInfo("Asia/Jakarta")
RUNS, LOANS = "/api/hr/payroll/runs/", "/api/hr/payroll/loans/"
BOOK = "/api/hr/payroll/loans/book/"
TEMPLATE, UPLOADS = BOOK + "template/", BOOK + "uploads/"
HEAD = ["No", "Nama", "Posisi", "Join Date", "Basic Salary", "Sisa Pinjaman Lama", "Pengajuan", "Keterangan",
        "Di Setujui", "Total Pinjaman", "Total Jumlah di Potong", "Sisa Pinjaman Terbaru", "NOTES"]
SALARY = 7654321                                    # in the book and in another sheet: must never come back


_BOOKS = {}


def xlsx(sheets):
    """sheets: [(title, rows)] -> .xlsx bytes. G45-1a: the same sheets always give the same bytes (Excel stamps the
    time inside a file, so building one twice around a new second gave another checksum: "File ini berbeda")."""
    if repr(sheets) in _BOOKS:
        return _BOOKS[repr(sheets)]
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    _BOOKS[repr(sheets)] = buf.getvalue()
    return _BOOKS[repr(sheets)]


def dkcb(month_title, people):
    """DKCB's layout: title rows, header on row 5, a SUM row. people: (name, old, asked, approved, deducted, note)"""
    rows = [[], [None, "Pinjaman Karyawan Contoh"], [None, month_title], [], HEAD]
    for i, (name, old, asked, approved, ded, note) in enumerate(people, start=1):
        rows.append([i, name, "Driver", datetime(2024, 1, 2), SALARY, old, asked, None, approved, old + approved, ded,
                     old + approved - ded, note])
    rows.append([None, None, None, None, SALARY * len(people)])
    return xlsx([("Pinjaman bulanan", rows), ("Data Gaji (Real)", [["Nama", "Gaji Pokok"], ["Iqbal Contoh", SALARY]])])


class ReadingTests(SimpleTestCase):
    def test_finds_the_sheet_the_header_and_the_month(self):
        sheets = B.read_book("Data Pinjaman.xlsx", dkcb("October 2026", [("Iqbal Contoh", 2200000, 0, 0, 300000, "")]))
        title, rows = sheets[B.pick_sheet(sheets)]
        score, row, cols = B.find_header(rows)
        self.assertEqual((title, row), ("Pinjaman bulanan", 4))
        self.assertEqual(cols, {"name": 1, "old": 5, "asked": 6, "approved": 8, "deducted": 10, "remaining": 11,
                                "note": 12})                 # Basic Salary, Posisi, Total Pinjaman: never
        self.assertEqual(B.kind_of(cols), "monthly")
        self.assertEqual(B.detect_month(rows, row, "x.xlsx"), date(2026, 10, 1))
        self.assertEqual(B.month_in("Data Pinjaman Kasbon Oct 2026"), date(2026, 10, 1))
        self.assertEqual(B.month_in("Buku Des 2026"), date(2026, 12, 1))
        items = B.data_rows(rows, row, cols)
        self.assertEqual([x["name"] for x in items], ["Iqbal Contoh"])          # the SUM row is not a person

    def test_numbers_and_names(self):
        for raw, want in (("1.500.000", 1500000), ("Rp 1.500.000", 1500000), ("-", 0), ("1,500,000", 1500000),
                          (2200000.0, 2200000), ("300.000,00", 300000)):
            self.assertEqual(B.money(raw), (Decimal(want), True), raw)
        self.assertEqual(B.money("abc"), (None, False))
        self.assertEqual(B.money(-5), (None, False))
        self.assertTrue(B._same_person("M Iqbal Hidayat", "Muhammad Iqbal Hidayat"))
        self.assertTrue(B._same_person("Hernisah (Rony)", "Hernisah"))
        self.assertTrue(B._same_person("Marganda Hutasoid", "Marganda Hutasoit"))
        self.assertFalse(B._same_person("Basri", "Syaiful Bahri"))                 # G40-1e: one word, exact only
        self.assertTrue(B._same_person("Bahri", "Syaiful Bahri"))
        self.assertFalse(B._same_person("Andi Contoh", "Budi Contoh"))


class LoanBookTests(APITestCase):
    def setUp(self):
        self.now = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 10, 26, 10, tzinfo=WIB))
        self.now.start()
        self.addCleanup(self.now.stop)
        self.org = Organization.objects.create(name="PT Contoh Buku")
        self.hr = CustomUser.objects.create_user(email="hr@buku.id", password="pass12345!", full_name="HR Buku")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="hr")
        self.client.force_authenticate(self.hr)
        mk = lambda no, name: Employee.objects.create(organization=self.org, employee_no=no, full_name=name,
                                                      join_date=date(2025, 1, 6), base_rate=Decimal("2800000"),
                                                      bpjs_tk_enrolled=False)
        self.iqbal, self.andi, self.budi = mk("P-1", "Iqbal Contoh"), mk("P-2", "Andi Contoh"), mk("P-3", "Budi Contoh")
        self.oct = self.client.post(RUNS, {"month": "2026-10"}, format="json").data["run"]["id"]

    def send(self, data, name="Data Pinjaman Kasbon.xlsx", commit=False, checksum=None, code=None, **options):
        body = {"file": SimpleUploadedFile(name, data), "commit": "1" if commit else "0",
                "options": json.dumps(options)}
        if checksum:
            body["checksum"] = checksum
        r = self.client.post(BOOK, body, format="multipart")
        self.assertEqual(r.status_code, code or (201 if commit else 200), r.data)
        return r.data

    def row(self, d, name):
        return next(r for r in d["rows"] if r["file"]["name"] == name)

    def items(self, run_id, emp):
        return sorted(PayRunItem.objects.filter(line__run_id=run_id, line__employee=emp, code="pinjaman")
                      .values_list("amount", flat=True))

    def october(self):
        return dkcb("October 2026", [("Iqbal Contoh", 2200000, 0, 0, 300000, "lihat angsuran"),
                                     ("Andi Contoh", 0, 1000000, 500000, 500000, ""),
                                     ("Budi Contoh", 0, 0, 0, 0, "")])

    # ── DKCB's own book, month not yet paid ──
    def test_preview_saves_nothing_then_save_makes_the_loans(self):
        data = self.october()
        d = self.send(data)
        self.assertEqual((d["kind"], d["month"], d["paid"], d["start_month"]), ("monthly", "2026-10", False, "2026-10"))
        self.assertEqual(d["counts"], {"baru": 2, "kosong": 1})
        self.assertEqual((d["totals"]["owed_file"], d["totals"]["match"]), ("2700000", True))
        self.assertIn("Rp 300.000/bulan", self.row(d, "Iqbal Contoh")["text"])
        self.assertIn("Kasbon Oktober 2026 Rp 500.000, dipotong sekaligus", self.row(d, "Andi Contoh")["text"])
        self.assertEqual((d["totals"]["deduct_file"], d["totals"]["deduct_match"], d["typed"]), ("800000", True, None))
        self.assertEqual(EmployeeLoan.objects.count(), 0)                    # a preview changes nothing
        self.assertNotIn(str(SALARY), json.dumps(d, default=str))            # pay is never read
        self.assertNotIn("7.654.321", json.dumps(d, default=str))

        saved = self.send(data, commit=True, checksum=d["checksum"])
        self.assertTrue(saved["saved"])
        self.assertEqual(self.items(self.oct, self.iqbal), [Decimal("300000.00")])
        self.assertEqual(self.items(self.oct, self.andi), [Decimal("500000.00")])
        andi = EmployeeLoan.objects.get(employee=self.andi)
        self.assertEqual((andi.amount, andi.installment, andi.original_amount, andi.start_month),
                         (Decimal("500000.00"), Decimal("500000.00"), Decimal("1000000.00"), date(2026, 10, 1)))
        self.assertEqual(EmployeeLoan.objects.get(employee=self.iqbal).note, "lihat angsuran")
        loans = self.client.get(LOANS).data["loans"]
        self.assertTrue(all(l["from_book"] for l in loans))
        self.assertEqual(PayRunLine.objects.get(run_id=self.oct, employee=self.iqbal).loan_balance, Decimal("1900000.00"))

    def test_the_same_book_twice_changes_nothing(self):
        data = self.october()
        d = self.send(data)
        self.send(data, commit=True, checksum=d["checksum"])
        again = self.send(data)
        self.assertEqual(again["counts"], {"sama": 2, "kosong": 1})
        r = self.send(data, commit=True, checksum=again["checksum"], code=400)
        self.assertIn("Belum ada yang bisa disimpan", r["message"])
        self.assertEqual(EmployeeLoan.objects.count(), 2)

    def test_only_the_previewed_file_is_saved(self):
        d = self.send(self.october())
        other = dkcb("October 2026", [("Iqbal Contoh", 9000000, 0, 0, 300000, "")])
        r = self.send(other, commit=True, checksum=d["checksum"], code=400)
        self.assertIn("berbeda dari yang dipratinjau", r["message"])
        self.assertEqual(EmployeeLoan.objects.count(), 0)

    def test_a_typed_deduction_is_replaced_and_undo_puts_it_back(self):
        line = PayRunLine.objects.get(run_id=self.oct, employee=self.andi)
        PayRunItem.objects.create(organization=self.org, line=line, kind="deduction", code="pinjaman",
                                  label="Pinjaman / kasbon", amount=Decimal("500000"))
        d = self.send(self.october())
        self.assertIn("Menggantikan potongan manual Rp 500.000", self.row(d, "Andi Contoh")["text"])
        self.assertEqual((d["typed"]["people"], d["typed"]["replaced"], d["typed"]["conflict"]), (1, 1, 0))
        self.assertTrue(d["totals"]["deduct_match"])
        self.send(self.october(), commit=True, checksum=d["checksum"])
        self.assertEqual(self.items(self.oct, self.andi), [Decimal("500000.00")])               # not twice
        up = self.client.get(UPLOADS).data["uploads"][0]
        self.assertEqual((up["created"], up["typed"], up["can_undo"]), (2, 1, True))
        r = self.client.post(f"{UPLOADS}{up['id']}/undo/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(EmployeeLoan.objects.count(), 0)
        self.assertEqual(self.items(self.oct, self.andi), [Decimal("500000.00")])               # the typed one, back
        self.assertTrue(PayRunItem.objects.get(line=line, code="pinjaman").loan_id is None)
        self.assertEqual(self.items(self.oct, self.iqbal), [])
        self.assertEqual(self.client.post(f"{UPLOADS}{up['id']}/undo/").status_code, 400)

    def test_undo_is_refused_once_the_payroll_is_locked(self):
        d = self.send(self.october())
        self.send(self.october(), commit=True, checksum=d["checksum"])
        PayRun.objects.filter(pk=self.oct).update(status=PayRun.Status.LOCKED)
        up = self.client.get(UPLOADS).data["uploads"][0]
        self.assertFalse(up["can_undo"])
        r = self.client.post(f"{UPLOADS}{up['id']}/undo/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("dikunci", r.data["message"])
        self.assertEqual(EmployeeLoan.objects.count(), 2)

    def test_a_running_loan_already_in_seegaji_is_compared(self):
        self.client.post(LOANS, {"employee": str(self.iqbal.pk), "amount": "2500000", "installment": "300000",
                                 "start_month": "2026-10", "note": ""}, format="json")
        book = dkcb("October 2026", [("Iqbal Contoh", 2500000, 0, 0, 300000, "")])
        self.assertEqual(self.row(self.send(book), "Iqbal Contoh")["status"], "sama")   # typed by HR: never twice
        PayRun.objects.filter(pk=self.oct).update(status=PayRun.Status.LOCKED)
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 11, 26, 10, tzinfo=WIB)):
            self.client.post(RUNS, {"month": "2026-11"}, format="json")
        nov = dkcb("November 2026", [("Iqbal Contoh", 2200000, 0, 0, 300000, "")])
        self.assertEqual(self.row(self.send(nov), "Iqbal Contoh")["status"], "sama")
        nov = dkcb("November 2026", [("Iqbal Contoh", 2000000, 0, 0, 500000, "")])
        d = self.send(nov)
        r = self.row(d, "Iqbal Contoh")
        self.assertEqual(r["status"], "berubah")
        self.assertIn("SeeGaji Rp 2.200.000 → buku Rp 2.000.000", r["text"])
        self.send(nov, commit=True, checksum=d["checksum"])
        loan = EmployeeLoan.objects.get(employee=self.iqbal)
        self.assertEqual((loan.amount, loan.installment), (Decimal("2300000.00"), Decimal("500000.00")))  # 300k paid

    def test_a_different_kasbon_already_in_seegaji_is_left_to_hr(self):
        self.client.post(LOANS, {"employee": str(self.andi.pk), "amount": "400000", "installment": "400000",
                                 "start_month": "2026-10", "note": ""}, format="json")
        r = self.row(self.send(self.october()), "Andi Contoh")
        self.assertEqual(r["status"], "cek")
        self.assertIn("sudah ada kasbon", r["text"])

    # ── a month already paid: only what is left is carried ──
    def test_a_paid_month_carries_the_balance(self):
        sep = dkcb("September 2026", [("Iqbal Contoh", 2500000, 0, 0, 300000, ""),
                                      ("Andi Contoh", 0, 500000, 500000, 500000, "")])
        d = self.send(sep)
        self.assertEqual((d["paid"], d["paid_suggested"], d["start_month"]), (True, True, "2026-10"))
        self.assertEqual(d["counts"], {"baru": 1, "lunas": 1})
        self.assertEqual(d["totals"]["owed_file"], "2200000")
        self.send(sep, commit=True, checksum=d["checksum"])
        loan = EmployeeLoan.objects.get(employee=self.iqbal)
        self.assertEqual((loan.amount, loan.installment, loan.start_month),
                         (Decimal("2200000.00"), Decimal("300000.00"), date(2026, 10, 1)))
        self.assertEqual(self.items(self.oct, self.andi), [])

    def test_a_paid_book_over_a_month_already_typed_by_hand(self):
        line = PayRunLine.objects.get(run_id=self.oct, employee=self.iqbal)
        PayRunItem.objects.create(organization=self.org, line=line, kind="deduction", code="pinjaman",
                                  label="Pinjaman / kasbon", amount=Decimal("300000"))
        sep = dkcb("September 2026", [("Iqbal Contoh", 2500000, 0, 0, 300000, ""),
                                      ("Zaki Lain", 0, 500000, 500000, 500000, "")])
        d = self.send(sep)
        r = self.row(d, "Iqbal Contoh")
        self.assertEqual(r["status"], "cek")
        self.assertIn("sudah memotong Rp 300.000 (diketik manual)", r["text"])
        self.assertEqual((d["typed"]["people"], d["typed"]["conflict"], d["will_save"]), (1, 1, 0))
        self.assertEqual([g["name"] for g in d["totals"]["gap"]], ["Iqbal Contoh"])
        self.assertEqual(self.row(d, "Zaki Lain")["text"], "Tidak dikenal, tidak ada sisa: diabaikan.")
        self.assertTrue(any("potongan pinjaman diketik manual Rp 300.000" in w for w in r["why"]))
        self.assertIn("Belum ada yang bisa disimpan",
                      self.send(sep, commit=True, checksum=d["checksum"], code=400)["message"])

    # ── G40-1c: never twice across months ──
    def test_a_month_before_the_first_payroll_cannot_be_used_as_not_paid(self):
        sep = dkcb("September 2026", [("Andi Contoh", 0, 500000, 500000, 500000, "")])
        d = self.send(sep, paid=False)
        self.assertIn("tidak punya Payroll September 2026", d["problem"])
        self.assertEqual(d["rows"], [])
        self.assertIsNone(self.send(sep)["problem"])                          # «Sudah»: fine

    def test_a_loan_starting_later_in_seegaji_is_left_to_hr(self):
        self.client.post(LOANS, {"employee": str(self.iqbal.pk), "amount": "2500000", "installment": "300000",
                                 "start_month": "2026-11", "note": ""}, format="json")
        r = self.row(self.send(self.october()), "Iqbal Contoh")
        self.assertEqual(r["status"], "cek")
        self.assertIn("sudah punya pinjaman mulai November 2026", r["text"])

    def test_a_later_kasbon_from_the_phone_is_not_the_same_loan(self):          # G40-1d
        from apps.payroll.models import KasbonRequest
        loan = EmployeeLoan.objects.create(organization=self.org, employee=self.iqbal, amount=Decimal("750000"),
                                           installment=Decimal("750000"), start_month=date(2026, 11, 1))
        KasbonRequest.objects.create(organization=self.org, employee=self.iqbal, amount=Decimal("750000"),
                                     status="paid", loan=loan)
        r = self.row(self.send(self.october()), "Iqbal Contoh")
        self.assertEqual(r["status"], "baru")
        self.assertTrue(any("mulai November 2026" in w for w in r["warnings"]))

    def test_a_deduction_typed_in_a_later_payroll_is_not_doubled(self):
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 11, 26, 10, tzinfo=WIB)):
            nov = self.client.post(RUNS, {"month": "2026-11"}, format="json").data["run"]["id"]
        line = PayRunLine.objects.get(run_id=nov, employee=self.iqbal)
        PayRunItem.objects.create(organization=self.org, line=line, kind="deduction", code="pinjaman",
                                  label="Pinjaman / kasbon", amount=Decimal("300000"))
        d = self.send(self.october())
        r = self.row(d, "Iqbal Contoh")
        self.assertEqual(r["status"], "cek")
        self.assertIn("juga sudah memotong Rp 300.000 (diketik manual)", r["text"])
        self.assertEqual(self.row(d, "Andi Contoh")["status"], "baru")       # a kasbon taken whole in October: fine

    def test_a_locked_month_cannot_be_changed(self):
        PayRun.objects.filter(pk=self.oct).update(status=PayRun.Status.LOCKED)
        d = self.send(self.october(), paid=False)
        self.assertIn("sudah dikunci", d["problem"])
        self.assertEqual(d["rows"], [])

    # ── names ──
    def test_an_unknown_name_is_picked_or_skipped(self):
        book = dkcb("October 2026", [("Citra Tidak Ada", 0, 100000, 100000, 100000, ""),
                                     ("Zaki Lain", 0, 0, 0, 0, "")])
        d = self.send(book)
        self.assertEqual(self.row(d, "Citra Tidak Ada")["status"], "nama")
        self.assertEqual(self.row(d, "Zaki Lain")["status"], "kosong")
        self.assertFalse(d["totals"]["match"])
        d = self.send(book, rows={"6": {"employee": str(self.budi.pk)}})
        self.assertEqual((self.row(d, "Citra Tidak Ada")["status"], self.row(d, "Citra Tidak Ada")["match"]),
                         ("baru", "chosen"))
        d = self.send(book, rows={"6": {"employee": "skip"}})
        self.assertEqual(self.row(d, "Citra Tidak Ada")["status"], "lewati")

    def test_a_look_alike_row_never_blocks_the_real_one(self):                  # G40-1e
        Employee.objects.create(organization=self.org, employee_no="P-4", full_name="Syaiful Bahri",
                                join_date=date(2025, 1, 6), base_rate=Decimal("2800000"), bpjs_tk_enrolled=False)
        book = dkcb("October 2026", [("Syaiful Bahri", 0, 500000, 500000, 500000, ""),
                                     ("Basri", 0, 500000, 500000, 500000, ""),
                                     ("Syaiful Bahrii", 0, 500000, 500000, 500000, "")])
        d = self.send(book)
        self.assertEqual(self.row(d, "Syaiful Bahri")["status"], "baru")
        self.assertEqual(self.row(d, "Basri")["status"], "nama")                    # never «Syaiful Bahri»
        r = self.row(d, "Syaiful Bahrii")                                          # looked alike: back to the choice
        self.assertEqual((r["status"], r["employee"]), ("nama", None))
        self.assertIn("sudah ada di baris 6", r["text"])

    def test_another_companys_people_are_never_matched(self):
        other = Organization.objects.create(name="PT Lain")
        Employee.objects.create(organization=other, employee_no="X-1", full_name="Zaki Lain",
                                join_date=date(2025, 1, 6), base_rate=Decimal("1"), bpjs_tk_enrolled=False)
        d = self.send(dkcb("October 2026", [("Zaki Lain", 0, 100000, 100000, 100000, "")]))
        self.assertEqual(self.row(d, "Zaki Lain")["status"], "nama")
        self.assertEqual(d["rows"][0]["candidates"], [])

    # ── another company's layout: pick the columns once ──
    def test_pick_the_columns_and_remember_them(self):
        book = xlsx([("Des", [["Pekerja", "Hutang Akhir", "Bayar Bln"], ["Andi Contoh", 600000, 200000]])])
        d = self.send(book, name="Rekap Hutang Des 2026.xlsx")
        self.assertTrue(d["problem"])
        self.assertEqual(d["head_rows"][0], {"row": 1, "text": "Pekerja · Hutang Akhir · Bayar Bln"})
        d = self.send(book, name="Rekap Hutang Des 2026.xlsx", header_row=1)
        self.assertTrue(d["problem"])
        self.assertEqual([h["title"] for h in d["headers"]], ["Pekerja", "Hutang Akhir", "Bayar Bln"])
        cols = {"name": 0, "remaining": 1, "installment": 2}
        d = self.send(book, name="Rekap Hutang Des 2026.xlsx", columns=cols, header_row=1, month="2026-10")
        self.assertEqual((d["kind"], d["counts"]), ("balance", {"baru": 1}))
        self.send(book, name="Rekap Hutang Des 2026.xlsx", commit=True, checksum=d["checksum"], columns=cols,
                  header_row=1, month="2026-10", remember=True)
        self.assertEqual(PayrollSettings.for_org(self.org).loan_book_columns,
                         {"name": "pekerja", "remaining": "hutang akhir", "installment": "bayar bln"})
        again = self.send(book, name="Rekap Hutang Des 2026.xlsx", month="2026-10")
        self.assertIsNone(again["problem"])
        self.assertEqual(again["counts"], {"sama": 1})

    # ── SeeGaji's own template ──
    def test_the_template_round_trip(self):
        self.client.post(LOANS, {"employee": str(self.iqbal.pk), "amount": "2200000", "installment": "300000",
                                 "start_month": "2026-10", "note": ""}, format="json")
        r = self.client.get(TEMPLATE)
        self.assertEqual(r.status_code, 200)
        data = b"".join(r.streaming_content) if r.streaming else r.content
        ws = load_workbook(io.BytesIO(data)).active
        rows = {ws.cell(row=i, column=1).value: (ws.cell(row=i, column=3).value, ws.cell(row=i, column=4).value)
                for i in range(4, ws.max_row + 1)}
        self.assertEqual(rows["P-1"], (2200000, 300000))
        self.assertEqual(rows["P-2"], (None, None))
        d = self.send(data, name="Buku_pinjaman_SeeGaji_2026-10.xlsx")
        self.assertEqual((d["kind"], d["start_month"]), ("balance", "2026-10"))
        self.assertEqual(d["counts"], {"sama": 1, "kosong": 2})

    def test_staff_hr_never(self):
        staff = CustomUser.objects.create_user(email="staf@buku.id", password="pass12345!", full_name="Staf")
        OrganizationMembership.objects.create(organization=self.org, user=staff, role="staff", employee=self.budi)
        self.client.force_authenticate(staff)
        for r in (self.client.get(TEMPLATE), self.client.get(UPLOADS),
                  self.client.post(BOOK, {"file": SimpleUploadedFile("a.xlsx", self.october())}, format="multipart")):
            self.assertEqual(r.status_code, 403)
