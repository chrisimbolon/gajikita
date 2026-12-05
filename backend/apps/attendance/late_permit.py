# =============================================================================
# === backend/apps/attendance/late_permit.py ===
# =============================================================================
"""
G25-5b-3 (5 Des 2026) — izin terlambat on the phone (/absen/terlambat). The rules are in late_permit_rules.py.

  Worker (any employee with an atasan):
    GET  /api/worker/late-permit/                    his requests + (atasan) his crew's: waiting and recent
    GET  /api/worker/late-permit/?brief=1            {"to_decide": n} for the home badge
    POST /api/worker/late-permit/                    {date, until: "HH:MM", reason}
    POST /api/worker/late-permit/<id>/withdraw/      take it back while it waits
  Atasan (for his own crew):
    POST /api/worker/late-permit/<id>/decide/        {decision: "approved" | "rejected", note}
    POST /api/worker/late-permit/<id>/cancel/        undo his own approval (a mistake) while the period is open

Nothing is written on the attendance day: the payroll (payrun.collect_numbers) and Siap gajian? read the approved
permits through approved_map(), so a cancelled permit simply stops counting and a recalculation is always right.
Every step is audited; nothing is deleted.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit

from . import late_permit_rules as P
from .forgot_tap import period_end
from .models import LatePermitRequest
from .team_dl import _is_locked
from .team_views import LOCKED, NOT_ATASAN, _bad, _forbidden, _me_or_403, crew_of

RECENT_DAYS = 40
STATUS_TEXT = dict(LatePermitRequest.Status.choices)


def approved_map(organization_id, start, end, employee_id=None):
    """{(employee_id, date): until} of the approved permits between two dates (the payroll reads this)."""
    qs = LatePermitRequest.objects.filter(organization_id=organization_id, status=P.APPROVED,
                                          date__gte=start, date__lte=end)
    if employee_id is not None:
        qs = qs.filter(employee_id=employee_id)
    return {(e, d): u for e, d, u in qs.values_list("employee_id", "date", "until")}


def _emp(e):
    return {"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}


def _shift(e):
    s = e.default_shift
    return {"name": s.name, "start": f"{s.start_time:%H:%M}", "end": f"{s.end_time:%H:%M}"} if s else None


def _row(x, **extra):
    return {"id": str(x.pk), "employee": _emp(x.employee), "date": x.date.isoformat(), "until": f"{x.until:%H:%M}",
            "reason": x.reason, "status": x.status, "status_text": STATUS_TEXT.get(x.status, x.status),
            "decided_by": x.decided_by_name, "decision_note": x.decision_note, **extra}


def home(me, brief=False):
    today = timezone.localdate()
    ids = [e.pk for e in crew_of(me, today)]
    waiting_qs = LatePermitRequest.objects.filter(organization_id=me.organization_id, employee_id__in=ids,
                                                  status=P.PENDING)
    if brief:
        return {"to_decide": waiting_qs.count() if ids else 0}
    since = today - timedelta(days=RECENT_DAYS)
    mine = [_row(x, can_withdraw=x.status == P.PENDING)
            for x in LatePermitRequest.objects.filter(employee=me, date__gte=since).select_related("employee")
            .order_by("-date", "-created_at")[:60]]
    waiting, recent, ends = [], [], {}
    if ids:
        for x in waiting_qs.select_related("employee").order_by("date", "created_at")[:100]:
            end = ends.setdefault(x.date, period_end(me.organization, x.date))
            why = P.decide_problem(x.status, P.APPROVED, today, end) or \
                (LOCKED if _is_locked(me.organization, x.employee_id, x.date, x.date) else None)
            waiting.append(_row(x, can_decide=why is None, why=why or ""))
        for x in (LatePermitRequest.objects.filter(organization_id=me.organization_id, employee_id__in=ids,
                                                   date__gte=since).exclude(status=P.PENDING)
                  .select_related("employee").order_by("-date", "-created_at")[:60]):
            end = ends.setdefault(x.date, period_end(me.organization, x.date))
            can_cancel = (x.decided_by_id == me.user_id and P.cancel_problem(x.status, today, end) is None
                          and not _is_locked(me.organization, x.employee_id, x.date, x.date))
            recent.append(_row(x, can_cancel=can_cancel))
    return {"employee": _emp(me), "atasan": me.mandor.full_name if me.mandor_id else None, "is_atasan": bool(ids),
            "today": today.isoformat(), "shift": _shift(me), "mine": mine,
            "team": {"waiting": waiting, "recent": recent},
            "to_decide": len([w for w in waiting if w["can_decide"]])}


def _span(x):
    return f"{x.date:%d-%m-%Y} datang paling lambat {x.until:%H:%M}"


class AskInput(serializers.Serializer):
    date = serializers.DateField()
    until = serializers.TimeField(input_formats=["%H:%M", "%H:%M:%S"])
    reason = serializers.CharField(max_length=400, allow_blank=True)


class LatePermitHomeView(APIView):
    """GET the screen; POST = the worker asks."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        return Response(home(me, brief=request.query_params.get("brief") == "1"))

    def post(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        ser = AskInput(data=request.data)
        if not ser.is_valid():
            return _bad("Periksa isian: tanggal, jam datang dan alasannya.")
        v = ser.validated_data
        d, until, reason = v["date"], v["until"].replace(second=0, microsecond=0), v["reason"].strip()
        org = me.organization
        s = me.default_shift
        problem = P.ask_problem(d, until, timezone.localdate(), bool(me.mandor_id), reason,
                                s.start_time if s else None, s.end_time if s else None)
        if problem:
            return _bad(problem)
        if _is_locked(org, me.pk, d, d):
            return _bad(LOCKED)
        with transaction.atomic():
            if LatePermitRequest.objects.select_for_update().filter(employee=me, date=d,
                                                                    status__in=[P.PENDING, P.APPROVED]).exists():
                return _bad("Sudah ada pengajuan izin terlambat untuk tanggal itu.")
            x = LatePermitRequest.objects.create(organization=org, employee=me, date=d, until=until, reason=reason)
            record_audit(organization=org, actor=request.user, action="attendance.late_permit_ask", target=x,
                         summary=f"{me.full_name}: mengajukan izin terlambat {_span(x)} ({reason})"[:255],
                         after={"date": d.isoformat(), "until": f"{until:%H:%M}", "reason": reason})
        body = home(me)
        body["message"] = "Pengajuan izin terlambat terkirim. Tunggu keputusan atasan Anda."
        return Response(body, status=status.HTTP_201_CREATED)


class LatePermitWithdrawView(APIView):
    """The worker takes back a request his atasan hasn't decided."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        with transaction.atomic():
            x = LatePermitRequest.objects.select_for_update().filter(pk=pk, employee=me).first()
            if x is None:
                return Response({"success": False, "message": "Pengajuan tidak ditemukan."},
                                status=status.HTTP_404_NOT_FOUND)
            if x.status != P.PENDING:
                return _bad("Pengajuan ini sudah diputuskan atasan. Kalau keliru, beri tahu atasan Anda.")
            x.status = P.CANCELLED
            x.save(update_fields=["status", "updated_at"])
            record_audit(organization=x.organization, actor=request.user, action="attendance.late_permit_withdraw",
                         target=x, summary=f"{me.full_name}: membatalkan pengajuan izin terlambat {_span(x)}")
        body = home(me)
        body["message"] = "Pengajuan izin terlambat dibatalkan."
        return Response(body)


def _crew_request(me, pk, today):
    ids = [e.pk for e in crew_of(me, today)]
    return (LatePermitRequest.objects.select_for_update().select_related("employee")
            .filter(pk=pk, organization_id=me.organization_id, employee_id__in=ids).first())


class LatePermitDecideView(APIView):
    """The atasan approves or refuses a request of his crew."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        if not crew_of(me, today):
            return _forbidden(NOT_ATASAN)
        decision = str(request.data.get("decision") or "")
        note = str(request.data.get("note") or "").strip()[:200]
        org = me.organization
        with transaction.atomic():
            x = _crew_request(me, pk, today)
            if x is None:
                return Response({"success": False, "message": "Pengajuan tidak ditemukan (bukan tim Anda)."},
                                status=status.HTTP_404_NOT_FOUND)
            emp = x.employee
            problem = P.decide_problem(x.status, decision, today, period_end(org, x.date))
            if problem:
                return _bad(problem)
            if decision == P.APPROVED and _is_locked(org, emp.pk, x.date, x.date):
                return _bad(LOCKED)
            x.status = P.APPROVED if decision == P.APPROVED else P.REJECTED
            x.decision_note = "" if decision == P.APPROVED else note
            x.decided_by, x.decided_by_name, x.decided_at = request.user, me.full_name, timezone.now()
            x.save(update_fields=["status", "decision_note", "decided_by", "decided_by_name", "decided_at",
                                  "updated_at"])
            word = "disetujui" if decision == P.APPROVED else "ditolak"
            record_audit(organization=org, actor=request.user, action="attendance.late_permit_decide", target=x,
                         summary=(f"Izin terlambat {emp.full_name} {_span(x)} {word} atasan {me.full_name}" +
                                  (f": {note}" if note and decision != P.APPROVED else ""))[:255],
                         after={"status": x.status, "note": x.decision_note})
        body = home(me)
        body["message"] = (f"Izin terlambat {emp.full_name} disetujui (datang paling lambat {x.until:%H:%M})."
                           if decision == P.APPROVED else f"Izin terlambat {emp.full_name} ditolak.")
        return Response(body)


class LatePermitCancelView(APIView):
    """The atasan undoes his own approval (a mistake); the request stays as "Dibatalkan"."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        org = me.organization
        with transaction.atomic():
            x = _crew_request(me, pk, today)
            if x is None or x.decided_by_id != request.user.id:
                return Response({"success": False, "message": "Pengajuan tidak ditemukan."},
                                status=status.HTTP_404_NOT_FOUND)
            problem = P.cancel_problem(x.status, today, period_end(org, x.date))
            if problem:
                return _bad(problem)
            emp = x.employee
            if _is_locked(org, emp.pk, x.date, x.date):
                return _bad(LOCKED)
            x.status = P.CANCELLED
            x.save(update_fields=["status", "updated_at"])
            record_audit(organization=org, actor=request.user, action="attendance.late_permit_cancel", target=x,
                         summary=f"Izin terlambat {emp.full_name} {_span(x)} dibatalkan atasan {me.full_name}"[:255])
        body = home(me)
        body["message"] = f"Izin terlambat {emp.full_name} {_span(x)} dibatalkan."
        return Response(body)


def period_rows(org, start, end):
    """For Siap gajian?: every permit still pending or approved in the period."""
    rows = [_row(x, atasan=x.decided_by_name)
            for x in (LatePermitRequest.objects.filter(organization=org, date__gte=start, date__lte=end,
                                                       status__in=[P.PENDING, P.APPROVED])
                      .select_related("employee").order_by("date", "employee__full_name")[:300])]
    return {"approved": sum(1 for r in rows if r["status"] == P.APPROVED),
            "waiting": sum(1 for r in rows if r["status"] == P.PENDING), "rows": rows}
