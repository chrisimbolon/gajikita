# =============================================================================
# === backend/apps/employees/hr_views.py ===
# =============================================================================
"""
HR's Employees screen (G2b, 27 Oct 2026).

  GET/POST   /api/hr/employees/             list (?q= name or no., ?status=) / add
  GET/PATCH  /api/hr/employees/<id>/        one employee / edit
  POST       /api/hr/employees/<id>/login/  turn on phone + PIN login, or reset the PIN.
                                            Returns the PIN once, for HR to hand over.
  POST       /api/hr/employees/<id>/login/email/  G31-1: a new temporary PIN, sent to the karyawan's e-mail.
                                            The PIN is not returned to HR.

Sites, shift and mandor can only point at things in HR's own company.

G38-1 (22 Des 2026) — Staf HR (tanpa uang) uses the same four views through StaffEmployeeSerializer: an ALLOW-list of
fields, so a field added to Employee later stays hidden from Staf HR until somebody adds it here on purpose. No
wage, allowance, BPJS, PPh, bank, NIK, NPWP or PTKP; the e-mail only masked (it receives PINs, so only HR changes it);
"pay_missing" tells HR that the wage is still empty. Staf HR adds a new person without a wage (HR fills it in);
sending money fields is refused, not ignored. Staf HR cannot change their own record or send their own PIN.
The PIN screen (login/) stays HR-only: a PIN shown on screen is a PIN somebody else has seen.
"""
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit                                                  # G45-3a
from apps.core.changes import differences, labels_text, snapshot
from apps.organizations import access                                                      # G39-0
from apps.organizations.permissions import IsCompanyHR, IsCompanyStaff, is_staff, own_problem   # G38-1
from apps.sites.models import Shift, Site

from .models import Employee
from .pin_email import PIN_EMAIL_HOURS, PinEmailError, send_pin_email                    # G31-1
from .worker_login import WORKER_EMAIL_DOMAIN, enable_login


