# =============================================================================
# === backend/apps/payroll/models.py ===
# =============================================================================
"""
Payroll in the database (G8b part 1, 1 Nov 2026).

  PayrollSettings  one per company: period, overtime mode and rates, meal allowance,
                   late fine, BPJS JKK rate, UMK. Feeds engine.PayrollRules.
  PayRun           one pay period of one company: draft -> locked.
  PayRunLine       one employee in a run: the numbers taken from attendance and leave
                   ("auto"), HR's corrections ("override"), and the calculated slip.
  PayRunItem       an extra line on one employee's slip: per-m3 pay, an incentive, a loan
                   repayment, PPh 21, any deduction. "Recurring" items are copied into
                   the next run automatically (e.g. Insentif BPJS Kesehatan).
  EmployeeLoan     G13 part 2: a loan or kasbon entered once; every draft run deducts it (loans.py).
"""
import uuid
from datetime import time
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel

from . import engine


class PayrollSettings(TenantScopedModel):
    class OvertimeMode(models.TextChoices):
        PP35 = engine.PP35, "Sesuai PP 35/2021"
        FLAT = engine.FLAT, "Tarif tetap perusahaan"

    class Rounding(models.TextChoices):
        EXACT        = engine.EXACT,        "Per menit"
        NEAREST_HALF = engine.NEAREST_HALF, "Dibulatkan ke 0,5 jam terdekat"
        DOWN_HALF    = engine.DOWN_HALF,    "Dibulatkan ke bawah per 0,5 jam"
        HALF_DOWN    = engine.HALF_DOWN,    "Blok 15/45 menit (1-15 = 0, 16-45 = 0,5, 46-60 = 1)"   # G12e

    class MealRule(models.TextChoices):
        NONE         = "none",         "Tidak ada"
        OVERTIME_DAY = "overtime_day", "Per hari lembur"
        PRESENT_DAY  = "present_day",  "Per hari hadir"
        LATE_OUT     = "late_out",     "Per hari pulang malam"          # G12d

    organization      = models.OneToOneField("organizations.Organization", on_delete=models.CASCADE,
                                             related_name="payroll_settings")
    period_start_day  = models.PositiveSmallIntegerField(default=26, verbose_name="Periode mulai tanggal")
    pay_day           = models.PositiveSmallIntegerField(default=5, verbose_name="Tanggal gajian")
    daily_divisor     = models.PositiveSmallIntegerField(default=30, verbose_name="Pembagi gaji harian")
    overtime_mode     = models.CharField(max_length=10, choices=OvertimeMode.choices, default=OvertimeMode.PP35)
    overtime_rounding = models.CharField(max_length=15, choices=Rounding.choices, default=Rounding.EXACT)
    flat_overtime_hour = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    flat_rest_day     = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    meal_rule         = models.CharField(max_length=15, choices=MealRule.choices, default=MealRule.NONE)
    meal_allowance    = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    meal_late_after   = models.TimeField(default=time(19, 0), verbose_name="Pulang malam setelah jam")  # G12d; G12h.1: at or after (label kept: no migration)
    # G12e: DKCB's 'Note' sheet, each one a company setting
    meal_midnight_extra = models.BooleanField(default=False, verbose_name="Uang makan lagi jika lewat 00:00")
    breakfast_allowance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"),
                                              verbose_name="Uang sarapan", help_text="0 = tidak ada")
    breakfast_before  = models.TimeField(default=time(7, 0), verbose_name="Sarapan jika masuk sebelum jam")
    overtime_min_minutes = models.PositiveSmallIntegerField(default=30, verbose_name="Lembur mulai dihitung (menit)")
    overtime_daily_cap_minutes = models.PositiveSmallIntegerField(                                      # G12g
        null=True, blank=True, default=None, verbose_name="Batas lembur per hari kerja saat setujui massal (menit)",
        help_text="Kosong = tanpa batas: lembur disetujui sesuai jam absen.")
    night_ot_rules    = models.JSONField(default=list, blank=True, verbose_name="Masuk siang setelah lembur malam",
                                         help_text='[{"until": "01:59", "start": "10:00"}, ...], see night_rules.py')
    # G26-1 (Anthony, 27 Nov 2026): "insentif kubikasi harus muncul kubikasinya". See piece_rates.py.
    # G29-1 (Anthony, WA 9 Des 2026: "Boleh"): pengajuan kasbon dari HP, switched OFF by default. See kasbon_rules.py.
    kasbon_requests   = models.JSONField(default=dict, blank=True, verbose_name="Pengajuan kasbon dari HP",
                                         help_text='{"enabled": false, "approver": "hr", ...}, see kasbon_rules.py')
    # G40-1: the columns HR picked once for its own loan book ("Ingat pilihan ini"), by header title, see loan_book.py
    loan_book_columns = models.JSONField(default=dict, blank=True, verbose_name="Kolom buku pinjaman (Excel)",
                                         help_text='{"name": "karyawan", "remaining": "saldo hutang", ...}')
    piece_rates       = models.JSONField(default=list, blank=True, verbose_name="Tarif per satuan",
                                         help_text='[{"code": "kubikasi_tm", "label": "Kubikasi TM", "unit": "m3", '
                                                   '"rate": "6000.00"}], see piece_rates.py')
    late_fine_per_minute   = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    late_tolerance_minutes = models.PositiveSmallIntegerField(default=0)
    # G17-1: DKCB Note sheet "tidak clock out tp ada clock in / tidak clock in tp ada clock out: potong 1/2 hari"
    single_tap_half_day = models.BooleanField(default=False, verbose_name="Tap sekali = potong ½ hari")
    # G35-1: lupa finger / tugas luar may be asked this many days after the period (attendance/ask_deadline.py)
    ask_days_after    = models.PositiveSmallIntegerField(
        default=5, verbose_name="Pengajuan karyawan masih bisa setelah periode (hari)")
    # G33-6: Saran SeeGaji asks HR about a missing clock-out (attendance/pulang_questions.py). It only asks.
    ask_missing_out = models.BooleanField(default=True, verbose_name="Tanya HR bila jam pulang belum ada")
    ask_missing_out_minutes = models.PositiveSmallIntegerField(
        default=30, verbose_name="Tap pagi ditanya bila lebih awal dari jam masuk (menit)")
    # G25-5b-3 (visit sheet Q41): an approved izin terlambat never cuts ½ / 1 hari; is the per-minute fine still due?
    late_permit_fine = models.BooleanField(default=True,
                                           verbose_name="Izin terlambat (disetujui atasan) tetap didenda per menit")
    # G13-4 / G25-5a / G25-5a2: late / early leave long enough = ½ or 1 day instead of the per-minute fine; one
    # table with start dates (engine.py "G25-5a2"; migration 0022 moved the old three fields into it)
    late_rules = models.JSONField(blank=True, default=list, verbose_name="Aturan terlambat & pulang cepat",
                                  help_text='[{"from": null, "late": {"minutes": 121, "halves": 1}, "early": ...}], '
                                            "see engine.py G25-5a2")
    # G13-4: "sarapan dibayar jika masuk sebelum jam 7 pagi dan ada SPL" (SPL = overtime HR paid that day)
    breakfast_needs_overtime = models.BooleanField(default=False, verbose_name="Sarapan hanya jika hari itu ada lembur (SPL)")
    # G23-1 (Anthony, 27 Nov 2026): "uang makan pulang malam: lembur harus disetujui". Only for people paid overtime.
    meal_needs_overtime = models.BooleanField(
        default=False, verbose_name="Uang makan pulang malam hanya jika lembur hari itu disetujui",
        help_text="Hanya untuk karyawan yang berhak lembur. Sopir tanpa lembur tetap dihitung dari jam pulang.")
    bpjs_base_includes_allowance = models.BooleanField(default=True)
    jkk_rate          = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal("0.0024"),
                                            help_text="0.0024 / 0.0054 / 0.0089 / 0.0127 / 0.0174 (kelompok risiko 1-5)")
    minimum_wage      = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"),
                                            verbose_name="UMK", help_text="0 = tidak dicek")
    # G16-1: Jaminan Pensiun, for employees ticked "Ikut JP"
    jp_employee_rate  = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal("0.0100"))
    jp_company_rate   = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal("0.0200"))
    jp_wage_cap       = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"),
                                            verbose_name="Batas upah JP",
                                            help_text="Dari surat BPJS Ketenagakerjaan, berubah tiap tahun. 0 = belum diisi")
    jp_employee_by_company = models.BooleanField(default=False, verbose_name="JP 1% karyawan ditanggung perusahaan")
    # G16-1: PPh 21 (Pak Holan, 20 Nov 2026); used by pph21_preview now, by the slip when PPh 21 is switched on
    pph21_late_reduces_bruto = models.BooleanField(default=True,
                                                   verbose_name="Potongan keterlambatan mengurangi bruto PPh 21")
    pph21_company_jht_in_bruto = models.BooleanField(
        default=True, verbose_name="JHT 2% karyawan yang ditanggung perusahaan masuk bruto PPh 21")
    pph21_company_jp_in_bruto = models.BooleanField(                                   # G16-5a (D78)
        default=True, verbose_name="JP 1% karyawan yang ditanggung perusahaan masuk bruto PPh 21")
    # G16-3: PPh 21 on the slip (off until the company is ready; locked payrolls never change)
    pph21_enabled = models.BooleanField(default=False, verbose_name="Hitung PPh 21 di slip")
    # G16-2: which month a payroll belongs to for PPh 21 (and so which payroll settles the year in December)
    # G17-E1: where overtime approval comes from (UU 27/2026 Pasal 116 ayat 1: a written / digital order)
    overtime_source = models.CharField(max_length=10, default="decision", verbose_name="Persetujuan lembur",
                                       choices=[("decision", "Keputusan HR per hari"), ("spl", "SPL")])
    # G16-5a (D76, D79): the law ("earliest") is the default for NEW companies; existing ones keep their choice.
    # A change is dated: periods ending on or after `since` follow the new rule, earlier ones the history.
    pph21_tax_month = models.CharField(max_length=12, default="earliest", verbose_name="Masa pajak ikut",
                                       choices=[("earliest", "Yang lebih dulu: dibayar atau periode selesai (aturan)"),
                                                ("paid", "Bulan dibayar"), ("period_end", "Bulan periode berakhir")])
    pph21_tax_month_since = models.DateField(null=True, blank=True,
                                             verbose_name="Masa pajak: berlaku untuk periode yang berakhir sejak")
    pph21_tax_month_history = models.JSONField(default=list, blank=True,
                                               verbose_name="Aturan masa pajak sebelumnya")
    # G16-4: hak akhir (UU 27/2026 Pasal 233 and 250)
    separation_pay_months = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("1"),
                                                verbose_name="Uang pisah (bulan upah)",
                                                help_text="Bila PK / PP / PKB tidak mengatur: paling sedikit 1 bulan")
    small_business = models.BooleanField(default=False, verbose_name="Usaha mikro / kecil (hak akhir sesuai kesepakatan)")
    # on the printed slip (G8b part 2)
    # G33-1: slip_address is no longer read (the slip uses Profil perusahaan); kept one release for a safe rollback
    slip_address      = models.TextField(blank=True, default="", verbose_name="Alamat di slip")
    slip_place        = models.CharField(max_length=60, blank=True, default="", verbose_name="Tempat di slip")
    slip_signer       = models.CharField(max_length=60, blank=True, default="HRD", verbose_name="Penanda tangan slip")
    # G42 (24 Des 2026): the slip on the worker's phone (phone_slip.py): on/off, when it shows, from which month
    phone_slips       = models.JSONField(default=dict, blank=True, verbose_name="Slip gaji di HP")
    # G43-3a (26 Des 2026): the signature boxes under «Cetak rekapan» (rekap_signatures.py); empty = none, as before
    rekap_signatures  = models.JSONField(default=list, blank=True, verbose_name="Tanda tangan rekapan")
    # G45-4a (29 Des 2026): the saved column views of Laporan -> Daftar gaji (report_columns.py); empty = the standard one
    report_views      = models.JSONField(default=list, blank=True, verbose_name="Tampilan laporan daftar gaji")
    updated_at        = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Pengaturan payroll"

    @classmethod
    def for_org(cls, organization):
        obj, _ = cls.objects.get_or_create(organization=organization)
        return obj

    def rules(self, working_days="123456"):
        return engine.PayrollRules(
            period_start_day=self.period_start_day, pay_day=self.pay_day, working_days=working_days,
            daily_divisor=self.daily_divisor, overtime_mode=self.overtime_mode,
            overtime_rounding=self.overtime_rounding, flat_overtime_hour=self.flat_overtime_hour,
            flat_rest_day=self.flat_rest_day, meal_allowance=self.meal_allowance,
            breakfast_allowance=self.breakfast_allowance,                                  # G12e
            late_fine_per_minute=self.late_fine_per_minute, late_tolerance_minutes=self.late_tolerance_minutes,
            bpjs_base_includes_allowance=self.bpjs_base_includes_allowance, jkk=self.jkk_rate,
            minimum_wage=self.minimum_wage,
            jp_employee=self.jp_employee_rate, jp_company=self.jp_company_rate,                # G16-1
            jp_wage_cap=self.jp_wage_cap, jp_by_company=self.jp_employee_by_company,
        )


