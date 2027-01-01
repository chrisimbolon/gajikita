# =============================================================================
# === backend/apps/attendance/models.py ===
# =============================================================================
"""
AttendanceDay = one employee, one working day.
ClockEvent    = one tap (or kiosk scan, or fingerprint punch) on that day.

G1 records the taps and their flags. The day's status (on time, late,
no clock-out...) and HR's decisions are added in G3.
"""
import os
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TenantScopedModel

from .geofence import FLAG_LABELS


class AttendanceDay(TenantScopedModel):
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="attendance_days")
    date       = models.DateField(verbose_name="Tanggal")
    shift      = models.ForeignKey("sites.Shift", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_locked  = models.BooleanField(default=False, verbose_name="Terkunci",
                                     help_text="Dikunci setelah pay run disetujui.")
    # HR's review (G3). hr_in / hr_out replace the taps when HR fixes the times.
    hr_in         = models.DateTimeField(null=True, blank=True, verbose_name="Jam Masuk (koreksi HR)")
    hr_out        = models.DateTimeField(null=True, blank=True, verbose_name="Jam Pulang (koreksi HR)")
    decision      = models.CharField(max_length=10, blank=True, default="", verbose_name="Keputusan HR",
                                     choices=[("approved", "Disetujui"), ("rejected", "Ditolak")])
    decision_note = models.TextField(blank=True, default="", verbose_name="Catatan HR")
    waive_late    = models.BooleanField(default=False, verbose_name="Terlambat dimaafkan")
    # G28-3: HR checked the day's late / early / one-tap fines and they stand ("Potong sesuai aturan"). The money never
    # depends on it (the rule fines the day either way); it only closes the Siap gajian? row. Forgiven wins over it.
    late_confirmed = models.BooleanField(default=False, verbose_name="Potongan dicek HR")
    # G17-4: a ½ day permit / leave HR decided ("Izin pulang cepat", "Cuti 1/2 hari"): no late or early minutes;
    # "unpaid" cuts ½ day of pay, "paid" cuts nothing
    half_day_leave = models.CharField(max_length=10, blank=True, default="", verbose_name="½ hari izin / cuti",
                                      choices=[("unpaid", "½ hari tanpa upah"), ("paid", "½ hari cuti dibayar")])
    overtime_approved_minutes = models.PositiveIntegerField(null=True, blank=True, verbose_name="Lembur Disetujui (menit)")
    decided_by    = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    decided_at    = models.DateTimeField(null=True, blank=True)
    decided_role  = models.CharField(max_length=10, blank=True, default="", verbose_name="Peran yang memutuskan")   # G45-3a
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Hari Absensi"
        verbose_name_plural = "Hari Absensi"
        ordering            = ["-date"]
        unique_together     = [("employee", "date")]

    def __str__(self):
        return f"{self.employee} — {self.date}"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None

    # G45-3a: decided_role goes with decided_by / decided_at, whoever sets them. A day saved for another reason keeps
    # the role of the moment it was decided.
    @classmethod
    def from_db(cls, db, field_names, values):
        day = super().from_db(db, field_names, values)
        day._decided = (day.__dict__.get("decided_by_id"), day.__dict__.get("decided_at"))
        return day

    def save(self, *args, **kwargs):
        only = kwargs.get("update_fields")
        if only is None or "decided_by" in only:
            now = (self.decided_by_id, self.decided_at)
            if now != getattr(self, "_decided", (None, None)):
                from apps.core.acting import acting_role
                org = self.organization_id or self.employee.organization_id
                self.decided_role = acting_role(self.decided_by, org)[0] if self.decided_by_id else ""
                self._decided = now
            if only is not None:
                kwargs["update_fields"] = {*only, "decided_role"}
        super().save(*args, **kwargs)


def selfie_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower() or ".jpg"
    return f"selfies/{instance.organization_id}/{instance.occurred_at:%Y/%m}/{uuid.uuid4().hex}{ext}"


class ClockEvent(TenantScopedModel):
    class Kind(models.TextChoices):
        IN     = "in",     "Masuk"
        SWITCH = "switch", "Pindah lokasi"
        OUT    = "out",    "Pulang"

    class Source(models.TextChoices):
        APP         = "app",         "Aplikasi HP"
        KIOSK       = "kiosk",       "Kiosk gerbang"
        FINGERPRINT = "fingerprint", "Mesin sidik jari"
        HR_EDIT     = "hr_edit",     "Koreksi HR"
        FORGOT      = "forgot",      "Lupa finger (disetujui atasan)"                  # G25-5b-2

    id            = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    day           = models.ForeignKey(AttendanceDay, on_delete=models.CASCADE, related_name="events")
    employee      = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="clock_events")
    kind          = models.CharField(max_length=10, choices=Kind.choices, verbose_name="Jenis")
    source        = models.CharField(max_length=20, choices=Source.choices, default=Source.APP, verbose_name="Sumber")
    site          = models.ForeignKey("sites.Site", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # The exact pin the tap was measured against, so moving a site's pin later never rewrites history.
    site_location = models.ForeignKey("sites.SiteLocation", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    occurred_at   = models.DateTimeField(db_index=True, verbose_name="Waktu Absen")
    received_at   = models.DateTimeField(verbose_name="Diterima Server")
    phone_time    = models.DateTimeField(null=True, blank=True, verbose_name="Waktu di HP")
    latitude      = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude     = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    accuracy_m    = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True, verbose_name="Akurasi (m)")
    distance_m    = models.PositiveIntegerField(null=True, blank=True, verbose_name="Jarak ke Lokasi (m)")
    selfie        = models.ImageField(upload_to=selfie_path, blank=True, verbose_name="Selfie")
    flags         = models.JSONField(default=list, blank=True, verbose_name="Tanda")
    # Sent by the phone with every tap; a retry after a dropped signal sends
    # the same id again and gets the first event back instead of a duplicate.
    client_id     = models.UUIDField(null=True, blank=True, editable=False)
    # G12f.1a: the machine a fingerprint tap came from; empty = the main machine (and every non-machine tap)
    machine       = models.ForeignKey("FingerprintMachine", null=True, blank=True, on_delete=models.PROTECT,
                                      related_name="+", verbose_name="Mesin fingerprint")
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = "Catatan Absen"
        verbose_name_plural = "Catatan Absen"
        ordering            = ["occurred_at"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "client_id"], condition=Q(client_id__isnull=False),
                                    name="uniq_clock_event_client_id"),
        ]

    def __str__(self):
        return f"{self.employee} {self.get_kind_display()} {self.occurred_at:%Y-%m-%d %H:%M}"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None

    @property
    def flag_labels(self):
        return [FLAG_LABELS.get(f, f) for f in self.flags]


