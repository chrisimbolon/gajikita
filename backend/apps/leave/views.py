# =============================================================================
# === backend/apps/leave/views.py ===
# =============================================================================
"""
The worker's side of leave (G7, 28 Oct 2026). All under /api/worker/leave/.

  GET  /                  my balance, my requests, the choices, and (for a site manager)
                          my crew's requests waiting for me
  POST /                  ask for leave: kind, special_reason, start_date, end_date, reason, attachment
  POST <id>/cancel/       cancel my own request while it is still waiting
  POST <id>/decide/       site manager only: {action: approve|reject, note}
"""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.attendance.views import NOT_AN_EMPLOYEE, _my_employee

from . import rules
from .models import LeaveRequest, LeaveSettings
from django.db.models import Sum

from .services import (ACTIVE, LeaveError, annual_balance, can_approve_on_phone, create_leave, decide_leave,
                       sick_needs_hr)


def leave_payload(l):
    mandor = l.employee.mandor
    return {
        "id": str(l.id),
        "employee": {"id": str(l.employee.id), "employee_no": l.employee.employee_no, "full_name": l.employee.full_name},
        "kind": l.kind, "kind_label": l.get_kind_display(), "special_reason": l.special_reason, "label": l.label,
        "paid": l.paid,
        "start_date": l.start_date.isoformat(), "end_date": l.end_date.isoformat(), "days": l.days,
        "reason": l.reason,
        "has_attachment": bool(l.attachment),
        "sick_note_missing": rules.sick_note_missing(l.kind, l.days, bool(l.attachment)),
        "calendar_days": l.kind in rules.CALENDAR_KINDS,                                   # G14-2
        "notes": leave_notes(l),
        "status": l.status,
        "status_label": "Menunggu HR (surat dokter)" if l.waiting_hr else l.get_status_display(),     # G25-5b-1
        "waiting_hr": l.waiting_hr,
        "supervisor_ok_by": l.supervisor_ok_by.full_name if l.supervisor_ok_by else None,
        "supervisor_ok_at": l.supervisor_ok_at.isoformat() if l.supervisor_ok_at else None,
        "mc": l.mc, "mc_label": rules.MC_LABELS[l.mc] if l.mc else "",
        "source": l.source, "source_label": l.get_source_display(),
        "approver": mandor.full_name if mandor else None,
        "requested_at": l.created_at.isoformat(),
        "decided_by": l.decided_by.full_name if l.decided_by else None,
        "decided_at": l.decided_at.isoformat() if l.decided_at else None,
        "decision_note": l.decision_note,
    }


def leave_notes(l):
    """G14-2: soft notes for HR on cuti melahirkan, istirahat keguguran and istirahat panjang. Never a refusal."""
    if l.kind not in rules.CALENDAR_KINDS:
        return []
    used = 0
    if l.kind == rules.LONG_REST:
        used = (LeaveRequest.objects.filter(employee_id=l.employee_id, kind=rules.ANNUAL, status__in=ACTIVE,
                                            start_date__year=l.start_date.year)
                .aggregate(n=Sum("days"))["n"] or 0)
    return rules.leave_notes(l.kind, l.start_date, l.end_date, bool(l.attachment), annual_used_that_year=used)


def choices_payload(organization=None, employee=None):
    """G14-1: the cuti khusus reasons and limits follow the company's Pengaturan cuti; cuti haid only for women.
    G14-2: the phone never offers the kinds HR records (cuti melahirkan, istirahat keguguran / panjang);
    istirahat panjang only when it is switched on."""
    reasons, hidden, extra = rules.SPECIAL_REASONS, set(), {}
    if organization is not None:
        cfg = LeaveSettings.for_org(organization)
        reasons = rules.special_reasons(cfg.paternity_extra_days, cfg.menstrual_leave)
        if not cfg.long_rest:
            hidden.add(rules.LONG_REST)
        extra["maternity_extension_pay"] = cfg.maternity_extension_pay
        extra["sick_needs_hr"] = cfg.sick_needs_hr                                       # G25-5b-1
        if employee is not None:                                          # G25-4: the phone's date limit
            today = timezone.localdate()
            earliest = rules.notice_earliest(cfg.notice_days, today)
            extra["notice"] = {"days": cfg.notice_days, "kinds": list(rules.NOTICE_KINDS),
                               "earliest": earliest.isoformat() if earliest else None,
                               "text": rules.notice_text(cfg.notice_days, today)}
    if employee is not None:
        hidden |= set(rules.HR_ONLY)
        if employee.gender != "P":
            reasons = {k: v for k, v in reasons.items() if k != rules.MENSTRUAL}
    return {
        "kinds": [{"value": k, "label": v, "paid": rules.PAID[k]} for k, v in rules.KIND_LABELS.items()
                  if k not in hidden],
        "special_reasons": [{"value": k, "label": label, "days": days} for k, (label, days) in reasons.items()],
        **extra,
    }