class Pph21Opening(TenantScopedModel):
    """
    G16-2 (21 Nov 2026): saldo awal PPh 21 — one employee's tax months in a year before the company's first SeeGaji
    payroll (from the old book or Coretax bukti potong). Used by the yearly PPh 21 (pph21_year.py).
    """
    class Source(models.TextChoices):
        MANUAL = "manual", "Diisi HR"
        CSV    = "csv",    "File CSV"

    id       = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="pph21_openings")
    year     = models.PositiveSmallIntegerField(verbose_name="Tahun")
    months   = models.PositiveSmallIntegerField(default=0, verbose_name="Jumlah bulan")
    # G16-5b (D77): which masa the saldo awal covers (1-12 of `year`), so SeeGaji can see an overlap or a gap with
    # its own payrolls; empty = only the count of months is known (the G16-2 way, still accepted, shown amber)
    masa_from = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Masa dari (bulan)")
    masa_to   = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Masa sampai (bulan)")
    bruto    = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0"), verbose_name="Bruto")
    pph      = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0"), verbose_name="PPh 21 dipotong")
    iuran    = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0"),
                                   verbose_name="Iuran JHT/JP karyawan")
    note     = models.CharField(max_length=200, blank=True, default="")
    source   = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Saldo awal PPh 21"
        unique_together = [("employee", "year")]
        ordering = ["year", "employee__full_name"]