class FingerprintMachine(TenantScopedModel):
    """
    A fingerprint machine besides the main one (G12f.1a). The main machine has no row: its IDs are
    Employee.fingerprint_id, so a company with one machine never needs this table.

    dept_labels lists the "Dept.:" values that belong to this machine in a combined report (DKCB's
    office machine: "Staf, Manager"). An import "Otomatis menurut Dept." sends each block there.
    A machine that has IDs or taps is never deleted, only turned off (is_active=False).
    """
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name        = models.CharField(max_length=80, verbose_name="Nama mesin")
    site        = models.ForeignKey("sites.Site", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                    verbose_name="Lokasi")
    dept_labels = models.CharField(max_length=200, blank=True, default="", verbose_name="Dept. di file",
                                   help_text="Isi kolom Dept. di laporan mesin, pisahkan dengan koma. Mis. Staf, Manager")
    is_active   = models.BooleanField(default=True, verbose_name="Aktif")
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Mesin Fingerprint"
        verbose_name_plural = "Mesin Fingerprint"
        ordering            = ["name"]
        unique_together     = [("organization", "name")]

    def __str__(self):
        return self.name


class AttendanceSettings(TenantScopedModel):
    """
    G17-12 (19 Nov 2026): a company's attendance settings, one row per company (made on first use).
    main_machine_site: where the main fingerprint machine stands (it has no FingerprintMachine row); new taps
    from it get this location.
    """
    organization      = models.OneToOneField("organizations.Organization", on_delete=models.CASCADE,
                                             related_name="attendance_settings")
    main_machine_site = models.ForeignKey("sites.Site", null=True, blank=True, on_delete=models.SET_NULL,
                                          related_name="+", verbose_name="Lokasi mesin utama")
    # G25-0 (29 Nov 2026): workers tap Masuk / Pulang on the phone (GPS + selfie). Off = the company clocks on the
    # fingerprint machine only: the phone app has no Masuk / Pulang (cuti, izin and G25 lembur stay) and
    # POST /api/attendance/clock/ is refused. Default on = what every company had before.
    phone_clock       = models.BooleanField(default=True, verbose_name="Absen lewat HP")

    # G53 (1 Jan 2027): machine files, people WITHOUT a shift: an evening tap followed by a tap from 05:00 the next
    # morning. "join" = one working day (night work; what SeeGaji always did, so the default for every company),
    # "split" = two days that each miss a tap (day work). People with a shift are paired around their shift.
    class Overnight(models.TextChoices):
        JOIN = "join", "Gabungkan jadi satu hari kerja"
        SPLIT = "split", "Pisahkan jadi dua hari"

    no_shift_overnight = models.CharField(max_length=10, choices=Overnight.choices, default=Overnight.JOIN,
                                          verbose_name="Tap malam lalu pagi (tanpa shift)")

    class Meta:
        verbose_name = verbose_name_plural = "Pengaturan absensi"

    @classmethod
    def for_org(cls, organization):
        obj, _ = cls.objects.get_or_create(organization=organization)
        return obj


