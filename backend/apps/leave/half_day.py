# =============================================================================
# === backend/apps/leave/half_day.py ===
# =============================================================================
"""
G27-8 (7 Des 2026) — ½ hari cuti / izin recorded by HR in Cuti & Izin ("Catat formulir" → Lama: ½ hari).

Until now the only way to record a ½ day was the notes page (Catatan HR → keputusan), which needs the customer's
Excel notes imported. SeeGaji won't adopt every company's own Excel (Chris, 7 Des: multi-tenant, a standard template
later), so HR records the fact here, directly.

It writes what the notes page writes and what payroll and the leave balance already count, nothing new:
  AttendanceDay.half_day_leave = "paid"   ½ hari cuti tahunan: no pay cut, ½ day off the year's cuti (G23-3)
                               = "unpaid" ½ hari izin tanpa upah: ½ day of pay cut (G17-4)
  and the day approved with the late forgiven (the ½ day covers the hours away), decision_note "½ hari: <alasan>".

Refused, with the reason, never half done:
  a date outside the person's employment; not one of their working days (Libur, day off); more than 60 days ahead;
  a full-day cuti / izin already on that date; a ½ day already there; a locked payroll; lembur on that day still
  undecided (approving the day would drop it silently: decide the lembur first); paid without ½ day of cuti left.
  GET  /api/hr/leave/half-day/?year=&q=        the ½ days of a year (newest first)
  POST /api/hr/leave/half-day/                 {employee, date, kind: paid | unpaid, reason}
  POST /api/hr/leave/half-day/<day id>/cancel/ the day back to "belum ditinjau" (½ day, approval and forgiveness gone)
Audited ("leave.half_day", "leave.half_day_cancel").
G33-3: a ½ day the worker asked on the phone and the atasan approved is in this list too (half_request.py); cancelling
it here cancels his request as well.
"""
from datetime import date as Date, timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.attendance.models import AttendanceDay
from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyStaff, own_problem   # G38-1

from .models import HalfDayRequest, LeaveRequest
from .services import ACTIVE, annual_balance, count_days, tidy_days

PAID, UNPAID = "paid", "unpaid"
KINDS = {PAID: "½ hari cuti tahunan", UNPAID: "½ hari izin tanpa upah (UL)"}                    # G33-2: UL
AHEAD_DAYS = 60
PREFIX = "½ hari: "


def problem(*, kind, d, today, joined, left_on, working, full_leave, half_already, locked, overtime_open,
            annual_left, entitled, reason, needs_opening=False):
    """Pure: why this ½ day can't be recorded, or None. Every input is a plain value (tested without a database)."""
    if kind not in KINDS:
        return "Pilih: ½ hari cuti tahunan atau ½ hari izin tanpa upah."
    if len((reason or "").strip()) < 2:                                   # G28-4b: "UL" is a reason
        return "Tulis alasannya (minimal 2 huruf, mis. UL)."
    if d < joined or (left_on is not None and d > left_on):
        return "Tanggal itu di luar masa kerja karyawan ini."
    if d > today + timedelta(days=AHEAD_DAYS):
        return f"Paling jauh {AHEAD_DAYS} hari ke depan."
    if not working:
        return "Tanggal itu bukan hari kerja karyawan ini (libur / hari off)."
    if full_leave:
        return f"Sudah ada {full_leave} di tanggal itu."
    if half_already:
        return "Sudah ada ½ hari di tanggal itu. Batalkan dulu kalau mau diganti."
    if locked:
        return "Tanggal itu sudah masuk payroll yang dikunci."
    if overtime_open:
        return "Hari itu ada lembur yang belum diputuskan. Putuskan lembur dulu di Siap gajian?, lalu catat ½ hari."
    if kind == PAID:
        if needs_opening:                                                                      # G36-1
            return ("Saldo awal cuti tahunan belum diisi. HR mengisinya di Cuti & Izin → Pengaturan cuti.")
        if entitled <= 0:
            return "Belum berhak cuti tahunan. Pilih ½ hari izin tanpa upah."
        if annual_left < 0.5:
            return (f"Sisa cuti tahunan {str(tidy_days(annual_left)).replace('.', ',')} hari, tidak cukup untuk ½ hari. "
                    f"Pilih ½ hari izin tanpa upah.")
    return None


def _row(day, asked=None):                             # asked: the approved request from the phone (G33-3)
    return {"id": str(day.pk), "employee": {"id": str(day.employee_id), "full_name": day.employee.full_name,
                                            "employee_no": day.employee.employee_no},
            "date": day.date.isoformat(), "kind": day.half_day_leave, "label": KINDS.get(day.half_day_leave, ""),
            "reason": asked.reason if asked else day.decision_note[len(PREFIX):] if day.decision_note.startswith(PREFIX) else day.decision_note,
            "decided_by": getattr((asked or day).decided_by, "full_name", "") or "", "phone": asked is not None,
            "locked": day.is_locked}


def _overtime_open(day):
    """Lembur on the day that HR hasn't decided (the payroll pays only decided lembur once the day is approved)."""
    if day is None or day.decision or day.overtime_approved_minutes is not None:
        return False
    from apps.attendance.review import evaluate
    return bool(evaluate(day).overtime_proposed_minutes)


class Input(serializers.Serializer):
    employee = serializers.UUIDField()
    date = serializers.DateField()
    kind = serializers.CharField()
    reason = serializers.CharField(allow_blank=True, max_length=500)