class EmployeeSerializer(serializers.ModelSerializer):
    sites = serializers.PrimaryKeyRelatedField(many=True, queryset=Site.objects.none(), required=False)
    default_site = serializers.PrimaryKeyRelatedField(queryset=Site.objects.none(), allow_null=True, required=False)
    default_shift = serializers.PrimaryKeyRelatedField(queryset=Shift.objects.none(), allow_null=True, required=False)
    mandor = serializers.PrimaryKeyRelatedField(queryset=Employee.objects.none(), allow_null=True, required=False)
    has_login = serializers.SerializerMethodField()
    login_locked = serializers.SerializerMethodField()
    machine_ids = serializers.SerializerMethodField()          # G12f.1a: IDs on the other fingerprint machines
    attendance_exempt = serializers.SerializerMethodField()    # G12i: the "tidak wajib absen" period covering today
    contract = serializers.SerializerMethodField()             # G43-3a: «Riwayat kontrak», law warnings, undo

    class Meta:
        model = Employee
        fields = [
            "id", "employee_no", "full_name", "position", "nik", "npwp", "ptkp_status", "gender", "ptkp_checked", "join_date", "end_date",
            "employment_type", "pay_type", "base_rate", "fixed_allowance", "overtime_eligible", "overtime_or_incentive", "bpjs_tk_enrolled", "meal_rule", "bank_name", "bank_account_no", "bank_account_name",
            "jht_by_company", "pph21_by_company", "pph21_gross_up", "attendance_bonus", "bpjs_wage", "jp_enrolled",                                   # G13-3
            "bpjs_kesehatan_no", "bpjs_tk_no", "phone", "fingerprint_id", "probation_end_date", "sites", "default_site", "default_shift", "mandor",
            "status", "login_phone", "must_change_pin", "has_login", "login_locked", "machine_ids", "created_at",
            "attendance_exempt",
            "email", "pin_expires_at",                                                                  # G31-1
            "contract_end_date", "probation_result", "contract",                                         # G43-3a
        ]
        read_only_fields = ["id", "login_phone", "must_change_pin", "created_at", "pin_expires_at",
                            "probation_result"]                       # G43-3a: decided through /contracts/

    def validate_email(self, value):                                                               # G31-1
        value = (value or "").strip().lower()
        if value.endswith("@" + WORKER_EMAIL_DOMAIN):
            raise serializers.ValidationError("Ini alamat internal SeeGaji. Isi email pribadi karyawan, atau kosongkan.")
        return value

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        org = self.context["org"]
        self.fields["sites"].child_relation.queryset = Site.objects.filter(organization=org)
        self.fields["default_site"].queryset = Site.objects.filter(organization=org)
        self.fields["default_shift"].queryset = Shift.objects.filter(organization=org)
        self.fields["mandor"].queryset = Employee.objects.filter(organization=org)

    def get_has_login(self, obj):
        return bool(obj.user_id and obj.login_phone)

    def get_login_locked(self, obj):
        return bool(obj.pin_locked_until and obj.pin_locked_until > timezone.now())

    def get_machine_ids(self, obj):
        return [{"machine": str(r.machine_id), "machine_name": r.machine.name, "fingerprint_id": r.fingerprint_id}
                for r in obj.machine_ids.all()]

    def get_contract(self, obj):                                                     # G43-3a
        from .contracts import info
        return info(obj) if obj.pk else None

    def get_attendance_exempt(self, obj):
        from apps.attendance.exemption_views import current_exemption
        return current_exemption(obj) if obj.pk else None

    def validate_attendance_bonus(self, value):                                     # G13-3
        if value is not None and value < 0:
            raise serializers.ValidationError("Tunjangan kehadiran tidak boleh minus.")
        return value

    def validate_bpjs_wage(self, value):                                            # G16-1: 0 = empty
        if value is not None and value < 0:
            raise serializers.ValidationError("Upah BPJS tidak boleh minus.")
        return value or None

    def validate_employee_no(self, value):
        value = value.strip()
        qs = Employee.objects.filter(organization=self.context["org"], employee_no__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("No. karyawan sudah dipakai.")
        return value

    def validate_fingerprint_id(self, value):
        value = (value or "").strip()
        value = value.lstrip("0") or ("0" if value else "")      # "0015" on the machine = "15"
        if value:
            qs = Employee.objects.filter(organization=self.context["org"], fingerprint_id=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            other = qs.first()
            if other:
                raise serializers.ValidationError(f"ID ini sudah dipakai {other.full_name} ({other.employee_no}).")
        return value

    def validate(self, attrs):
        mandor = attrs.get("mandor")
        if mandor is not None and self.instance is not None and mandor.pk == self.instance.pk:
            raise serializers.ValidationError({"mandor": "Karyawan tidak bisa menjadi mandor untuk dirinya sendiri."})
        if mandor is not None and self.instance is not None:                                 # G25-0: no circles
            from . import crew
            from .bulk_views import atasan_map
            if crew.would_loop(str(self.instance.pk), str(mandor.pk), atasan_map(self.context["org"])):
                raise serializers.ValidationError({"mandor": f"{mandor.full_name} ada di bawah {self.instance.full_name}; "
                                                             "atasan tidak boleh melingkar."})
        end, start = attrs.get("end_date"), attrs.get("join_date", getattr(self.instance, "join_date", None))
        if end and start and end < start:
            raise serializers.ValidationError({"end_date": "Tanggal keluar tidak boleh sebelum tanggal masuk."})
        # G43-3a: «Kontrak sampai» belongs to a PKWT only; switching to another type empties it (the history stays)
        kind = attrs.get("employment_type", getattr(self.instance, "employment_type", Employee.EmploymentType.PKWTT))
        if kind != Employee.EmploymentType.PKWT:
            if "contract_end_date" in attrs or getattr(self.instance, "contract_end_date", None):
                attrs["contract_end_date"] = None
        elif attrs.get("contract_end_date") and start and attrs["contract_end_date"] < start:
            raise serializers.ValidationError({"contract_end_date": "Kontrak sampai tidak boleh sebelum tanggal masuk."})
        return attrs

    def update(self, instance, validated_data):
        # G43-3a: a new «Masa percobaan sampai» is a new masa percobaan: the old decision no longer applies
        if "probation_end_date" in validated_data and validated_data["probation_end_date"] != instance.probation_end_date:
            instance.probation_result = ""
        return super().update(instance, validated_data)


# ── G38-1: what Staf HR sees and may change ──
STAFF_FIELDS = [
    "id", "employee_no", "full_name", "position", "gender", "join_date", "end_date", "employment_type",
    "phone", "fingerprint_id", "probation_end_date", "sites", "default_site", "default_shift", "mandor",
    "status", "login_phone", "must_change_pin", "has_login", "login_locked", "machine_ids", "created_at",
    "attendance_exempt", "email", "pin_expires_at", "pay_missing",
    "contract_end_date", "probation_result", "contract",                                         # G43-3a
]
STAFF_READ_ONLY = ["end_date", "status", "email",          # leaving and the PIN e-mail are HR's
                   "contract_end_date", "probation_result", "contract"]   # G43-3a: contracts are decided by HR


class StaffEmployeeSerializer(EmployeeSerializer):
    pay_missing = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()

    class Meta(EmployeeSerializer.Meta):
        fields = STAFF_FIELDS
        read_only_fields = EmployeeSerializer.Meta.read_only_fields + STAFF_READ_ONLY

    def get_pay_missing(self, obj):
        return not obj.base_rate

    def validate(self, attrs):
        # G43-3a: making a contract worker permanent (which empties «Kontrak sampai») is HR's decision
        kind = attrs.get("employment_type")
        if (self.instance is not None and kind and kind != self.instance.employment_type
                and self.instance.employment_type == Employee.EmploymentType.PKWT):
            raise serializers.ValidationError({"employment_type": "Status karyawan kontrak diubah oleh HR "
                                                                  "(Ringkasan → kontrak: Jadikan tetap)."})
        return super().validate(attrs)

    def get_email(self, obj):
        from .pin_email import mask_email
        return mask_email(obj.email) if obj.email else ""


# G39-0: with «Detail karyawan: Tidak» the list keeps what other pages need (name, No., site, shift, login state) and
# empties the personal fields; empty, not missing, so every page that reads them keeps working.
PERSONAL = ("phone", "email", "gender", "position", "fingerprint_id", "machine_ids", "login_phone",
            "probation_end_date", "pin_expires_at",
            "contract_end_date", "probation_result", "contract")                                  # G43-3a


def _list_only(row):
    out = dict(row)
    for k in PERSONAL:
        if k in out:
            out[k] = [] if isinstance(out[k], list) else ("" if isinstance(out[k], str) else None)
    return out


def _serializer(request):
    return StaffEmployeeSerializer if is_staff(request) else EmployeeSerializer


def _staff_writes(request):
    """G38-1: a Staf HR sending anything outside the allow-list is refused, so nothing is quietly dropped."""
    if not is_staff(request):
        return None
    allowed = set(STAFF_FIELDS) - set(STAFF_READ_ONLY) - {"id", "pay_missing", "created_at", "login_phone",
                                                          "must_change_pin", "has_login", "login_locked",
                                                          "machine_ids", "attendance_exempt", "pin_expires_at"}
    extra = sorted(k for k in request.data.keys() if k not in allowed)
    if not extra and own_problem(request, request.data.get("mandor")):
        return Response({"success": False, "message": "Staf HR tidak bisa menjadikan dirinya atasan orang lain. Minta HR."},
                        status=status.HTTP_403_FORBIDDEN)
    if extra:
        return Response({"success": False, "message": "Staf HR tidak bisa mengubah upah, bank, BPJS, pajak, email, "
                                                      "kontrak atau status keluar. Minta HR.", "fields": extra},
                        status=status.HTTP_403_FORBIDDEN)
    return None


def _employees(org):
    return (Employee.objects.filter(organization=org)
            .select_related("default_site", "default_shift")
            .prefetch_related("sites", "machine_ids__machine", "attendance_exemptions",           # G12i
                              "contract_steps"))                                                  # G43-3a


# G45-3a: what the change log says about an edited employee (NIK, NPWP, bank and BPJS numbers: last 4 digits only)
LOGGED = {
    "employee_no": "No. Karyawan", "full_name": "Nama", "position": "Jabatan", "nik": "NIK", "npwp": "NPWP",
    "ptkp_status": "Status PTKP", "ptkp_checked": "PTKP sudah dicek", "gender": "Jenis kelamin", "phone": "No. HP",
    "email": "Email", "fingerprint_id": "ID mesin fingerprint", "join_date": "Tanggal masuk", "end_date": "Tanggal keluar",
    "status": "Status", "employment_type": "Hubungan kerja", "contract_end_date": "Kontrak sampai",
    "probation_end_date": "Masa percobaan sampai", "probation_result": "Hasil masa percobaan", "sites": "Lokasi kerja",
    "default_site": "Lokasi utama", "default_shift": "Shift", "mandor": "Atasan (SPV)", "pay_type": "Jenis upah",
    "base_rate": "Upah / gaji pokok", "fixed_allowance": "Tunjangan tetap", "attendance_bonus": "Tunjangan kehadiran",
    "meal_rule": "Uang makan", "overtime_eligible": "Berhak upah lembur",
    "overtime_or_incentive": "Lembur bisa diganti insentif", "bpjs_tk_enrolled": "Terdaftar BPJS Ketenagakerjaan",
    "jht_by_company": "JHT ditanggung perusahaan", "bpjs_wage": "Upah dilaporkan ke BPJS", "jp_enrolled": "Ikut Jaminan Pensiun",
    "pph21_by_company": "PPh 21 ditanggung perusahaan", "pph21_gross_up": "PPh 21 gross-up", "bank_name": "Bank",
    "bank_account_no": "No. rekening", "bank_account_name": "Nama pemilik rekening",
    "bpjs_kesehatan_no": "No. BPJS Kesehatan", "bpjs_tk_no": "No. BPJS Ketenagakerjaan",
}


class EmployeeListView(APIView):
    permission_classes = [IsCompanyStaff]                                                  # G38-1

    def get(self, request):
        qs = _employees(request.hr_org)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(full_name__icontains=q) | Q(employee_no__icontains=q) | Q(phone__icontains=q))
        if request.query_params.get("status") in (Employee.Status.ACTIVE, Employee.Status.RESIGNED):
            qs = qs.filter(status=request.query_params["status"])
        data = _serializer(request)(qs.order_by("full_name"), many=True, context={"org": request.hr_org}).data
        if access.level(request, "karyawan_detail") == access.NONE:                          # G39-0
            data = [_list_only(row) for row in data]
        return Response({"success": True, "employees": data})

    def post(self, request):
        refused = _staff_writes(request)                                                   # G38-1
        if refused:
            return refused
        ser = _serializer(request)(data=request.data, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        with transaction.atomic():                                                          # G45-3a: saved and logged
            emp = ser.save(organization=request.hr_org)
            if not is_staff(request):
                record_audit(organization=request.hr_org, actor=request.user, action="employee.add", target=emp,
                             summary=f"{emp.full_name} ({emp.employee_no}) ditambah")
        if is_staff(request):                                                               # G38-1: HR fills the wage
            record_audit(organization=request.hr_org, actor=request.user, action="employee.add_by_staff", target=emp,
                         summary=f"{emp.full_name} ({emp.employee_no}) ditambah Staf HR; upah belum diisi")
        return Response({"success": True, "employee": _serializer(request)(emp, context={"org": request.hr_org}).data},
                        status=status.HTTP_201_CREATED)


def _days_follow_shift(emp, actor):
    """G17-5.1 (15 Nov 2026): every attendance day keeps the shift it was created with. When HR gives the
    employee another shift (Tari and Dila: Pagi -> Kantor with Saturday until 12:00), the days not yet in a
    LOCKED payroll follow it; locked days never change. Without this the old shift kept judging October, and
    5 Saturdays x 5 hours still showed as leaving early. -> how many days moved."""
    from apps.attendance.models import AttendanceDay
    if emp.default_shift_id is None:
        return 0
    days = AttendanceDay.objects.filter(employee=emp, is_locked=False).exclude(shift_id=emp.default_shift_id)
    n = days.update(shift=emp.default_shift)
    if n:
        record_audit(organization=emp.organization, actor=actor, action="attendance.shift_follow", target=emp,
                     summary=f"{emp.full_name}: {n} hari absensi (belum dikunci) pindah ke shift {emp.default_shift.name}"[:255],
                     after={"shift": str(emp.default_shift_id), "days": n})
    return n


class EmployeeDetailView(APIView):
    permission_classes = [IsCompanyStaff]                                                  # G38-1

    def get(self, request, pk):
        emp = get_object_or_404(_employees(request.hr_org), pk=pk)
        return Response({"success": True, "employee": _serializer(request)(emp, context={"org": request.hr_org}).data})

    def patch(self, request, pk):
        emp = get_object_or_404(_employees(request.hr_org), pk=pk)
        own = own_problem(request, emp.pk)                                                 # G38-1
        if own:
            return Response({"success": False, "message": own}, status=status.HTTP_403_FORBIDDEN)
        refused = _staff_writes(request)
        if refused:
            return refused
        ser = _serializer(request)(emp, data=request.data, partial=True, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        with transaction.atomic():                                                          # G45-3a: saved and logged
            was = snapshot(Employee.objects.get(pk=emp.pk), LOGGED)
            ser.save()
            changes = differences(was, snapshot(Employee.objects.get(pk=emp.pk), LOGGED), LOGGED)
            if changes:
                record_audit(organization=request.hr_org, actor=request.user, action="employee.edit", target=emp,
                             summary=f"{emp.full_name} ({emp.employee_no}): {labels_text(changes)}", changes=changes)
        emp.refresh_from_db()
        moved = _days_follow_shift(emp, request.user) if "default_shift" in ser.validated_data else 0
        data = _serializer(request)(emp, context={"org": request.hr_org}).data
        data["shift_days_moved"] = moved                                                   # G17-5.1
        return Response({"success": True, "employee": data})


class EmployeePinEmailView(APIView):
    """G31-1: POST {phone?} -> a new temporary PIN goes to the karyawan's e-mail. All or nothing (pin_email.py).
    G38-1: Staf HR too (the PIN goes to the saved e-mail, never on screen), but not for their own record."""
    permission_classes = [IsCompanyStaff]

    def post(self, request, pk):
        emp = get_object_or_404(Employee.objects.select_related("organization"), pk=pk, organization=request.hr_org)
        own = own_problem(request, emp.pk)
        if own:
            return Response({"success": False, "message": own}, status=status.HTTP_403_FORBIDDEN)
        try:
            sent = send_pin_email(emp, request.data.get("phone") or "", request.user)
        except PinEmailError as err:
            return Response({"success": False, "message": err.message}, status=err.status)
        emp.refresh_from_db()
        return Response({"success": True, "email": sent["email"], "expires_at": sent["expires_at"],
                         "hours": PIN_EMAIL_HOURS,
                         "message": f"PIN baru dikirim ke {sent['email']}. Berlaku {PIN_EMAIL_HOURS} jam.",
                         "employee": _serializer(request)(emp, context={"org": request.hr_org}).data})


class EmployeeLoginView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        emp = get_object_or_404(Employee, pk=pk, organization=request.hr_org)
        if not emp.is_active:
            return Response({"success": False, "message": "Karyawan sudah keluar; login tidak bisa diaktifkan."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            pin = enable_login(emp, request.data.get("phone") or emp.login_phone or emp.phone,
                               request.data.get("pin") or None)
            # G25-0: never the PIN
            record_audit(organization=request.hr_org, actor=request.user, action="employee.phone_login", target=emp,
                         summary=f"{emp.full_name}: login HP diaktifkan / PIN baru ({emp.login_phone})",
                         after={"login_phone": emp.login_phone})
        except ValueError as err:
            return Response({"success": False, "message": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        emp.refresh_from_db()
        return Response({"success": True, "pin": pin, "login_phone": emp.login_phone,
                         "employee": EmployeeSerializer(emp, context={"org": request.hr_org}).data})
