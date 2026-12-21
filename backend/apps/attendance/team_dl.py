# =============================================================================
# === backend/apps/attendance/team_dl.py ===
# =============================================================================
"""
Tugas luar (DL) on the phone.
G25-3 (1 Des 2026) had the atasan create it. G25-3b (1 Des malam, Anthony's WA answers): the WORKER asks, his atasan
only approves; final with the atasan, HR approves nothing; a DL day counts as a normal working day with no lembur.

  Worker (any employee with an atasan):
    POST /api/worker/overtime/dl/                      {start_date, end_date, task}   ask (until ask_deadline.deadline)
    POST /api/worker/overtime/dl/<id>/withdraw/        take it back while it waits
  Atasan (for his own crew):
    POST /api/worker/overtime/dl/<id>/decide/          {decision: "approved" | "rejected", note}
    POST /api/worker/overtime/dl/<id>/cancel/          undo his approval (a mistake), until HR locks
  GET /api/worker/overtime/ carries "my_dl" (the worker's requests) and team.dl {waiting, recent} (the atasan's).

Approving creates, per date, exactly HR's "Tandai tugas luar" (G17-3): a one-day "tidak wajib absen" with the reason
"Tugas luar: <tugas>", created_by = the atasan's phone login. So it is paid as before: a full working day, no late /
early fine, no ½ day, no lembur or uang makan from the taps, and the atasan's Verifikasi lembur shows the day as DL
(no lembur). Days already covered by a period are skipped, never doubled. A locked payroll refuses. Every step is
audited; the exemptions carry a batch id so HR's "Urungkan" works, and HR can delete a day on the employee.
Nothing is ever deleted: withdrawn / rejected / cancelled requests keep their status.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.core.models import AuditEntry

from . import supervisor as V
from .ask_deadline import deadline                                                  # G35-1
from .models import AttendanceDay, AttendanceExemption, DutyRequest
from .review_overtime import new_batch
from .team_verify import _locked_ranges
from .team_views import LOCKED, NOT_ATASAN, _bad, _forbidden, _me_or_403, crew_of, home

RECENT_DAYS = 35
STATUS_TEXT = dict(DutyRequest.Status.choices)


def _emp(e):
    return {"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}


def _dates(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _span(x):
    return f"{x.start:%d-%m-%Y}" + (f" s/d {x.end:%d-%m-%Y}" if x.end != x.start else "")


def _is_locked(org, employee_id, start, end):
    return bool(_locked_ranges(org, start, end)) or AttendanceDay.objects.filter(
        organization=org, employee_id=employee_id, date__gte=start, date__lte=end, is_locked=True).exists()


def _row(x, **extra):
    return {"id": str(x.pk), "employee": _emp(x.employee), "start": x.start.isoformat(), "end": x.end.isoformat(),
            "task": x.task, "status": x.status, "status_text": STATUS_TEXT.get(x.status, x.status),
            "decided_by": x.decided_by_name, "decision_note": x.decision_note, **extra}


def my_dl_rows(me, today):
    """The worker's own requests: from RECENT_DAYS back, newest first."""
    xs = (DutyRequest.objects.filter(employee=me, end__gte=today - timedelta(days=RECENT_DAYS))
          .select_related("employee").order_by("-start", "-created_at")[:60])
    return [_row(x, can_withdraw=x.status == DutyRequest.Status.PENDING) for x in xs]


def team_dl(me, org, crew, today):
    """The atasan's view: requests of his crew waiting for him, and the recent decided ones."""
    ids = [e.pk for e in crew]
    if not ids:
        return {"waiting": [], "recent": []}
    waiting = []
    for x in (DutyRequest.objects.filter(organization=org, employee_id__in=ids, status=DutyRequest.Status.PENDING)
              .select_related("employee").order_by("start", "created_at")[:100]):
        why = V.dl_decide_problem(x.status, V.DL_ASK_APPROVED) or \
            (LOCKED if _is_locked(org, x.employee_id, x.start, x.end) else None)
        waiting.append(_row(x, can_decide=why is None, why=why or ""))
    recent = []
    for x in (DutyRequest.objects.filter(organization=org, employee_id__in=ids, end__gte=today - timedelta(days=RECENT_DAYS))
              .exclude(status=DutyRequest.Status.PENDING).select_related("employee")
              .order_by("-start", "-created_at")[:60]):
        can_cancel = (x.status == DutyRequest.Status.APPROVED and x.decided_by_id == me.user_id
                      and not _is_locked(org, x.employee_id, x.start, x.end))
        recent.append(_row(x, can_cancel=can_cancel))
    return {"waiting": waiting, "recent": recent}


