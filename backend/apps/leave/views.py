# =============================================================================
# === backend/apps/leave/views.py ===
# =============================================================================
"""
The worker's side of leave (G7, 28 Oct 2026). All under /api/worker/leave/.

  GET  /                  my balance, my requests, the choices, and (for a site manager)
                          my crew's requests waiting for me (whole days and ½ days in one list, G33-3)
  POST /                  ask for leave: kind, special_reason, start_date, end_date, reason, attachment
                          G33-3: half "am" | "pm" = a ½ day on start_date (half_request.py)
  POST <id>/cancel/       cancel my own request while it is still waiting
  POST <id>/decide/       site manager only: {action: approve|reject, note}
                          cancel and decide take the id of a whole-day request or of a ½ day
"""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.attendance.views import NOT_AN_EMPLOYEE, _my_employee

from . import annual_book, half_request, rules
from .models import HalfDayRequest, LeaveRequest, LeaveSettings
from django.db.models import Sum

from .services import (ACTIVE, LeaveError, annual_balance, annual_check, can_approve_on_phone, create_leave, decide_leave,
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
            extra["half_kinds"] = list(half_request.KIND_OF)                                 # G33-3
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


def find_request(pk, **scope):
    """G33-3: (whole-day request, None) or (None, ½ day) with this id, inside the scope; 404 otherwise."""
    half = half_request.query().filter(pk=pk, **scope).first()
    return (None, half) if half is not None else (get_object_or_404(_qs(), pk=pk, **scope), None)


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


class MyLeaveInputSerializer(LeaveInputSerializer):
    half = serializers.ChoiceField(choices=["", *HalfDayRequest.Part.values], required=False, default="")    # G33-3


def coming_text(me):
    """G36-1: "Mulai 01-01-2027: cuti tahunan bertambah 1 hari setiap akhir bulan." until the rule has started."""
    r = annual_book.coming_rule(me.organization, timezone.localdate())
    return annual_book.rule_text(r) if r else ""


class PreviewInput(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    half = serializers.BooleanField(required=False, default=False)


def preview(employee, params):
    """G36-1: {"days", "before", "after", "problem"} for a cuti tahunan on these dates, or None (dates not usable)."""
    ser = PreviewInput(data=params)
    if not ser.is_valid():
        return None
    start, half = ser.validated_data["start"], ser.validated_data["half"]
    end = start if half else ser.validated_data["end"]
    if end < start or (end - start).days >= rules.MAX_RANGE_DAYS:
        return None
    return annual_check(employee, start, end, half=half)


class MyLeavePreviewView(APIView):
    """G36-1: GET /api/worker/leave/preview/?start=&end=&half=  my sisa cuti with and without this cuti (read only)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = _my_employee(request.user)
        if me is None:
            return Response({"success": False, "message": NOT_AN_EMPLOYEE}, status=status.HTTP_403_FORBIDDEN)
        return Response({"success": True, "preview": preview(me, request.query_params)})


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
        rows = lambda qs: [leave_payload(l) for l in qs]                                     # G33-3: ½ days beside them
        H, half = half_request, half_request.query()
        crew_half = half.filter(employee__mandor=me)
        return Response({
            "success": True,
            "employee": {"id": str(me.id), "full_name": me.full_name},
            "approver": me.mandor.full_name if me.mandor_id else None,
            "annual": annual_balance(me, timezone.localdate()),
            "annual_coming": coming_text(me),                                                # G36-1
            **choices_payload(me.organization, me),
            "requests": H.merged(rows(mine), H.payloads(half.filter(employee=me)[:30]))[:30],
            "is_approver": me.crew.exists(),
            "to_approve": H.merged(rows(crew), H.payloads(crew_half.filter(status=HalfDayRequest.Status.PENDING)),
                                   oldest_first=True),
            "crew_recent": H.merged(rows(recent), H.payloads(
                crew_half.exclude(status=HalfDayRequest.Status.PENDING)[:10]))[:10],
        })

    def post(self, request):
        me = _my_employee(request.user)
        if me is None:
            return Response({"success": False, "message": NOT_AN_EMPLOYEE}, status=status.HTTP_403_FORBIDDEN)
        ser = MyLeaveInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        who = me.mandor.full_name if me.mandor_id else "HR"
        if d["half"]:                                                                        # G33-3
            try:
                x = half_request.ask(employee=me, kind=d["kind"], part=d["half"], d=d["start_date"],
                                     reason=d["reason"], actor=request.user)
            except LeaveError as err:
                return error_response(err)
            return Response({"success": True, "leave": half_request.payload(x),
                             "message": f"Pengajuan ½ hari terkirim. Menunggu persetujuan {who}."},
                            status=status.HTTP_201_CREATED)
        try:
            leave = create_leave(employee=me, kind=d["kind"], special_reason=d["special_reason"], start=d["start_date"],
                                 end=d["end_date"], reason=d["reason"], attachment=d.get("attachment"),
                                 actor=request.user, by_worker=True, check_half=True)              # G33-3
        except LeaveError as err:
            return error_response(err)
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
        leave, half = find_request(pk, employee=me)
        if (half or leave).status != LeaveRequest.Status.PENDING:
            return Response({"success": False, "message": "Hanya pengajuan yang masih menunggu yang bisa dibatalkan. "
                                                          "Hubungi HR untuk membatalkan cuti yang sudah disetujui."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            if half:                                                                         # G33-3
                half = half_request.decide(half, action="cancel", actor=request.user, note="Dibatalkan oleh karyawan")
                return Response({"success": True, "leave": half_request.payload(half)})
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
        leave, half = find_request(pk, organization=me.organization)
        if not can_approve_on_phone(me, half or leave):
            return Response({"success": False, "message": "Anda bukan atasan karyawan ini."}, status=status.HTTP_403_FORBIDDEN)
        ser = DecisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:                                     # G25-5b-1: by_supervisor (sick may go on to HR for the letter)
            if half:                                                                         # G33-3
                half = half_request.decide(half, action=ser.validated_data["action"], actor=request.user,
                                           note=ser.validated_data["note"])
                return Response({"success": True, "leave": half_request.payload(half)})
            leave = decide_leave(leave, by_supervisor=True, action=ser.validated_data["action"], actor=request.user,
                                 note=ser.validated_data["note"])
        except LeaveError as err:
            return error_response(err)
        return Response({"success": True, "leave": leave_payload(_qs().get(pk=leave.pk))})
