# =============================================================================
# === backend/apps/attendance/forgot_tap.py ===
# =============================================================================
"""
G25-5b-2 (5 Des 2026) — lupa finger on the phone (/absen/finger). The rules are in forgot_rules.py.

  Worker (any employee with an atasan):
    GET  /api/worker/forgot/                      his requests + (atasan) his crew's: waiting and recent
    GET  /api/worker/forgot/?brief=1              {"to_decide": n} for the home badge
    POST /api/worker/forgot/                      {date, kind: "in" | "out", time: "HH:MM", reason}
    POST /api/worker/forgot/<id>/withdraw/        take it back while it waits
    GET  /api/worker/forgot/check/?date=&kind=&time=   G27-5: what the asked time means before sending (the same
                                                  rules as the POST): the day's taps, "besok (Jum 6 Nov)", or why not.
                                                  G36-6: no_data = the machine file of that day isn't in yet;
                                                  no_tap = the file is in and there is really no tap
  Atasan (for his own crew):
    POST /api/worker/forgot/<id>/decide/          {decision: "approved" | "rejected", note}
    POST /api/worker/forgot/<id>/cancel/          undo his own approval (a mistake) until HR locks the payroll

Approving adds ONE ClockEvent (source "forgot" = "Lupa finger (disetujui atasan)") at the time asked, on that day,
so every screen and the payroll read it like any tap: the day is complete; a late time stays late. The tap is
checked again when approved (the finger file may have brought it in the meantime). Nothing is deleted except that
one tap when the atasan cancels his approval; the request keeps its status. Every step is audited. HR sees the
taps in the day panel (Sumber) and all requests of the period in Siap gajian?.
"""
import uuid
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit

from . import forgot_rules as F
from .ask_deadline import deadline, open_periods                                   # G35-1
from .coverage import covered_by_worker                                         # G36-6
from .models import AttendanceDay, ClockEvent, ForgotTapRequest
from .review import evaluate
from .team_dl import _is_locked
from .team_views import LOCKED, NOT_ATASAN, _bad, _forbidden, _me_or_403, crew_of

RECENT_DAYS = 40
STATUS_TEXT = dict(ForgotTapRequest.Status.choices)
NAMESPACE = uuid.UUID("6f1c2b0e-5b2a-4f7e-9c51-0a5b2f0d6e11")


def _local(dt):
    return timezone.localtime(dt).replace(tzinfo=None) if dt else None


def day_now(employee, d):
    """(first_in, last_out) the day shows now, local naive; (None, None) without taps."""
    day = (AttendanceDay.objects.filter(employee=employee, date=d).select_related("shift", "employee")
           .prefetch_related("events__site").first())
    if day is None or (not day.events.all() and not day.hr_in and not day.hr_out):
        return None, None
    r = evaluate(day)
    return _local(r.first_in), _local(r.last_out)


def shift_of(employee, d):
    day = AttendanceDay.objects.filter(employee=employee, date=d).select_related("shift").first()
    return (day.shift if day and day.shift_id else None) or employee.default_shift


def tap_at(employee, d, t, kind, first_in=None):
    """The aware datetime of the asked tap. A pulang after midnight is the next calendar day: on a night shift, and
    (G27-5) on any shift when it is earlier than the day's masuk (first_in, local naive)."""
    shift = shift_of(employee, d)
    naive = F.moment(d, t, kind, shift.start_time if shift else None, shift.end_time if shift else None, first_in)
    return timezone.make_aware(naive, timezone.get_current_timezone())


def next_start(employee, d):
    """G27-5: the shift's masuk time, the latest a next-morning pulang may be."""
    shift = shift_of(employee, d)
    return shift.start_time if shift else None


def when(x):
    """G27-5: {"next_day", "tap_day"} of a request whose tap is on the next morning ("Jum 6 Nov")."""
    tap = _local(x.occurred_at)
    nxt = bool(tap and tap.date() > x.date)
    return {"next_day": nxt, "tap_day": F.day_label(tap.date()) if nxt else ""}