def period_rows(org, start, end):
    """G36-8 (21 Des 2026): for Siap gajian?'s "Pengajuan dari HP karyawan": every tugas luar asked from the phone that is
    waiting or approved and touches the period, like lupa finger and izin terlambat. `days` = its days inside the period
    (HR thinks in days; one request can hold several). Tugas luar HR marked itself is not a phone request: not here."""
    rows = []
    for x in (DutyRequest.objects.filter(organization=org, start__lte=end, end__gte=start,
                                         status__in=[DutyRequest.Status.PENDING, DutyRequest.Status.APPROVED])
              .select_related("employee").order_by("start", "employee__full_name", "created_at")[:300]):
        rows.append(_row(x, atasan=x.decided_by_name, days=(min(x.end, end) - max(x.start, start)).days + 1))
    approved = [r for r in rows if r["status"] == DutyRequest.Status.APPROVED]
    waiting = [r for r in rows if r["status"] == DutyRequest.Status.PENDING]
    return {"approved": len(approved), "waiting": len(waiting),
            "approved_days": sum(r["days"] for r in approved), "waiting_days": sum(r["days"] for r in waiting),
            "rows": rows}


def waiting_count(org, crew):
    ids = [e.pk for e in crew]
    if not ids:
        return 0
    return DutyRequest.objects.filter(organization=org, employee_id__in=ids, status=DutyRequest.Status.PENDING).count()