class EmployeeMachineId(TenantScopedModel):
    """An employee's ID on a FingerprintMachine (G12f.1a). Unique per machine; one per employee per machine."""
    id             = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee       = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="machine_ids")
    machine        = models.ForeignKey(FingerprintMachine, on_delete=models.PROTECT, related_name="employee_ids")
    fingerprint_id = models.CharField(max_length=30, verbose_name="ID di mesin")
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = "ID Mesin Karyawan"
        verbose_name_plural = "ID Mesin Karyawan"
        ordering            = ["machine__name"]
        unique_together     = [("machine", "fingerprint_id"), ("employee", "machine")]

    def __str__(self):
        return f"{self.employee} — {self.machine} {self.fingerprint_id}"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class DayNote(TenantScopedModel):
    """
    HR's reason for one employee's day, written outside SeeGaji (G12f.3, 10 Nov 2026): the Note column of
    DKCB's "ESR Edit" recap with its colour code ("Mati lampu", blue = Lain). Shown beside the day in the
    day panel, the rekap and Perlu Tinjau. It never changes status, lateness, overtime or pay.

    One per employee, date and source; importing the recap again updates it, never duplicates it.
    There is no AttendanceDay link on purpose: a note can stand on a day with no taps (UL, Libur).
    """
    class Source(models.TextChoices):
        IMPORT = "import", "Import file rekap"

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee    = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="day_notes")
    date        = models.DateField()
    code        = models.CharField(max_length=20, blank=True, default="", verbose_name="Kode",
                                   help_text="Label warna dari legenda file, mis. UL, CT, Lain")
    color       = models.CharField(max_length=6, blank=True, default="", verbose_name="Warna",
                                   help_text="Warna sel di file, RRGGBB")
    text        = models.TextField(blank=True, default="", verbose_name="Catatan")
    source      = models.CharField(max_length=20, choices=Source.choices, default=Source.IMPORT)
    source_file = models.CharField(max_length=255, blank=True, default="")
    created_by  = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Catatan HR per hari"
        verbose_name_plural = "Catatan HR per hari"
        ordering            = ["date"]
        unique_together     = [("employee", "date", "source")]
        indexes             = [models.Index(fields=["organization", "date"], name="attendance_daynote_org_date")]

    def __str__(self):
        return f"{self.employee} {self.date}: {self.code or '-'} {self.text[:40]}"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class AttendanceExemption(TenantScopedModel):
    """
    "Tidak wajib absen" (G12i, 11 Nov 2026): from `start` to `end` (null = until further notice) this employee is
    paid for every scheduled working day without tapping: works off-site with no machine (DKCB: Marganda,
    "Kerja di Lobam") or in a role that doesn't tap (Kamarol, sales). Shown as DL; leave still counts; no late
    fines, automatic overtime or meals. A dated period, never a flag, so ending it never rewrites a paid month.
    """
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="attendance_exemptions")
    start      = models.DateField(verbose_name="Mulai")
    end        = models.DateField(null=True, blank=True, verbose_name="Sampai", help_text="Kosong = sampai diubah")
    reason     = models.CharField(max_length=200, verbose_name="Alasan", help_text="mis. Kerja di Lobam")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Tidak wajib absen"
        verbose_name_plural = "Tidak wajib absen"
        ordering            = ["employee", "start"]
        indexes             = [models.Index(fields=["organization", "start"], name="attendance_exempt_org_start")]

    def __str__(self):
        return f"{self.employee}: {self.start} - {self.end or '...'} ({self.reason})"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class CompanyEvent(TenantScopedModel):
    """
    "Kejadian" (G17-2, 14 Nov 2026): a power cut or a holiday, entered ONCE for a date range and a group.
    gangguan = attendance disrupted (DKCB 12-14 Okt "Mati lampu"): working days count as worked, nothing is cut.
    libur    = holiday: working days become days off; working that day is paid the rest-day rate.
    Who: everyone, or the chosen locations (the employee's main location) and/or people.
    Rules in company_events.py; days of a locked payroll can't be touched (event_views.py).
    """
    class Kind(models.TextChoices):
        DISRUPTION = "gangguan", "Gangguan absen"
        HOLIDAY    = "libur",    "Libur"

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    start      = models.DateField(verbose_name="Mulai")
    end        = models.DateField(verbose_name="Sampai")
    kind       = models.CharField(max_length=10, choices=Kind.choices, verbose_name="Jenis")
    reason     = models.CharField(max_length=200, verbose_name="Alasan", help_text="mis. Mati lampu")
    everyone   = models.BooleanField(default=True, verbose_name="Semua karyawan")
    # G14-1: a Libur that is the government's cuti bersama (UU 27/2026 Pasal 118 ayat 6; Pengaturan cuti decides
    # whether it takes annual leave)
    collective_leave = models.BooleanField(default=False, verbose_name="Cuti bersama")
    sites      = models.ManyToManyField("sites.Site", blank=True, related_name="+", verbose_name="Lokasi")
    employees  = models.ManyToManyField("employees.Employee", blank=True, related_name="+", verbose_name="Karyawan")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Kejadian"
        verbose_name_plural = "Kejadian"
        ordering            = ["-start"]
        indexes             = [models.Index(fields=["organization", "start"], name="attendance_event_org_start")]

    def __str__(self):
        return f"{self.get_kind_display()} {self.start} - {self.end} ({self.reason})"

    def as_rule(self):
        """The pure company_events.Event (uses prefetched sites / employees when present)."""
        from .company_events import Event
        return Event(self.start, self.end, self.kind, self.reason, self.everyone,
                     frozenset(s.pk for s in self.sites.all()), frozenset(e.pk for e in self.employees.all()))


