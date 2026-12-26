# =============================================================================
# === backend/apps/employees/models.py ===
# =============================================================================
"""
One Employee = one worker of a client company. GajiKita Design v0.1,
"Core concepts and data model".

Employment type (the contract) and pay type (how pay is calculated) are
separate on purpose: a PKWT contract worker can be paid daily.

NIK, NPWP and bank account numbers are plain text for now (test data only).
They get encrypted at rest before any real company's data goes in.
"""
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel
from apps.sites.models import Site


class Employee(TenantScopedModel):
    class EmploymentType(models.TextChoices):
        PKWTT        = "pkwtt",        "PKWTT (tetap)"
        PKWT         = "pkwt",         "PKWT (kontrak)"
        HARIAN_LEPAS = "harian_lepas", "Harian lepas"
        BORONGAN     = "borongan",     "Borongan"

    class PayType(models.TextChoices):
        MONTHLY = "monthly", "Bulanan"
        DAILY   = "daily",   "Harian"
        PIECE   = "piece",   "Per pekerjaan"

    class PTKP(models.TextChoices):
        TK0 = "TK/0", "TK/0"
        TK1 = "TK/1", "TK/1"
        TK2 = "TK/2", "TK/2"
        TK3 = "TK/3", "TK/3"
        K0  = "K/0",  "K/0"
        K1  = "K/1",  "K/1"
        K2  = "K/2",  "K/2"
        K3  = "K/3",  "K/3"

    class Status(models.TextChoices):
        ACTIVE   = "active",   "Aktif"
        RESIGNED = "resigned", "Keluar"

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee_no     = models.CharField(max_length=30, verbose_name="No. Karyawan")
    full_name       = models.CharField(max_length=200, verbose_name="Nama Lengkap")
    position        = models.CharField(max_length=100, blank=True, default="", verbose_name="Jabatan")  # G8b part 2
    nik             = models.CharField(max_length=16, blank=True, default="", verbose_name="NIK (KTP)")
    npwp            = models.CharField(max_length=20, blank=True, default="", verbose_name="NPWP")
    ptkp_status     = models.CharField(max_length=4, choices=PTKP.choices, default=PTKP.TK0, verbose_name="Status PTKP")
    # G14-1: for cuti haid (and later cuti melahirkan, PTKP of married women); empty = not filled in yet
    gender          = models.CharField(max_length=1, blank=True, default="", verbose_name="Jenis Kelamin",
                                       choices=[("", "Belum diisi"), ("L", "Laki-laki"), ("P", "Perempuan")])
    # G16-2: HR has checked the PTKP status (as of 1 January); stops the "TK/0 bawaan?" reminder
    ptkp_checked    = models.BooleanField(default=False, verbose_name="Status PTKP sudah dicek")
    join_date       = models.DateField(verbose_name="Tanggal Masuk")
    end_date        = models.DateField(null=True, blank=True, verbose_name="Tanggal Keluar")
    employment_type = models.CharField(max_length=20, choices=EmploymentType.choices, default=EmploymentType.PKWTT,
                                       verbose_name="Jenis Hubungan Kerja")
    pay_type        = models.CharField(max_length=20, choices=PayType.choices, default=PayType.MONTHLY,
                                       verbose_name="Jenis Upah")
    base_rate       = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"),
                                          verbose_name="Tarif Dasar",
                                          help_text="Bulanan: gaji pokok sebulan. Harian: upah per hari.")
    # G4a: overtime under PP 35/2021 uses gaji pokok + tunjangan tetap; managers are often not paid overtime.
    fixed_allowance   = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"),
                                            verbose_name="Tunjangan Tetap (sebulan)")
    overtime_eligible = models.BooleanField(default=True, verbose_name="Berhak Upah Lembur")
    # G25-1 (30 Nov 2026): his lembur can be paid as an incentive instead of hours, per order (e.g. the pump operator)
    overtime_or_incentive = models.BooleanField(default=False, verbose_name="Lembur bisa diganti insentif")
    bpjs_tk_enrolled  = models.BooleanField(default=True, verbose_name="Terdaftar BPJS Ketenagakerjaan")  # G8b
    # G13-3: what the company pays for this person instead of taking it from the pay (DKCB: Anthony)
    jht_by_company    = models.BooleanField(default=False, verbose_name="JHT 2% ditanggung perusahaan")
    pph21_by_company  = models.BooleanField(default=False, verbose_name="PPh 21 ditanggung perusahaan")
    # G23-2 (Anthony, 27 Nov 2026, A6): how the company pays it. True = tunjangan PPh 21 (gross-up, as before);
    # False = the company pays the TER tax and nothing is added to bruto (DKCB's book: 1,5% x (gaji + JKK + JKM)).
    pph21_gross_up    = models.BooleanField(default=True, verbose_name="PPh 21 ditanggung perusahaan: gross-up",
                                            help_text="Ya = tunjangan PPh 21 (gross-up). Tidak = dibayar perusahaan "
                                                      "tanpa ditambahkan ke bruto.")
    # G16-1: the wage reported to BPJS Ketenagakerjaan (empty = gaji pokok + tunjangan tetap) and Jaminan Pensiun
    bpjs_wage         = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                            verbose_name="Upah dilaporkan ke BPJS",
                                            help_text="Kosong = gaji pokok + tunjangan tetap")
    jp_enrolled       = models.BooleanField(default=False, verbose_name="Ikut Jaminan Pensiun (JP)")
    # G13-3: tunjangan kehadiran, paid only for a perfect period (no late / early leave, no sick leave, no unpaid
    # day); 0 = none. Not a tunjangan tetap: it does not count for BPJS, THR or overtime.
    attendance_bonus  = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"),
                                            verbose_name="Tunjangan Kehadiran (sebulan)")
    # G12d: uang makan rule for this person; empty = the company's rule (Payroll → Pengaturan)
    meal_rule         = models.CharField(max_length=15, blank=True, default="", verbose_name="Uang Makan",
                                         choices=[("", "Ikut pengaturan perusahaan"), ("none", "Tidak ada"),
                                                  ("present_day", "Per hari hadir"),
                                                  ("overtime_day", "Per hari lembur"),
                                                  ("late_out", "Per hari pulang malam")])
    bank_name         = models.CharField(max_length=50, blank=True, default="", verbose_name="Bank")
    bank_account_no   = models.CharField(max_length=30, blank=True, default="", verbose_name="No. Rekening")
    bank_account_name = models.CharField(max_length=200, blank=True, default="", verbose_name="Nama Pemilik Rekening")
    bpjs_kesehatan_no = models.CharField(max_length=20, blank=True, default="", verbose_name="No. BPJS Kesehatan")
    bpjs_tk_no        = models.CharField(max_length=20, blank=True, default="", verbose_name="No. BPJS Ketenagakerjaan")
    phone             = models.CharField(max_length=20, blank=True, default="", verbose_name="No. HP")
    # G9: the employee's ID on the fingerprint machine (links imported taps), and the end of probation
    fingerprint_id     = models.CharField(max_length=30, blank=True, default="", db_index=True,
                                          verbose_name="ID Mesin Fingerprint")
    probation_end_date = models.DateField(null=True, blank=True, verbose_name="Tanggal Lolos Magang / Probation")
    # G43-3a (26 Des 2026): the end of the current PKWT, and HR's decision about the masa percobaan (contract_rules.py).
    # Both empty for everyone before; changed by HR on Karyawan or through «perlu diputuskan» (contracts.py).
    contract_end_date  = models.DateField(null=True, blank=True, verbose_name="Kontrak sampai")
    probation_result   = models.CharField(max_length=10, blank=True, default="", verbose_name="Hasil masa percobaan",
                                          choices=[("", "Belum diputuskan"), ("passed", "Lolos"),
                                                   ("failed", "Tidak lolos")])

    sites         = models.ManyToManyField(Site, blank=True, related_name="employees", verbose_name="Lokasi Kerja")
    default_site  = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+", verbose_name="Lokasi Utama")
    default_shift = models.ForeignKey("sites.Shift", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+", verbose_name="Shift Utama")
    mandor        = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="crew", verbose_name="Atasan (SPV)")      # G25-0: the SPV (was "Mandor")
    # The login this worker uses to clock in (phone + PIN login comes in G2).
    user          = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True,
                                         on_delete=models.SET_NULL, related_name="employee")
    # Phone + PIN login (G2a). One phone number logs in one worker.
    login_phone         = models.CharField(max_length=20, null=True, blank=True, unique=True,
                                           verbose_name="No. HP Login")
    must_change_pin     = models.BooleanField(default=False, verbose_name="Wajib Ganti PIN")
    pin_failed_attempts = models.PositiveSmallIntegerField(default=0)
    pin_locked_until    = models.DateTimeField(null=True, blank=True)
    # G31-1: "Kirim PIN ke email". The address is typed by HR (optional, never on reports); an e-mailed PIN is
    # temporary: it stops working at pin_expires_at unless the worker has set his own PIN by then. Empty = no expiry
    # (a PIN handed over in person).
    email               = models.EmailField(blank=True, default="", verbose_name="Email")
    pin_expires_at      = models.DateTimeField(null=True, blank=True, verbose_name="PIN sementara berlaku sampai")
    status        = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, verbose_name="Status")
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Karyawan"
        verbose_name_plural = "Karyawan"
        ordering            = ["full_name"]
        unique_together     = [("organization", "employee_no")]

    def __str__(self):
        return f"{self.employee_no} — {self.full_name}"

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    def candidate_sites(self):
        """
        The sites this worker may clock in at: the assigned sites plus the
        default site. A worker with none assigned may use any active site of
        their own company (small companies often don't bother assigning).
        """
        active = Site.objects.filter(organization_id=self.organization_id, is_active=True)
        ids = set(self.sites.values_list("id", flat=True))
        if self.default_site_id:
            ids.add(self.default_site_id)
        return list(active.filter(id__in=ids) if ids else active)