class PayRun(TenantScopedModel):
    class Status(models.TextChoices):
        DRAFT  = "draft",  "Draft"
        LOCKED = "locked", "Dikunci"

    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name         = models.CharField(max_length=60, verbose_name="Nama")          # "Payroll Oktober 2026"
    period_start = models.DateField()
    period_end   = models.DateField()
    pay_date     = models.DateField(null=True, blank=True)
    status       = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    # G16-5a: the masa pajak frozen when the payroll is locked (it is what was reported); never moves after that
    masa_year    = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Masa pajak (tahun)")
    masa_month   = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Masa pajak (bulan)")
    calculated_at = models.DateTimeField(null=True, blank=True)
    created_by   = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    locked_by    = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    locked_at    = models.DateTimeField(null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Pay run"
        ordering = ["-period_start"]
        unique_together = [("organization", "period_start")]

    def __str__(self):
        return f"{self.name} ({self.period_start} - {self.period_end})"

    @property
    def is_locked(self):
        return self.status == self.Status.LOCKED


class PayRunLine(TenantScopedModel):
    id        = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run       = models.ForeignKey(PayRun, on_delete=models.CASCADE, related_name="lines")
    employee  = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="pay_lines")
    auto      = models.JSONField(default=dict, blank=True)       # numbers from attendance and leave
    override  = models.JSONField(default=dict, blank=True)       # HR's corrections of those numbers
    note      = models.CharField(max_length=255, blank=True, default="")
    result    = models.JSONField(default=dict, blank=True)       # the calculated slip
    gross     = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    deductions = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    net       = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    employer_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    warning_count = models.PositiveSmallIntegerField(default=0)
    loan_balance  = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                        verbose_name="Sisa pinjaman (di slip)")       # until the loan module (G8b part 2)

    class Meta:
        verbose_name = verbose_name_plural = "Baris pay run"
        ordering = ["employee__full_name"]
        unique_together = [("run", "employee")]

    def _resolve_organization(self):
        return self.run.organization if self.run_id else None