def error_response(err):
    return Response({"success": False, "message": err.message, "errors": err.errors}, status=status.HTTP_400_BAD_REQUEST)


def _qs():
    return LeaveRequest.objects.select_related("employee", "employee__mandor", "decided_by", "supervisor_ok_by")


class LeaveInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=list(rules.KIND_LABELS))
    special_reason = serializers.CharField(required=False, allow_blank=True, default="")
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
    attachment = serializers.FileField(required=False, allow_null=True)


class DecisionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["approve", "reject"])
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class MyLeaveView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        me = _my_employee(request.user)
        if me is None:
            return Response({"success": False, "message": NOT_AN_EMPLOYEE}, status=status.HTTP_403_FORBIDDEN)
        mine = _qs().filter(employee=me)[:30]
        # G25-5b-1: a sick request he already said yes to waits for HR: it leaves his list, shown under "recent"
        crew = _qs().filter(employee__mandor=me, status=LeaveRequest.Status.PENDING,
                            supervisor_ok_at__isnull=True).order_by("start_date")
        recent = _qs().filter(employee__mandor=me).exclude(status=LeaveRequest.Status.PENDING,
                                                             supervisor_ok_at__isnull=True)[:10]
        return Response({
            "success": True,
            "employee": {"id": str(me.id), "full_name": me.full_name},
            "approver": me.mandor.full_name if me.mandor_id else None,
            "annual": annual_balance(me, timezone.localdate()),
            **choices_payload(me.organization, me),
            "requests": [leave_payload(l) for l in mine],
            "is_approver": me.crew.exists(),
            "to_approve": [leave_payload(l) for l in crew],
            "crew_recent": [leave_payload(l) for l in recent],
        })

    def post(self, request):
        me = _my_employee(request.user)
        if me is None:
            return Response({"success": False, "message": NOT_AN_EMPLOYEE}, status=status.HTTP_403_FORBIDDEN)
        ser = LeaveInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            leave = create_leave(employee=me, kind=d["kind"], special_reason=d["special_reason"], start=d["start_date"],
                                 end=d["end_date"], reason=d["reason"], attachment=d.get("attachment"),
                                 actor=request.user, by_worker=True)
        except LeaveError as err:
            return error_response(err)
        who = me.mandor.full_name if me.mandor_id else "HR"
        then = ""
        if sick_needs_hr(leave):                                                          # G25-5b-1
            then = (" HR memeriksa surat dokter: serahkan surat dokter asli ke HR. Tanpa surat dokter, hari sakit "
                    "tidak dibayar." if me.mandor_id else " Serahkan surat dokter asli ke HR. Tanpa surat dokter, "
                                                          "hari sakit tidak dibayar.")
        return Response({"success": True, "leave": leave_payload(_qs().get(pk=leave.pk)),
                         "message": f"Pengajuan terkirim ({leave.days} hari kerja). Menunggu persetujuan {who}.{then}"},
                        status=status.HTTP_201_CREATED)


class MyLeaveCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me = _my_employee(request.user)
        if me is None:
            return Response({"success": False, "message": NOT_AN_EMPLOYEE}, status=status.HTTP_403_FORBIDDEN)
        leave = get_object_or_404(_qs(), pk=pk, employee=me)
        if leave.status != LeaveRequest.Status.PENDING:
            return Response({"success": False, "message": "Hanya pengajuan yang masih menunggu yang bisa dibatalkan. "
                                                          "Hubungi HR untuk membatalkan cuti yang sudah disetujui."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            leave = decide_leave(leave, action="cancel", actor=request.user, note="Dibatalkan oleh karyawan")
        except LeaveError as err:
            return error_response(err)
        return Response({"success": True, "leave": leave_payload(_qs().get(pk=leave.pk))})


class CrewLeaveDecideView(APIView):
    """The site manager approves or rejects a crew member's request from the phone."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me = _my_employee(request.user)
        if me is None:
            return Response({"success": False, "message": NOT_AN_EMPLOYEE}, status=status.HTTP_403_FORBIDDEN)
        leave = get_object_or_404(_qs(), pk=pk, organization=me.organization)
        if not can_approve_on_phone(me, leave):
            return Response({"success": False, "message": "Anda bukan atasan karyawan ini."}, status=status.HTTP_403_FORBIDDEN)
        ser = DecisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:                                     # G25-5b-1: by_supervisor (sick may go on to HR for the letter)
            leave = decide_leave(leave, by_supervisor=True, action=ser.validated_data["action"], actor=request.user,
                                 note=ser.validated_data["note"])
        except LeaveError as err:
            return error_response(err)
        return Response({"success": True, "leave": leave_payload(_qs().get(pk=leave.pk))})
