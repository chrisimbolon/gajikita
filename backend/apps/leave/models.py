# =============================================================================
# === backend/apps/leave/models.py ===
# =============================================================================
"""
One leave request (cuti / sakit / izin), G7, 28 Oct 2026.

Made by the worker on the phone (waits for the site manager = the worker's
"Mandor / atasan", or HR) or recorded by HR from the paper form (approved at
once). Approved leave turns those working days from "Tidak hadir" into the
leave on the attendance pages; payroll reads `paid` later.
"""
import os
import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel

from . import rules


def attachment_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()[:6] or ".jpg"
    return f"leave/{instance.organization_id}/{instance.start_date:%Y/%m}/{uuid.uuid4().hex}{ext}"


class LeaveRequest(TenantScopedModel):
    class Kind(models.TextChoices):
        ANNUAL  = rules.ANNUAL,  rules.KIND_LABELS[rules.ANNUAL]
        SICK    = rules.SICK,    rules.KIND_LABELS[rules.SICK]
        SPECIAL = rules.SPECIAL, rules.KIND_LABELS[rules.SPECIAL]
        UNPAID  = rules.UNPAID,  rules.KIND_LABELS[rules.UNPAID]
        MATERNITY = rules.MATERNITY, rules.KIND_LABELS[rules.MATERNITY]      # G14-2
        MISCARRY  = rules.MISCARRY,  rules.KIND_LABELS[rules.MISCARRY]
        LONG_REST = rules.LONG_REST, rules.KIND_LABELS[rules.LONG_REST]

    class Status(models.TextChoices):
        PENDING   = "pending",   "Menunggu persetujuan"
        APPROVED  = "approved",  "Disetujui"
        REJECTED  = "rejected",  "Ditolak"
        CANCELLED = "cancelled", "Dibatalkan"

    class Source(models.TextChoices):
        PHONE = "phone", "Dari HP karyawan"
        FORM  = "form",  "Formulir kertas (dicatat HR)"

    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee       = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="leave_requests",
                                       verbose_name="Karyawan")
    kind           = models.CharField(max_length=10, choices=Kind.choices, verbose_name="Jenis")
    special_reason = models.CharField(max_length=30, blank=True, default="", verbose_name="Alasan cuti khusus")
    start_date     = models.DateField(verbose_name="Mulai")
    end_date       = models.DateField(verbose_name="Sampai")
    days           = models.PositiveSmallIntegerField(default=0, verbose_name="Hari kerja")
    reason         = models.CharField(max_length=500, blank=True, default="", verbose_name="Keterangan")
    attachment     = models.FileField(upload_to=attachment_path, blank=True, verbose_name="Lampiran (surat dokter)")
    status         = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, verbose_name="Status")
    source         = models.CharField(max_length=10, choices=Source.choices, default=Source.PHONE, verbose_name="Sumber")
    requested_by   = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")
    decided_by     = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")
    decided_at     = models.DateTimeField(null=True, blank=True)
    decision_note  = models.CharField(max_length=255, blank=True, default="")
    # G25-5b-1: with "Sakit dari HP: HR memeriksa surat dokter" on, the atasan's yes on a sick request is kept here
    # and the request stays "pending" until HR decides; HR records whether the doctor's letter is there (mc).
    supervisor_ok_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+", verbose_name="Disetujui atasan oleh")
    supervisor_ok_at = models.DateTimeField(null=True, blank=True, verbose_name="Disetujui atasan pada")
    mc             = models.CharField(max_length=4, blank=True, default="", choices=list(rules.MC_LABELS.items()),
                                      verbose_name="Surat dokter")
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Cuti / izin"
        verbose_name_plural = "Cuti / izin"
        ordering            = ["-start_date", "-created_at"]
        indexes             = [models.Index(fields=["organization", "status"]),
                               models.Index(fields=["employee", "start_date"])]

    def __str__(self):
        return f"{self.employee} {self.label} {self.start_date}–{self.end_date}"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None

    @property
    def label(self):
        return rules.label_of(self.kind, self.special_reason, self.mc)                      # G25-5b-1: mc

    @property
    def pay_kind(self):
        """G25-5b-1: what payroll pays the days as (sick without a doctor's letter = unpaid)."""
        return rules.pay_kind(self.kind, self.mc)

    @property
    def paid(self):
        return rules.PAID.get(self.pay_kind, True)

    @property
    def waiting_hr(self):
        """G25-5b-1: the atasan said yes; HR still checks the doctor's letter."""
        return self.status == self.Status.PENDING and self.supervisor_ok_at is not None