class HolidayDecision(TenantScopedModel):
    """
    G45-5a (29 Des 2026): what the company chose for one official holiday (public_holidays.py): Libur = its Kejadian,
    Masuk = works. Deleting the Kejadian deletes the answer, so SeeGaji asks again. Rules in holidays.py.
    """
    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key        = models.CharField(max_length=10, verbose_name="Tanggal resmi")                     # "2026-12-25"
    works      = models.BooleanField(default=False, verbose_name="Masuk kerja")
    event      = models.ForeignKey(CompanyEvent, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Pilihan hari libur"
        constraints  = [models.UniqueConstraint(fields=["organization", "key"], name="attendance_holiday_one_answer")]


class MealDecision(TenantScopedModel):
    """
    G46a (29 Des 2026, Anthony): HR's own answer for one person's uang makan on one day. No row = the company rule
    (payroll/meals.py), as always. count 0 = tidak ada uang makan (somebody else paid: paid_by); 1..MAX = so many times
    the company's uang makan. It wins over the rule, whatever happens to the taps or the lembur later. Rules and saving:
    meal_choice.py; it reaches the payroll and every screen through review.night_context().
    """
    class PaidBy(models.TextChoices):
        SUPERVISOR = "supervisor", "Supervisor / manager (kas kecil)"
        CUSTOMER   = "customer", "Customer"
        OTHER      = "other", "Lainnya"
    MAX = 5

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee   = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="meal_decisions")
    date       = models.DateField(verbose_name="Tanggal")
    count      = models.PositiveSmallIntegerField(verbose_name="Berapa kali")
    paid_by    = models.CharField(max_length=12, choices=PaidBy.choices, blank=True, default="", verbose_name="Ditanggung")
    note       = models.CharField(max_length=200, blank=True, default="", verbose_name="Catatan")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Keputusan uang makan"
        constraints  = [models.UniqueConstraint(fields=["employee", "date"], name="attendance_meal_one_per_day"),
                        models.CheckConstraint(check=models.Q(count__lte=5), name="attendance_meal_count_max")]
        indexes      = [models.Index(fields=["organization", "date"], name="attendance_meal_org_date")]