class PayRunItem(TenantScopedModel):
    class Kind(models.TextChoices):
        EARNING   = "earning",   "Penghasilan"
        DEDUCTION = "deduction", "Potongan"

    id        = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    line      = models.ForeignKey(PayRunLine, on_delete=models.CASCADE, related_name="items")
    kind      = models.CharField(max_length=10, choices=Kind.choices)
    code      = models.SlugField(max_length=40)                  # "kubikasi_tm", "loan", "pph21"...
    label     = models.CharField(max_length=80)
    amount    = models.DecimalField(max_digits=14, decimal_places=2)
    quantity  = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    unit      = models.CharField(max_length=15, blank=True, default="")
    rate      = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                    verbose_name="Tarif per satuan yang dipakai")                     # G26-1
    recurring = models.BooleanField(default=False, verbose_name="Ulangi tiap bulan")
    note      = models.CharField(max_length=255, blank=True, default="")
    loan      = models.ForeignKey("EmployeeLoan", null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="repayments")                            # G13 part 2
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Item pay run"
        ordering = ["kind", "created_at"]

    def _resolve_organization(self):
        return self.line.organization if self.line_id else None


class LoanBookUpload(TenantScopedModel):
    """G40-1 (22 Des 2026): one "Upload buku pinjaman" that was saved: what it did, so it can be shown and undone.
    `changes` (see loan_book.py): [{"t": "create", "loan": id, "after": {...}}, {"t": "update", "loan": id,
    "before": {...}, "after": {...}}, {"t": "typed", "line": id, ...item}] — "typed" = a Pinjaman item HR had typed
    by hand in the draft payroll, replaced by the book."""
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file_name   = models.CharField(max_length=200)
    checksum    = models.CharField(max_length=64)
    sheet       = models.CharField(max_length=100, blank=True, default="")
    kind        = models.CharField(max_length=10)                    # "monthly" | "balance"
    book_month  = models.DateField(null=True, blank=True, verbose_name="Buku bulan")
    paid        = models.BooleanField(default=False, verbose_name="Bulan buku sudah digaji")
    start_month = models.DateField(verbose_name="Mulai berlaku di payroll bulan")
    summary     = models.JSONField(default=dict, blank=True)
    changes     = models.JSONField(default=list, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    undone_by   = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    undone_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Upload buku pinjaman"
        ordering = ["-uploaded_at"]


class EmployeeLoan(TenantScopedModel):
    """G13 part 2 (15 Nov 2026): a loan or kasbon, entered once. See loans.py."""
    class Status(models.TextChoices):
        ACTIVE    = "active",    "Aktif"
        CANCELLED = "cancelled", "Dihentikan"

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee    = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="loans")
    amount      = models.DecimalField(max_digits=14, decimal_places=2,
                                      verbose_name="Sisa yang harus dibayar (saat dicatat)")
    # G17-9: the figure in HR's book, for reading only: the loan's full amount (a running loan: what was lent at
    # the start), or what a kasbon asked for. Deductions always follow `amount`.
    original_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                          verbose_name="Jumlah awal / pengajuan (opsional)")
    installment = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="Potongan per bulan")
    start_month = models.DateField(verbose_name="Mulai dipotong (bulan gaji, tanggal 1)")
    note        = models.CharField(max_length=120, blank=True, default="")
    status      = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_by  = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    created_at  = models.DateTimeField(auto_now_add=True)
    book_upload = models.ForeignKey(LoanBookUpload, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="loans", verbose_name="Dari upload buku pinjaman")   # G40-1

    class Meta:
        verbose_name = verbose_name_plural = "Pinjaman karyawan"
        ordering = ["start_month", "created_at"]

    @property
    def is_kasbon(self):
        return self.installment >= self.amount

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class KasbonRequest(TenantScopedModel):
    """G29-1 (9 Des 2026): a kasbon / cicilan a worker asked for on his phone. Nothing is deducted until HR hands the
    money over ("Dicairkan"): that creates the EmployeeLoan (`loan`). See kasbon.py and kasbon_rules.py."""
    class Kind(models.TextChoices):
        KASBON  = "kasbon",  "Kasbon"
        CICILAN = "cicilan", "Pinjaman cicilan"

    class Status(models.TextChoices):
        ATASAN    = "atasan",    "Menunggu atasan"
        HR        = "hr",        "Menunggu HR"
        APPROVED  = "approved",  "Disetujui, belum dicairkan"
        PAID      = "paid",      "Dicairkan"
        REJECTED  = "rejected",  "Ditolak"
        CANCELLED = "cancelled", "Dibatalkan"

    class Via(models.TextChoices):
        TUNAI    = "tunai",    "Tunai"
        TRANSFER = "transfer", "Transfer"

    id            = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee      = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="kasbon_requests")
    kind          = models.CharField(max_length=10, choices=Kind.choices, default=Kind.KASBON, verbose_name="Jenis")
    amount        = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="Jumlah")
    months        = models.PositiveSmallIntegerField(default=1, verbose_name="Lama cicilan (bulan)")
    reason        = models.CharField(max_length=200, blank=True, default="", verbose_name="Keperluan")
    # G29-4: finance approves the exact amount (at most what was asked; empty = as asked), and a request over the
    # monthly limit when it was sent is kept as such ("perlu persetujuan khusus")
    approved_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                          verbose_name="Jumlah disetujui")
    above_limit   = models.BooleanField(default=False, verbose_name="Melebihi batas saat diajukan")
    status        = models.CharField(max_length=10, choices=Status.choices, default=Status.HR)
    atasan_by     = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    atasan_at     = models.DateTimeField(null=True, blank=True)
    atasan_note   = models.CharField(max_length=200, blank=True, default="")
    decided_by    = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    decided_at    = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=200, blank=True, default="")
    paid_on       = models.DateField(null=True, blank=True, verbose_name="Tanggal dicairkan")
    paid_via      = models.CharField(max_length=10, choices=Via.choices, blank=True, default="",
                                     verbose_name="Dicairkan lewat")
    paid_by       = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    paid_at       = models.DateTimeField(null=True, blank=True)
    loan          = models.OneToOneField(EmployeeLoan, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="request")
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Pengajuan kasbon"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "status"], name="payroll_kasbon_org_status"),
                   models.Index(fields=["employee", "status"], name="payroll_kasbon_emp_status")]

    @property
    def final_amount(self):
        """G29-4: what is (or will be) handed over and deducted: the approved amount, else what was asked."""
        return self.approved_amount if self.approved_amount is not None else self.amount

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class ProductionEntry(TenantScopedModel):
    """G26-2 (3 Des 2026): one quantity for one person on one date (a DO ticket or a day's total) for a rate filled
    through Produksi (kubikasi, bongkar semen). Entered by the operator on the phone or by HR. See production.py."""
    class Source(models.TextChoices):
        PHONE = "phone", "HP operator"
        HR    = "hr",    "HR"

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="production_entries")
    code       = models.SlugField(max_length=40, verbose_name="Jenis")            # the rate's code (piece_rates.py)
    date       = models.DateField(verbose_name="Tanggal")
    quantity   = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Jumlah")
    unit       = models.CharField(max_length=15, verbose_name="Satuan")
    ref        = models.CharField(max_length=40, blank=True, default="", verbose_name="No. DO / tiket")
    note       = models.CharField(max_length=200, blank=True, default="", verbose_name="Catatan")
    tool       = models.CharField(max_length=60, blank=True, default="",                    # G43-1a
                                  verbose_name="Alat / kendaraan")
    route      = models.CharField(max_length=40, blank=True, default="",                    # G43-2a: bagi hasil
                                  verbose_name="Rute")
    source     = models.CharField(max_length=10, choices=Source.choices, default=Source.PHONE)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    entered_by_name = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Catatan produksi"
        ordering = ["-date", "-created_at"]
        indexes = [models.Index(fields=["organization", "code", "date"], name="payroll_prod_org_code_date"),
                   models.Index(fields=["organization", "employee", "date"], name="payroll_prod_org_emp_date")]

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class ProductionDayFix(TenantScopedModel):
    """G43-1a (24 Des 2026): HR sets what one date counts for one person in a «Jadi hari» rate (1, ½ or 0) instead of
    the rule, e.g. Basri's first days in July: 1 trip paid as 1 hari. A reason is required and the change is audited.
    Locked with the payroll; removed by itself when the last entry of that date is deleted. See production.py."""
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee    = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="production_day_fixes")
    code        = models.SlugField(max_length=40, verbose_name="Jenis")
    date        = models.DateField(verbose_name="Tanggal")
    value       = models.DecimalField(max_digits=4, decimal_places=2, verbose_name="Dihitung")
    reason      = models.CharField(max_length=200, verbose_name="Alasan")
    set_by      = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    set_by_name = models.CharField(max_length=120, blank=True, default="")
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Hari produksi diubah HR"
        constraints = [models.UniqueConstraint(fields=["organization", "employee", "code", "date"],
                                               name="payroll_prod_dayfix_one")]

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class FuelFill(TenantScopedModel):
    """G43-2a (24 Des 2026): fuel put into a driver's vehicle for a «Bagi hasil kendaraan» rate (`code`): liters x the
    price of that fill is subtracted from his trip fares before his share (piece_rates.py). Entered by HR; locked
    with the payroll; deleting is allowed (a typo) and audited."""
    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee        = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="fuel_fills")
    code            = models.SlugField(max_length=40, verbose_name="Jenis")
    date            = models.DateField(verbose_name="Tanggal isi")
    liters          = models.DecimalField(max_digits=8, decimal_places=2, verbose_name="Liter")
    price           = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Harga per liter")
    tool            = models.CharField(max_length=60, blank=True, default="", verbose_name="Kendaraan")
    note            = models.CharField(max_length=200, blank=True, default="", verbose_name="Catatan")
    entered_by      = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+")
    entered_by_name = models.CharField(max_length=120, blank=True, default="")
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Isi solar"
        ordering = ["date", "created_at"]
        indexes = [models.Index(fields=["organization", "code", "date"], name="payroll_fuel_org_code_date")]

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None

    @property
    def cost(self):
        return self.liters * self.price


