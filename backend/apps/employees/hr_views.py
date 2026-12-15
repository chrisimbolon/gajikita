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
"""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.permissions import IsCompanyHR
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
        ]
        read_only_fields = ["id", "login_phone", "must_change_pin", "created_at", "pin_expires_at"]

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
        return attrs


def _employees(org):
    return (Employee.objects.filter(organization=org)
            .select_related("default_site", "default_shift")
            .prefetch_related("sites", "machine_ids__machine", "attendance_exemptions"))           # G12i


class EmployeeListView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        qs = _employees(request.hr_org)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(full_name__icontains=q) | Q(employee_no__icontains=q) | Q(phone__icontains=q))
        if request.query_params.get("status") in (Employee.Status.ACTIVE, Employee.Status.RESIGNED):
            qs = qs.filter(status=request.query_params["status"])
        data = EmployeeSerializer(qs.order_by("full_name"), many=True, context={"org": request.hr_org}).data
        return Response({"success": True, "employees": data})

    def post(self, request):
        ser = EmployeeSerializer(data=request.data, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        emp = ser.save(organization=request.hr_org)
        return Response({"success": True, "employee": EmployeeSerializer(emp, context={"org": request.hr_org}).data},
                        status=status.HTTP_201_CREATED)


def _days_follow_shift(emp, actor):
    """G17-5.1 (15 Nov 2026): every attendance day keeps the shift it was created with. When HR gives the
    employee another shift (Tari and Dila: Pagi -> Kantor with Saturday until 12:00), the days not yet in a
    LOCKED payroll follow it; locked days never change. Without this the old shift kept judging October, and
    5 Saturdays x 5 hours still showed as leaving early. -> how many days moved."""
    from apps.attendance.models import AttendanceDay
    from apps.core.audit import record_audit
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
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        emp = get_object_or_404(_employees(request.hr_org), pk=pk)
        return Response({"success": True, "employee": EmployeeSerializer(emp, context={"org": request.hr_org}).data})

    def patch(self, request, pk):
        emp = get_object_or_404(_employees(request.hr_org), pk=pk)
        ser = EmployeeSerializer(emp, data=request.data, partial=True, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        ser.save()
        emp.refresh_from_db()
        moved = _days_follow_shift(emp, request.user) if "default_shift" in ser.validated_data else 0
        data = EmployeeSerializer(emp, context={"org": request.hr_org}).data
        data["shift_days_moved"] = moved                                                   # G17-5.1
        return Response({"success": True, "employee": data})


class EmployeePinEmailView(APIView):
    """G31-1: POST {phone?} -> a new temporary PIN goes to the karyawan's e-mail. All or nothing (pin_email.py)."""
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        emp = get_object_or_404(Employee.objects.select_related("organization"), pk=pk, organization=request.hr_org)
        try:
            sent = send_pin_email(emp, request.data.get("phone") or "", request.user)
        except PinEmailError as err:
            return Response({"success": False, "message": err.message}, status=err.status)
        emp.refresh_from_db()
        return Response({"success": True, "email": sent["email"], "expires_at": sent["expires_at"],
                         "hours": PIN_EMAIL_HOURS,
                         "message": f"PIN baru dikirim ke {sent['email']}. Berlaku {PIN_EMAIL_HOURS} jam.",
                         "employee": EmployeeSerializer(emp, context={"org": request.hr_org}).data})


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
            from apps.core.audit import record_audit                                     # G25-0: never the PIN
            record_audit(organization=request.hr_org, actor=request.user, action="employee.phone_login", target=emp,
                         summary=f"{emp.full_name}: login HP diaktifkan / PIN baru ({emp.login_phone})",
                         after={"login_phone": emp.login_phone})
        except ValueError as err:
            return Response({"success": False, "message": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        emp.refresh_from_db()
        return Response({"success": True, "pin": pin, "login_phone": emp.login_phone,
                         "employee": EmployeeSerializer(emp, context={"org": request.hr_org}).data})