class HalfDayRequest(TenantScopedModel):
    """G33-3 (16 Des 2026): a ½ hari cuti / izin asked on the phone. The rules and why it is not a LeaveRequest:
    half_request.py. Only AttendanceDay.half_day_leave counts for pay and balance; approving writes it there."""
    class Kind(models.TextChoices):                       # the values of AttendanceDay.half_day_leave
        PAID   = "paid",   "½ hari cuti tahunan"
        UNPAID = "unpaid", "½ hari izin tanpa upah"

    class Part(models.TextChoices):
        MORNING   = "am", "Pagi"
        AFTERNOON = "pm", "Siang"

    class Status(models.TextChoices):
        PENDING   = "pending",   "Menunggu persetujuan"
        APPROVED  = "approved",  "Disetujui"
        REJECTED  = "rejected",  "Ditolak"
        CANCELLED = "cancelled", "Dibatalkan"

    id            = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee      = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="half_day_requests")
    kind          = models.CharField(max_length=10, choices=Kind.choices, verbose_name="Jenis")
    part          = models.CharField(max_length=2, choices=Part.choices, verbose_name="Pagi / siang")
    date          = models.DateField(verbose_name="Tanggal")
    reason        = models.CharField(max_length=500, verbose_name="Keterangan")
    status        = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_by  = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    decided_by    = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    decided_at    = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True, default="")
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Pengajuan ½ hari"
        verbose_name_plural = "Pengajuan ½ hari"
        ordering            = ["-date", "-created_at"]
        indexes             = [models.Index(fields=["organization", "status"], name="leave_half_org_status"),
                               models.Index(fields=["employee", "date"], name="leave_half_emp_date")]
        constraints         = [models.UniqueConstraint(fields=["employee", "date"], condition=models.Q(status="pending"),
                                                       name="leave_half_one_waiting")]


class LeaveSettings(TenantScopedModel):
    """
    G14-1 (20 Nov 2026): a company's leave rules, one row per company (made on first use). The defaults are
    UU No. 27 Tahun 2026; a company may choose otherwise and "Aturan perusahaan vs UU" shows the difference.
    """
    organization = models.OneToOneField("organizations.Organization", on_delete=models.CASCADE,
                                        related_name="leave_settings")
    collective_leave_reduces_annual = models.BooleanField(default=False,
                                                          verbose_name="Cuti bersama mengurangi cuti tahunan")
    paternity_extra_days = models.PositiveSmallIntegerField(default=rules.PATERNITY_EXTRA_MAX,
                                                            verbose_name="Tambahan cuti istri melahirkan (hari)")
    menstrual_leave = models.BooleanField(default=True, verbose_name="Cuti haid")
    # G14-2: UU 27/2026 Pasal 123 ayat 3 and 118 ayat 2 c
    maternity_extension_pay = models.PositiveSmallIntegerField(
        default=rules.MATERNITY_LAW_PAY, verbose_name="Upah perpanjangan cuti melahirkan bulan ke-5 dan ke-6 (%)")
    long_rest = models.BooleanField(default=True, verbose_name="Istirahat panjang")
    long_leave_keeps_attendance_bonus = models.BooleanField(
        default=False, verbose_name="Tunjangan kehadiran tetap dibayar saat cuti melahirkan / istirahat")
    # G25-4: cuti tahunan / izin tanpa upah from the phone: 3/2/1 = H-3/H-2/H-1, 0 = Hari H, -30 = also afterwards
    notice_days = models.SmallIntegerField(default=rules.NOTICE_ANY, choices=list(rules.NOTICE_CHOICES.items()),
                                           verbose_name="Batas pengajuan cuti dari HP")
    # G25-5b-1 (Anthony, 3 Des 2026): sick leave from the phone goes atasan -> HR, who checks the doctor's letter
    sick_needs_hr = models.BooleanField(default=False,
                                        verbose_name="Sakit dari HP: setelah atasan, HR memeriksa surat dokter")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Pengaturan cuti"

    @classmethod
    def for_org(cls, organization):
        obj, _ = cls.objects.get_or_create(organization=organization)
        return obj