class EmployeeImportProfile(TenantScopedModel):
    """
    What a company chose in the employee import preview (G9d), so its own file imports in one
    click next time. column_map: {column title key: field or "-"}; value_map: {field: {their
    word key: our word or ""}}. Keys are titles / words with spaces and punctuation removed.
    """
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    column_map = models.JSONField(default=dict, blank=True, verbose_name="Pilihan kolom")
    value_map  = models.JSONField(default=dict, blank=True, verbose_name="Pilihan isi")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        verbose_name = verbose_name_plural = "Pilihan import karyawan"
        constraints = [models.UniqueConstraint(fields=["organization"], name="one_employee_import_profile_per_org")]

    def __str__(self):
        return f"Pilihan import {self.organization}"


class ContractStep(TenantScopedModel):
    """G43-3a (26 Des 2026): one decision HR made about a contract or a masa percobaan (contracts.py): extended,
    made permanent, not extended, passed, not passed. `before` / `after` hold the employee fields the step changed, so
    the latest step can be undone exactly. «Riwayat kontrak» is built from these (contract_rules.terms)."""
    class Kind(models.TextChoices):
        EXTEND           = "extend",           "Kontrak diperpanjang"
        PERMANENT        = "permanent",        "Dijadikan karyawan tetap"
        ENDED            = "ended",            "Kontrak tidak diperpanjang"
        PROBATION_PASSED = "probation_passed", "Lolos masa percobaan"
        PROBATION_FAILED = "probation_failed", "Tidak lolos masa percobaan"

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="contract_steps")
    kind       = models.CharField(max_length=20, choices=Kind.choices, verbose_name="Langkah")
    start      = models.DateField(null=True, blank=True, verbose_name="Mulai")
    end        = models.DateField(null=True, blank=True, verbose_name="Sampai")
    note       = models.CharField(max_length=200, blank=True, default="", verbose_name="Catatan")
    before     = models.JSONField(default=dict, blank=True)
    after      = models.JSONField(default=dict, blank=True)
    by         = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    by_name    = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Langkah kontrak"
        ordering = ["created_at"]

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None

    def __str__(self):
        return f"{self.employee} — {self.get_kind_display()}"


class ContractReminderSettings(TenantScopedModel):
    """G43-3a: the company's «Pengingat kontrak» (contract_rules.Rules as JSON: a new option needs no migration).
    No row = off."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rules      = models.JSONField(default=dict, blank=True, verbose_name="Pengingat kontrak")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        verbose_name = verbose_name_plural = "Pengingat kontrak"
        constraints = [models.UniqueConstraint(fields=["organization"], name="one_contract_reminder_settings_per_org")]

    def __str__(self):
        return f"Pengingat kontrak {self.organization}"


class ReminderEmail(TenantScopedModel):
    """G43-3a: an e-mail «Pengingat kontrak» that went out, by key (contract_rules.weekly_key / urgent_key), so the
    scheduled run (manage.py send_reminders, every 15 minutes) never sends the same reminder twice."""
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key        = models.CharField(max_length=120, verbose_name="Kunci")
    recipients = models.PositiveSmallIntegerField(default=0, verbose_name="Penerima")
    sent_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "Email pengingat"
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="one_reminder_email_per_key")]

    def __str__(self):
        return self.key