# ── the worker ──────────────────────────────────────────────────────────────────────────────────────────────────
class AskInput(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    task = serializers.CharField(max_length=300, allow_blank=True)


class DLAskView(APIView):
    """The worker asks for tugas luar; it waits for his atasan."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        ser = AskInput(data=request.data)
        if not ser.is_valid():
            return _bad("Periksa isian: tanggal dan tugasnya.")
        d = ser.validated_data
        start = d["start_date"]
        end = d.get("end_date") or start
        problem = V.dl_ask_problem(start, end, today, bool(me.mandor_id), d["task"],
                                   until=deadline(me.organization, start))                 # G35-1
        if problem:
            return _bad(problem)
        org = me.organization
        if _is_locked(org, me.pk, start, end):
            return _bad(LOCKED)
        with transaction.atomic():
            if DutyRequest.objects.select_for_update().filter(
                    employee=me, status__in=[DutyRequest.Status.PENDING, DutyRequest.Status.APPROVED],
                    start__lte=end, end__gte=start).exists():
                return _bad("Sudah ada pengajuan tugas luar Anda untuk tanggal itu.")
            x = DutyRequest.objects.create(organization=org, employee=me, start=start, end=end, task=d["task"].strip())
            record_audit(organization=org, actor=request.user, action="attendance.dl_ask", target=x,
                         summary=f"{me.full_name}: mengajukan tugas luar {_span(x)} ({x.task})",
                         after={"start": start.isoformat(), "end": end.isoformat(), "task": x.task})
        body = home(me)
        body["message"] = "Pengajuan tugas luar terkirim. Tunggu keputusan atasan Anda."
        return Response(body, status=status.HTTP_201_CREATED)


class DLWithdrawView(APIView):
    """The worker takes back a request his atasan hasn't decided."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        with transaction.atomic():
            x = get_object_or_404(DutyRequest.objects.select_for_update(), pk=pk, employee=me)
            if x.status != DutyRequest.Status.PENDING:
                return _bad("Pengajuan ini sudah diputuskan atasan. Kalau batal, beri tahu atasan Anda.")
            x.status = DutyRequest.Status.CANCELLED
            x.save(update_fields=["status", "updated_at"])
            record_audit(organization=x.organization, actor=request.user, action="attendance.dl_withdraw", target=x,
                         summary=f"{me.full_name}: membatalkan pengajuan tugas luar {_span(x)}")
        body = home(me)
        body["message"] = "Pengajuan tugas luar dibatalkan."
        return Response(body)


# ── the atasan ──────────────────────────────────────────────────────────────────────────────────────────────────
def _crew_request(me, pk, today):
    """A request of my crew, locked for the change, or None."""
    crew_ids = [e.pk for e in crew_of(me, today)]
    return (DutyRequest.objects.select_for_update().filter(pk=pk, organization_id=me.organization_id,
                                                          employee_id__in=crew_ids).first())


class DLDecideView(APIView):
    """The atasan approves (final) or refuses a request of his crew."""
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
            problem = V.dl_decide_problem(x.status, decision)
            if problem:
                return _bad(problem)
            now = timezone.now()
            made = []
            if decision == V.DL_ASK_APPROVED:
                if _is_locked(org, emp.pk, x.start, x.end):
                    return _bad(LOCKED)
                reason = f"{V.DL_PREFIX}{x.task}"[:200]
                batch, audits = new_batch(), []
                periods = list(AttendanceExemption.objects.select_for_update().filter(employee=emp, start__lte=x.end)
                               .filter(Q(end__isnull=True) | Q(end__gte=x.start)).values_list("start", "end"))
                for day in _dates(x.start, x.end):
                    if any(s <= day and (e is None or day <= e) for s, e in periods):
                        continue
                    ex = AttendanceExemption.objects.create(organization=org, employee=emp, start=day, end=day,
                                                            reason=reason, created_by=request.user)
                    made.append(str(ex.pk))
                    audits.append(AuditEntry(
                        organization=org, actor=request.user, action="attendance.exemption_create",
                        target_type=emp._meta.label_lower, target_id=str(emp.pk),
                        summary=f"{emp.full_name}: tugas luar {day:%d-%m-%Y} ({x.task}), disetujui atasan "
                                f"{me.full_name}"[:255],
                        data={"exemption": str(ex.pk), "start": day.isoformat(), "end": day.isoformat(),
                              "reason": reason, "batch": batch, "atasan": me.full_name, "source": "atasan",
                              "request": str(x.pk)}))
                AuditEntry.objects.bulk_create(audits, batch_size=500)
                x.status, x.exemptions, x.decision_note = DutyRequest.Status.APPROVED, made, ""
            else:
                x.status, x.decision_note = DutyRequest.Status.REJECTED, note
            x.decided_by, x.decided_by_name, x.decided_at = request.user, me.full_name, now
            x.save(update_fields=["status", "exemptions", "decision_note", "decided_by", "decided_by_name",
                                  "decided_at", "updated_at"])
            word = "disetujui" if decision == V.DL_ASK_APPROVED else "ditolak"
            record_audit(organization=org, actor=request.user, action="attendance.dl_decide", target=x,
                         summary=f"Tugas luar {emp.full_name} {_span(x)} {word} atasan {me.full_name}" +
                                 (f": {note}" if note and decision != V.DL_ASK_APPROVED else ""),
                         after={"status": x.status, "days": len(made), "note": x.decision_note})
        body = home(me)
        if decision == V.DL_ASK_APPROVED:
            skipped = (x.end - x.start).days + 1 - len(made)
            body["message"] = f"Tugas luar {emp.full_name} disetujui ({len(made)} hari)." + \
                              (f" {skipped} hari sudah tugas luar / tidak wajib absen, dilewati." if skipped else "")
        else:
            body["message"] = f"Tugas luar {emp.full_name} ditolak."
        return Response(body)


class DLCancelView(APIView):
    """The atasan undoes his own approval (a mistake): its DL days are removed, the request stays as "Dibatalkan"."""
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
            if x.status != DutyRequest.Status.APPROVED:
                return _bad("Hanya tugas luar yang sudah disetujui yang bisa dibatalkan.")
            emp = x.employee
            if _is_locked(org, emp.pk, x.start, x.end):
                return _bad(LOCKED)
            gone = list(AttendanceExemption.objects.filter(organization=org, employee=emp, pk__in=x.exemptions or [])
                        .values_list("pk", "start", "reason"))
            AttendanceExemption.objects.filter(pk__in=[g[0] for g in gone]).delete()
            AuditEntry.objects.bulk_create([AuditEntry(
                organization=org, actor=request.user, action="attendance.exemption_delete",
                target_type=emp._meta.label_lower, target_id=str(emp.pk),
                summary=f"{emp.full_name}: tugas luar {day:%d-%m-%Y} dibatalkan atasan {me.full_name}"[:255],
                data={"before": {"exemption": str(pk_), "start": day.isoformat(), "end": day.isoformat(),
                                 "reason": reason}, "atasan": me.full_name, "source": "atasan", "request": str(x.pk)})
                for pk_, day, reason in gone])
            x.status = DutyRequest.Status.CANCELLED
            x.save(update_fields=["status", "updated_at"])
            record_audit(organization=org, actor=request.user, action="attendance.dl_cancel", target=x,
                         summary=f"Tugas luar {emp.full_name} {_span(x)} dibatalkan atasan {me.full_name}")
        body = home(me)
        body["message"] = f"Tugas luar {emp.full_name} {_span(x)} dibatalkan."
        return Response(body)