class HalfDayView(APIView):
    permission_classes = [IsCompanyStaff]                                     # G38-1: Staf HR too

    def get(self, request):
        org = request.hr_org
        try:
            year = int(request.query_params.get("year") or timezone.localdate().year)
        except ValueError:
            year = timezone.localdate().year
        qs = (AttendanceDay.objects.filter(organization=org, date__year=year, half_day_leave__in=list(KINDS))
              .select_related("employee", "decided_by").order_by("-date", "employee__full_name"))
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(employee__full_name__icontains=q) | Q(employee__employee_no__icontains=q))
        asked = {(x.employee_id, x.date, x.kind): x                                                  # G33-3
                 for x in HalfDayRequest.objects.filter(organization=org, date__year=year,
                                                        status=HalfDayRequest.Status.APPROVED).select_related("decided_by")}
        return Response({"year": year, "kinds": KINDS, "rows": [
            _row(x, asked.get((x.employee_id, x.date, x.half_day_leave))) for x in qs[:500]]})

    def post(self, request):
        org = request.hr_org
        s = Input(data=request.data)
        if not s.is_valid():
            return Response({"success": False, "message": "Periksa karyawan, tanggal dan alasannya.",
                             "errors": s.errors}, status=status.HTTP_400_BAD_REQUEST)
        v = s.validated_data
        emp = get_object_or_404(Employee.objects.filter(organization=org), pk=v["employee"])
        own = own_problem(request, emp.pk)                                                  # G38-1
        if own:
            return Response({"success": False, "message": own}, status=status.HTTP_403_FORBIDDEN)
        d, kind, reason = v["date"], v["kind"], v["reason"].strip()
        from . import half_request
        if half_request.waiting(emp, d, d):                                                 # G33-3
            return Response({"success": False, "message": half_request.WAITING}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            day = AttendanceDay.objects.select_for_update().filter(employee=emp, date=d).first()
            full = (LeaveRequest.objects.filter(employee=emp, status__in=ACTIVE, start_date__lte=d, end_date__gte=d)
                    .first())
            bal = annual_balance(emp, d)
            why = problem(kind=kind, d=d, today=timezone.localdate(), joined=emp.join_date,
                          left_on=getattr(emp, "end_date", None), working=count_days(emp, d, d) == 1,
                          full_leave=(full.get_kind_display().lower() if full else ""),
                          half_already=bool(day and day.half_day_leave), locked=bool(day and day.is_locked),
                          overtime_open=_overtime_open(day), annual_left=bal["left"], entitled=bal["entitled"],
                          reason=reason, needs_opening=bal["needs_opening"])
            if why:
                return Response({"success": False, "message": why}, status=status.HTTP_400_BAD_REQUEST)
            if day is None:
                day = AttendanceDay.objects.create(organization=org, employee=emp, date=d, shift=emp.default_shift)
            before = {"decision": day.decision, "waive_late": day.waive_late, "half_day_leave": day.half_day_leave}
            day.decision, day.waive_late, day.half_day_leave = "approved", True, kind
            day.decision_note = (PREFIX + reason)[:1000]
            day.decided_by, day.decided_at = request.user, timezone.now()
            day.save(update_fields=["decision", "waive_late", "half_day_leave", "decision_note", "decided_by",
                                    "decided_at", "updated_at"])
            record_audit(organization=org, actor=request.user, action="leave.half_day", target=day,
                         summary=f"{emp.full_name} {d:%d-%m-%Y}: {KINDS[kind]} ({reason})"[:255],
                         before=before, after={"decision": "approved", "waive_late": True, "half_day_leave": kind})
        left = annual_balance(emp, d)["left"]
        return Response({"success": True, "row": _row(day), "annual_left": left,
                         "message": f"{emp.full_name}: {KINDS[kind]} {d:%d-%m-%Y} dicatat."
                                    + (f" Sisa cuti tahunan {str(tidy_days(left)).replace('.', ',')} hari."
                                       if kind == PAID else "")},
                        status=status.HTTP_201_CREATED)


class HalfDayCancelView(APIView):
    permission_classes = [IsCompanyStaff]                                     # G38-1: Staf HR too

    def post(self, request, pk):
        org = request.hr_org
        with transaction.atomic():
            day = get_object_or_404(AttendanceDay.objects.select_for_update().select_related("employee")
                                    .filter(organization=org).exclude(half_day_leave=""), pk=pk)
            own = own_problem(request, day.employee_id)                                     # G38-1
            if own:
                return Response({"success": False, "message": own}, status=status.HTTP_403_FORBIDDEN)
            if day.is_locked:
                return Response({"success": False, "message": "Tanggal itu sudah masuk payroll yang dikunci."},
                                status=status.HTTP_400_BAD_REQUEST)
            before = {"decision": day.decision, "waive_late": day.waive_late, "half_day_leave": day.half_day_leave,
                      "decision_note": day.decision_note}
            day.decision, day.waive_late, day.half_day_leave, day.decision_note = "", False, "", ""
            day.decided_by, day.decided_at = None, None
            day.save(update_fields=["decision", "waive_late", "half_day_leave", "decision_note", "decided_by",
                                    "decided_at", "updated_at"])
            record_audit(organization=org, actor=request.user, action="leave.half_day_cancel", target=day,
                         summary=f"{day.employee.full_name} {day.date:%d-%m-%Y}: ½ hari dibatalkan"[:255],
                         before=before, after={"decision": "", "waive_late": False, "half_day_leave": ""})
            from . import half_request                                                       # G33-3
            half_request.release(day.employee, day.date, request.user, "Dibatalkan HR")
        return Response({"success": True,
                         "message": f"{day.employee.full_name} {day.date:%d-%m-%Y}: ½ hari dibatalkan, hari itu "
                                    f"kembali belum ditinjau."})