def spl_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()[:6] or ".jpg"
    return f"spl/{instance.organization_id}/{instance.start_date:%Y/%m}/{uuid.uuid4().hex}{ext}"


class DutyRequest(TenantScopedModel):
    """
    G25-3b (1 Des 2026, Anthony): tugas luar (DL) asked by the worker on his phone and approved by his atasan. Final with
    the atasan (HR approves nothing). Approving creates the one-day "Tugas luar: <tugas>" AttendanceExemption per date
    (exactly HR's "Tandai tugas luar", G17-3), so the pay effect lives in one place; `exemptions` keeps their ids so a
    later cancel removes exactly those days. Nothing is deleted: a withdrawn or cancelled request stays, with its status.
    """
    class Status(models.TextChoices):
        PENDING   = "pending",   "Menunggu atasan"
        APPROVED  = "approved",  "Disetujui atasan"
        REJECTED  = "rejected",  "Ditolak atasan"
        CANCELLED = "cancelled", "Dibatalkan"

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee        = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="duty_requests")
    start           = models.DateField(verbose_name="Mulai")
    end             = models.DateField(verbose_name="Sampai")
    task            = models.CharField(max_length=200, verbose_name="Tugas")
    status          = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by      = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+")
    decided_by_name = models.CharField(max_length=100, blank=True, default="")
    decided_at      = models.DateTimeField(null=True, blank=True)
    decision_note   = models.CharField(max_length=200, blank=True, default="", verbose_name="Alasan atasan")
    exemptions      = models.JSONField(default=list, blank=True)          # ids of the DL days approval created
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Pengajuan tugas luar"
        verbose_name_plural = "Pengajuan tugas luar"
        ordering            = ["-start", "-created_at"]
        indexes             = [models.Index(fields=["organization", "status"], name="attendance_dutyreq_org_status")]

    def __str__(self):
        return f"{self.employee} {self.start}..{self.end}: {self.task[:40]} ({self.status})"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class ForgotTapRequest(TenantScopedModel):
    """
    G25-5b-2 (5 Des 2026, Anthony: lupa finger is tolerated through "apply lupa finger"): ONE missing tap (masuk or
    pulang) asked by the worker on his phone with the time and a reason, decided by his atasan (forgot_tap.py,
    forgot_rules.py). Approving adds a ClockEvent with source "forgot" at `occurred_at` (kept in `event`), so the day
    is read like any tapped day. Nothing is deleted: a withdrawn, refused or cancelled request keeps its status.
    """
    class Status(models.TextChoices):
        PENDING   = "pending",   "Menunggu atasan"
        APPROVED  = "approved",  "Disetujui atasan"
        REJECTED  = "rejected",  "Ditolak atasan"
        CANCELLED = "cancelled", "Dibatalkan"

    class Kind(models.TextChoices):
        IN  = "in",  "Masuk"
        OUT = "out", "Pulang"

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee        = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="forgot_taps")
    date            = models.DateField(verbose_name="Tanggal")
    kind            = models.CharField(max_length=4, choices=Kind.choices, verbose_name="Tap")
    time            = models.TimeField(verbose_name="Jam")
    occurred_at     = models.DateTimeField(verbose_name="Waktu tap")          # date + time (night shift: next day)
    reason          = models.CharField(max_length=200, verbose_name="Alasan")
    status          = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    event           = models.ForeignKey(ClockEvent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by      = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+")
    decided_by_name = models.CharField(max_length=100, blank=True, default="")
    decided_at      = models.DateTimeField(null=True, blank=True)
    decision_note   = models.CharField(max_length=200, blank=True, default="", verbose_name="Alasan atasan")
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Pengajuan lupa finger"
        verbose_name_plural = "Pengajuan lupa finger"
        ordering            = ["-date", "-created_at"]
        indexes             = [models.Index(fields=["organization", "status"], name="attendance_forgot_org_status"),
                               models.Index(fields=["organization", "date"], name="attendance_forgot_org_date")]

    def __str__(self):
        return f"{self.employee} {self.date} {self.kind} {self.time:%H:%M} ({self.status})"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class LatePermitRequest(TenantScopedModel):
    """
    G25-5b-3 (5 Des 2026, Anthony: "izin terlambat yang disetujui SPV tidak dihitung UL"): the worker asks on his phone
    for a date (today or later) with the time he will be there at the latest; his atasan decides (late_permit.py,
    late_permit_rules.py). Nothing is written on the attendance day: the payroll and Siap gajian? read the approved
    permits, so cancelling one simply stops it counting. Nothing is deleted.
    """
    class Status(models.TextChoices):
        PENDING   = "pending",   "Menunggu atasan"
        APPROVED  = "approved",  "Disetujui atasan"
        REJECTED  = "rejected",  "Ditolak atasan"
        CANCELLED = "cancelled", "Dibatalkan"

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee        = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="late_permits")
    date            = models.DateField(verbose_name="Tanggal")
    until           = models.TimeField(verbose_name="Datang paling lambat")
    reason          = models.CharField(max_length=200, verbose_name="Alasan")
    status          = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by      = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+")
    decided_by_name = models.CharField(max_length=100, blank=True, default="")
    decided_at      = models.DateTimeField(null=True, blank=True)
    decision_note   = models.CharField(max_length=200, blank=True, default="", verbose_name="Alasan atasan")
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Pengajuan izin terlambat"
        verbose_name_plural = "Pengajuan izin terlambat"
        ordering            = ["-date", "-created_at"]
        indexes             = [models.Index(fields=["organization", "status"], name="attendance_permit_org_status"),
                               models.Index(fields=["organization", "date"], name="attendance_permit_org_date")]

    def __str__(self):
        return f"{self.employee} {self.date} s/d {self.until:%H:%M} ({self.status})"

    def _resolve_organization(self):
        return self.employee.organization if self.employee_id else None