def no_data(me, d, first_in, last_out, today):
    """G36-6: the text when a day has no tap only because the machine file isn't in yet, else None. Not for a day to
    come, a day HR decided, or a period that is closed or locked: those have their own answer."""
    if first_in is not None or last_out is not None or d > today or not me.mandor_id:
        return None
    covered = covered_by_worker(me.organization, [me.pk], today)[me.pk]
    if covered is None or d <= covered or today > deadline(me.organization, d):
        return None
    if _is_locked(me.organization, me.pk, d, d) \
            or AttendanceDay.objects.filter(employee=me, date=d).exclude(decision="").exists():
        return None
    return F.no_data_text(covered)


def _emp(e):
    return {"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}


def _row(x, **extra):
    return {"id": str(x.pk), "employee": _emp(x.employee), "date": x.date.isoformat(), "kind": x.kind,
            "kind_label": F.KINDS.get(x.kind, x.kind), "time": f"{x.time:%H:%M}", "reason": x.reason,
            "status": x.status, "status_text": STATUS_TEXT.get(x.status, x.status), "decided_by": x.decided_by_name,
            "decision_note": x.decision_note, **when(x), **extra}


def home(me, brief=False):
    today = timezone.localdate()
    crew = crew_of(me, today)
    ids = [e.pk for e in crew]
    waiting_qs = ForgotTapRequest.objects.filter(organization_id=me.organization_id, employee_id__in=ids,
                                                 status=F.PENDING)
    if brief:
        return {"to_decide": waiting_qs.count() if ids else 0}
    since = today - timedelta(days=RECENT_DAYS)
    mine = [_row(x, can_withdraw=x.status == F.PENDING)
            for x in ForgotTapRequest.objects.filter(employee=me, date__gte=since).select_related("employee")
            .order_by("-date", "-created_at")[:60]]
    waiting, recent = [], []
    if ids:
        for x in waiting_qs.select_related("employee").order_by("date", "created_at")[:100]:
            why = F.decide_problem(x.status, F.APPROVED) or \
                (LOCKED if _is_locked(me.organization, x.employee_id, x.date, x.date) else None)
            waiting.append(_row(x, can_decide=why is None, why=why or ""))
        for x in (ForgotTapRequest.objects.filter(organization_id=me.organization_id, employee_id__in=ids,
                                                  date__gte=since).exclude(status=F.PENDING)
                  .select_related("employee").order_by("-date", "-created_at")[:60]):
            can_cancel = (x.decided_by_id == me.user_id and F.cancel_problem(x.status) is None
                          and not _is_locked(me.organization, x.employee_id, x.date, x.date))
            recent.append(_row(x, can_cancel=can_cancel))
    return {"employee": _emp(me), "atasan": me.mandor.full_name if me.mandor_id else None, "is_atasan": bool(ids),
            "today": today.isoformat(), "ask_open": open_periods(me.organization, today),             # G35-1
            "mine": mine, "team": {"waiting": waiting, "recent": recent},
            "to_decide": len([w for w in waiting if w["can_decide"]]),
            "shift": ({"start": f"{me.default_shift.start_time:%H:%M}", "end": f"{me.default_shift.end_time:%H:%M}"}
                      if me.default_shift_id else None)}                                       # G25-5b-3


def _span(x):
    w = when(x)
    return (f"{F.KINDS[x.kind].lower()} {x.date:%d-%m-%Y} jam {x.time:%H:%M}"
            + (f" (besok, {w['tap_day']})" if w["next_day"] else ""))                            # G27-5


class AskInput(serializers.Serializer):
    date = serializers.DateField()
    kind = serializers.ChoiceField(choices=list(F.KINDS))
    time = serializers.TimeField(input_formats=["%H:%M", "%H:%M:%S"])
    reason = serializers.CharField(max_length=400, allow_blank=True)


class ForgotHomeView(APIView):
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
            return _bad("Periksa isian: tanggal, masuk atau pulang, jam dan alasannya.")
        v = ser.validated_data
        d, kind, reason = v["date"], v["kind"], v["reason"].strip()
        org = me.organization
        today = timezone.localdate()
        first_in, last_out = day_now(me, d)                                  # G27-5: before the time is read
        at = tap_at(me, d, v["time"].replace(second=0, microsecond=0), kind, first_in)
        problem = no_data(me, d, first_in, last_out, today) or F.ask_problem(                     # G36-6
            kind, d, _local(at), _local(timezone.now()), today, bool(me.mandor_id), reason, deadline(org, d))
        if problem:
            return _bad(problem)
        if _is_locked(org, me.pk, d, d):
            return _bad(LOCKED)
        problem = F.day_problem(kind, _local(at), first_in, last_out, next_start(me, d))
        if problem:
            return _bad(problem)
        with transaction.atomic():
            if ForgotTapRequest.objects.select_for_update().filter(employee=me, date=d, kind=kind,
                                                                   status__in=[F.PENDING, F.APPROVED]).exists():
                return _bad(F.duplicate_text(kind))                                          # G27-6b: shared text
            x = ForgotTapRequest.objects.create(organization=org, employee=me, date=d, kind=kind,
                                                time=v["time"].replace(second=0, microsecond=0), occurred_at=at,
                                                reason=reason)
            record_audit(organization=org, actor=request.user, action="attendance.forgot_ask", target=x,
                         summary=f"{me.full_name}: mengajukan lupa finger {_span(x)} ({reason})"[:255],
                         after={"date": d.isoformat(), "kind": kind, "time": f"{x.time:%H:%M}", "reason": reason})
        body = home(me)
        body["message"] = "Pengajuan lupa finger terkirim. Tunggu keputusan atasan Anda."
        return Response(body, status=status.HTTP_201_CREATED)


class ForgotCheckView(APIView):
    """G27-5: GET ?date=YYYY-MM-DD&kind=in|out[&time=HH:MM] -> what that tap would be, before the worker sends it.
    The same rules as the POST (reason and duplicates aside), so the phone never promises what the POST refuses."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        q = request.query_params
        try:
            d = datetime.strptime(q.get("date", ""), "%Y-%m-%d").date()
            t = datetime.strptime(q["time"], "%H:%M").time() if q.get("time") else None
        except (ValueError, KeyError):
            return _bad("Periksa tanggal dan jamnya.")
        kind = q.get("kind", F.OUT)
        if kind not in F.KINDS:
            return _bad("Pilih: lupa absen masuk atau lupa absen pulang.")
        today = timezone.localdate()
        first_in, last_out = day_now(me, d) if d <= today else (None, None)
        out = {"date": d.isoformat(), "first_in": f"{first_in:%H:%M}" if first_in else None,
               "last_out": f"{last_out:%H:%M}" if last_out else None,
               "last_out_day": (F.day_label(last_out.date()) if last_out and last_out.date() > d else ""),
               "next_day": False, "tap_day": "", "problem": None, "no_data": False, "no_tap": False}
        wait = no_data(me, d, first_in, last_out, today)                                       # G36-6: whatever the time
        if wait:
            out["problem"], out["no_data"] = wait, True
            return Response(out)
        if t is None:
            return Response(out)
        at = _local(tap_at(me, d, t, kind, first_in))
        out["next_day"] = at.date() > d
        out["tap_day"] = F.day_label(at.date()) if out["next_day"] else ""
        out["problem"] = (F.ask_problem(kind, d, at, _local(timezone.now()), today, bool(me.mandor_id), None,
                                        deadline(me.organization, d))
                          or (LOCKED if _is_locked(me.organization, me.pk, d, d) else None)
                          or (F.duplicate_text(kind) if ForgotTapRequest.objects.filter(               # G27-6b
                              employee=me, date=d, kind=kind, status__in=[F.PENDING, F.APPROVED]).exists() else None)
                          or F.day_problem(kind, at, first_in, last_out, next_start(me, d)))
        out["no_tap"] = first_in is None and last_out is None and out["problem"] == F.day_problem(kind, at, None, None)
        return Response(out)


class ForgotWithdrawView(APIView):
    """The worker takes back a request his atasan hasn't decided."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        with transaction.atomic():
            x = ForgotTapRequest.objects.select_for_update().filter(pk=pk, employee=me).first()
            if x is None:
                return Response({"success": False, "message": "Pengajuan tidak ditemukan."},
                                status=status.HTTP_404_NOT_FOUND)
            if x.status != F.PENDING:
                return _bad("Pengajuan ini sudah diputuskan atasan. Kalau keliru, beri tahu atasan Anda.")
            x.status = F.CANCELLED
            x.save(update_fields=["status", "updated_at"])
            record_audit(organization=x.organization, actor=request.user, action="attendance.forgot_withdraw",
                         target=x, summary=f"{me.full_name}: membatalkan pengajuan lupa finger {_span(x)}")
        body = home(me)
        body["message"] = "Pengajuan lupa finger dibatalkan."
        return Response(body)


def _crew_request(me, pk, today):
    ids = [e.pk for e in crew_of(me, today)]
    return (ForgotTapRequest.objects.select_for_update().select_related("employee")
            .filter(pk=pk, organization_id=me.organization_id, employee_id__in=ids).first())


class ForgotDecideView(APIView):
    """The atasan approves (the tap is added) or refuses a request of his crew."""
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
            problem = F.decide_problem(x.status, decision)
            if problem:
                return _bad(problem)
            if decision == F.APPROVED:
                if _is_locked(org, emp.pk, x.date, x.date):
                    return _bad(LOCKED)
                first_in, last_out = day_now(emp, x.date)                    # the finger file may have it by now
                problem = F.day_problem(x.kind, _local(x.occurred_at), first_in, last_out, next_start(emp, x.date))
                if problem:
                    return _bad(f"{problem} Tolak pengajuan ini.")
                day, _ = AttendanceDay.objects.get_or_create(
                    employee=emp, date=x.date, defaults={"organization": org, "shift": emp.default_shift})
                now = timezone.now()
                ev = ClockEvent.objects.create(
                    organization=org, day=day, employee=emp, kind=x.kind, source=ClockEvent.Source.FORGOT,
                    occurred_at=x.occurred_at, received_at=now, flags=[],
                    client_id=uuid.uuid5(NAMESPACE, f"forgot|{x.pk}"))
                x.status, x.event, x.decision_note = F.APPROVED, ev, ""
            else:
                x.status, x.decision_note = F.REJECTED, note
            x.decided_by, x.decided_by_name, x.decided_at = request.user, me.full_name, timezone.now()
            x.save(update_fields=["status", "event", "decision_note", "decided_by", "decided_by_name", "decided_at",
                                  "updated_at"])
            word = "disetujui" if decision == F.APPROVED else "ditolak"
            record_audit(organization=org, actor=request.user, action="attendance.forgot_decide", target=x,
                         summary=(f"Lupa finger {emp.full_name} {_span(x)} {word} atasan {me.full_name}" +
                                  (f": {note}" if note and decision != F.APPROVED else ""))[:255],
                         after={"status": x.status, "event": str(x.event_id) if x.event_id else None,
                                "note": x.decision_note})
        body = home(me)
        nxt = when(x)                                                                              # G27-5
        later = f" (besok, {nxt['tap_day']})" if nxt["next_day"] else ""
        body["message"] = (f"Lupa finger {emp.full_name} disetujui: tap {F.KINDS[x.kind].lower()} jam {x.time:%H:%M}"
                           f"{later} ditambahkan." if decision == F.APPROVED else f"Lupa finger {emp.full_name} ditolak.")
        return Response(body)


class ForgotCancelView(APIView):
    """The atasan undoes his own approval (a mistake): the added tap is removed, the request stays "Dibatalkan"."""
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
            problem = F.cancel_problem(x.status)
            if problem:
                return _bad(problem)
            emp = x.employee
            if _is_locked(org, emp.pk, x.date, x.date):
                return _bad(LOCKED)
            gone = None
            if x.event_id:
                gone = x.event_id
                ClockEvent.objects.filter(pk=x.event_id, source=ClockEvent.Source.FORGOT).delete()
            x.status, x.event = F.CANCELLED, None
            x.save(update_fields=["status", "event", "updated_at"])
            record_audit(organization=org, actor=request.user, action="attendance.forgot_cancel", target=x,
                         summary=f"Lupa finger {emp.full_name} {_span(x)} dibatalkan atasan {me.full_name}"[:255],
                         before={"event": str(gone) if gone else None})
        body = home(me)
        body["message"] = f"Lupa finger {emp.full_name} {_span(x)} dibatalkan; tapnya dihapus."
        return Response(body)


def period_rows(org, start, end):
    """For Siap gajian?: every request still pending or approved in the period (HR's overview)."""
    rows = [_row(x, atasan=x.decided_by_name)
            for x in (ForgotTapRequest.objects.filter(organization=org, date__gte=start, date__lte=end,
                                                      status__in=[F.PENDING, F.APPROVED])
                      .select_related("employee").order_by("date", "employee__full_name")[:300])]
    return {"approved": sum(1 for r in rows if r["status"] == F.APPROVED),
            "waiting": sum(1 for r in rows if r["status"] == F.PENDING), "rows": rows}