class AnnualLeaveRule(TenantScopedModel):
    """
    G36-1 (19 Des 2026): how a company gives cuti tahunan, from a date on (annual.py). No row = as before: 12 days on
    1 January, gone on 31 December. A new rule gets its own row and start, so earlier years keep the rule they had.
    """
    class Credit(models.TextChoices):
        END    = "end",    "Akhir bulan"
        START  = "start",  "Awal bulan"
        PERIOD = "period", "Awal periode gaji"                  # G41: the payroll period's first day (DKCB: the 26th)

    class Opening(models.TextChoices):                          # G41: what happens to the days from before the rule
        CARRY = "carry", "Dibawa (saldo awal diisi HR)"
        ZERO  = "zero",  "Mulai dari 0 untuk semua"

    class Newcomer(models.TextChoices):                         # G41: a worker who reaches 12 months under the rule
        LUMP    = "lump",    "12 hari sekaligus setelah 12 bulan"
        MONTHLY = "monthly", "Setelah 12 bulan: 1 hari setiap bulan"

    start        = models.DateField(verbose_name="Mulai berlaku")
    monthly      = models.BooleanField(default=False, verbose_name="1 hari setiap bulan")
    credit       = models.CharField(max_length=10, choices=Credit.choices, default=Credit.END, verbose_name="Hari cuti masuk")
    carry_months = models.PositiveSmallIntegerField(default=0, verbose_name="Sisa berlaku sampai (bulan setelah 31 Desember)")
    # G41 (23 Des 2026): the payroll period's first day, kept with the rule when it is saved (credit "period"), so a later
    # change of the payroll period never moves days that were already given
    period_day   = models.PositiveSmallIntegerField(default=0, verbose_name="Tanggal awal periode gaji")
    opening      = models.CharField(max_length=10, choices=Opening.choices, default=Opening.CARRY,
                                    verbose_name="Sisa cuti sebelum aturan ini")
    newcomer     = models.CharField(max_length=10, choices=Newcomer.choices, default=Newcomer.LUMP,
                                    verbose_name="Karyawan baru")
    # G41c (23 Des 2026): «Mulai dari 0» counts from the day HR saved it: from then until the rule's first day the
    # old count has nothing left either (DKCB: the 2026 cuti was already settled on paper)
    zero_from    = models.DateField(null=True, blank=True, verbose_name="Sisa lama 0 sejak")
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Aturan cuti tahunan"
        verbose_name_plural = "Aturan cuti tahunan"
        ordering            = ["start"]
        constraints         = [models.UniqueConstraint(fields=["organization", "start"], name="leave_rule_once")]


class AnnualLeaveOpening(TenantScopedModel):
    """G36-1: saldo awal: the days a worker still had when the company's first rule started, per year they belong to."""
    employee   = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="annual_openings")
    starts_on  = models.DateField(verbose_name="Dihitung untuk aturan mulai")      # another start = fill in again
    jar_year   = models.PositiveSmallIntegerField(verbose_name="Cuti tahun")
    days       = models.DecimalField(max_digits=4, decimal_places=1, default=0, verbose_name="Sisa (hari)")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Saldo awal cuti"
        verbose_name_plural = "Saldo awal cuti"
        constraints         = [models.UniqueConstraint(fields=["employee", "starts_on", "jar_year"],
                                                       name="leave_opening_once")]