class ProductionUpload(TenantScopedModel):
    """G45-2a (28 Des 2026): one «Isi sekaligus» that was saved (the table or an Excel file): what it did, so it can
    be shown and undone. `changes` (production_bulk.py): [{"t": "add" | "change", "m": "entry" | "fuel" | "item", "id",
    "date", "before", "after"}, {"t": "day", "employee", "code", "date", "before", "after"}]."""
    id               = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source           = models.CharField(max_length=10)                       # "table" | "excel"
    file_name        = models.CharField(max_length=200, blank=True, default="")
    period_start     = models.DateField()
    period_end       = models.DateField()
    summary          = models.JSONField(default=dict, blank=True)
    changes          = models.JSONField(default=list, blank=True)
    uploaded_by      = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    uploaded_by_name = models.CharField(max_length=120, blank=True, default="")
    uploaded_at      = models.DateTimeField(auto_now_add=True)
    undone_by        = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    undone_at        = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Isi sekaligus"
        ordering = ["-uploaded_at"]


class FinalPay(TenantScopedModel):
    """G16-4 (23 Nov 2026): a hak akhir statement (final_pay.py). Inputs are kept; `result` is the calculation as
    saved; `run` is the payroll it was put on (Masukkan ke slip)."""
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee    = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="final_pays")
    end_date    = models.DateField(verbose_name="Hari terakhir bekerja")
    reason      = models.CharField(max_length=30, verbose_name="Alasan")
    upah        = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                      verbose_name="Upah (diisi HR; kosong = dari data Karyawan)")
    leave_days  = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True,
                                      verbose_name="Sisa cuti (diisi HR; kosong = dari SeeGaji)")
    travel      = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"), verbose_name="Ongkos pulang")
    other_items = models.JSONField(default=list, blank=True, verbose_name="Hak lain")
    overrides   = models.JSONField(default=dict, blank=True, verbose_name="Angka yang diubah HR")
    deduct_loan = models.BooleanField(default=False, verbose_name="Lunasi pinjaman dari slip terakhir")
    note        = models.CharField(max_length=300, blank=True, default="")
    result      = models.JSONField(default=dict, blank=True)
    run         = models.ForeignKey(PayRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="final_pays")
    attached_at = models.DateTimeField(null=True, blank=True)
    created_by  = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Hak akhir"
        ordering = ["-end_date", "-updated_at"]

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class PhoneSlipOpen(models.Model):
    """G42 (24 Des 2026): a worker opened his slip of this payroll on the phone (first and last time).
    Only for «Baru» on the phone and «Sudah membuka» for HR; nothing else reads it."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run        = models.ForeignKey(PayRun, on_delete=models.CASCADE, related_name="phone_opens")
    employee   = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="phone_slip_opens")
    first_at   = models.DateTimeField(auto_now_add=True)
    last_at    = models.DateTimeField(auto_now=True)
    times      = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = [("run", "employee")]


class SlipExplanation(models.Model):
    """G49a (30 Des 2026): where every amount on one locked slip comes from (dates, times, calculation), made when the
    payroll is locked and removed when it is opened again. Only the worker's own phone reads it. See slip_explain.py."""
    line       = models.OneToOneField(PayRunLine, on_delete=models.CASCADE, related_name="explanation")
    data       = models.JSONField(default=dict)
    made_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Penjelasan slip"