class OvertimeOrder(TenantScopedModel):
    """G17-E1 (23 Nov 2026): an SPL (Surat Perintah Lembur) for one or more people (see spl.py)."""
    class Status(models.TextChoices):
        ACTIVE    = "active",    "Berlaku"
        CANCELLED = "cancelled", "Dibatalkan"

    class Source(models.TextChoices):
        PAPER = "paper", "SPL kertas (dicatat HR)"
        PHONE = "phone", "Dari HP atasan"

    class Kind(models.TextChoices):                       # G25-1b (30 Nov 2026)
        ORDER = "order", "Perintah / catatan lembur"
        PLAN  = "plan",  "Rencana lembur (karyawan ikut)"

    id            = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number        = models.PositiveIntegerField(verbose_name="Nomor SPL")
    start_date    = models.DateField(verbose_name="Mulai")
    end_date      = models.DateField(verbose_name="Sampai")
    work          = models.CharField(max_length=200, verbose_name="Pekerjaan")
    site          = models.ForeignKey("sites.Site", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    planned_start = models.TimeField(null=True, blank=True, verbose_name="Rencana mulai")
    planned_end   = models.TimeField(null=True, blank=True, verbose_name="Rencana selesai")
    issued_by_name = models.CharField(max_length=100, blank=True, default="", verbose_name="Dikeluarkan oleh")
    issued_by     = models.ForeignKey("employees.Employee", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")                                  # E2: the mandor on the phone
    source        = models.CharField(max_length=10, choices=Source.choices, default=Source.PAPER)
    # G25-1b: a rencana lembur (the SPV posts it, his crew tap "Ikut lembur", he accepts and sends it to HR)
    kind          = models.CharField(max_length=10, choices=Kind.choices, default=Kind.ORDER, verbose_name="Jenis")
    plan_sent_at  = models.DateTimeField(null=True, blank=True, verbose_name="Rencana dikirim ke HR")
    attachment    = models.FileField(upload_to=spl_path, blank=True, verbose_name="Foto SPL")
    note          = models.CharField(max_length=300, blank=True, default="")
    status        = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    cancel_note   = models.CharField(max_length=200, blank=True, default="")
    created_by    = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "SPL (Surat Perintah Lembur)"
        ordering = ["-start_date", "-number"]
        unique_together = [("organization", "number")]
        indexes = [models.Index(fields=["organization", "start_date"], name="attendance_spl_org_start")]

    def __str__(self):
        return f"SPL {self.number} {self.start_date} ({self.work})"


class OvertimeOrderPerson(TenantScopedModel):
    """G17-E1: one person on an SPL, with their consent (UU 27/2026 Pasal 116 ayat 1 huruf a)."""
    class Consent(models.TextChoices):
        YES     = "yes",     "Setuju"
        PENDING = "pending", "Belum tercatat"
        NO      = "no",      "Menolak"

    class Approval(models.TextChoices):                   # G25-1b: the SPV's decision on a rencana
        APPROVED = "approved", "Disetujui atasan"
        PENDING  = "pending",  "Menunggu keputusan atasan"
        REJECTED = "rejected", "Ditolak atasan"

    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order       = models.ForeignKey(OvertimeOrder, on_delete=models.CASCADE, related_name="people")
    employee    = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="overtime_orders")
    consent     = models.CharField(max_length=10, choices=Consent.choices, default=Consent.YES)
    consent_via = models.CharField(max_length=10, blank=True, default="", verbose_name="Persetujuan lewat")
    consent_at  = models.DateTimeField(null=True, blank=True)
    # G25-1 (30 Nov 2026, D12): "Dibayar sebagai": jam lembur, or an incentive instead of lembur hours that day
    # (the concrete-pump operator). Only for people marked "Lembur bisa diganti insentif".
    pay_as      = models.CharField(max_length=10, default="overtime", verbose_name="Dibayar sebagai",
                                   choices=[("overtime", "Jam lembur"), ("incentive", "Insentif (bukan jam lembur)")])
    # G25-1b: only "approved" people are covered by the SPL. Every existing row, HR's SPLs and the SPV's
    # "Catat dari log" are approved; "pending" = asked on a rencana ("Ikut lembur"), the SPV hasn't decided.
    approval      = models.CharField(max_length=10, choices=Approval.choices, default=Approval.APPROVED,
                                     verbose_name="Keputusan atasan")
    approval_note = models.CharField(max_length=200, blank=True, default="", verbose_name="Alasan atasan")
    approval_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Karyawan di SPL"
        unique_together = [("order", "employee")]

    def _resolve_organization(self):
        return self.order.organization if self.order_id else None
