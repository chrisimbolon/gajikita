# =============================================================================
# === backend/apps/attendance/my_days.py ===
# =============================================================================
"""
G27-6 (6 Des 2026) — "Hari saya": the worker sees his own pay period on the phone right after login, the same codes HR
sees in Rekap Absensi, and fixes a missing tap from the day itself.

  GET /api/worker/my-days/?month=YYYY-MM   the pay period ending in that month; without month, the one holding today

  * Every code comes from payroll.payrun.collect_numbers(), the loop the Rekap and the payroll count with, so the
    worker, HR and the slip never tell different stories.
  * NO RUPIAH. Statuses, times and hours only (lembur in the hours the payroll counts, G27-3). The money stays on
    the slip.
  * The machine file comes late (HR imports it): a day after what the last file covers, which would read as
    A / TP / TM only because the file isn't in yet, is "Belum ada data mesin" (grey), never red. Covered = before the
    day the last file was imported AND not after the last day that file has taps for.
    G27-6b: a day HR has already corrected (Ubah jam) or decided is known, so it is never grey.
  * A TP / TM day offers "Ajukan lupa finger" (date and masuk / pulang filled in) only while the lupa finger rules
    allow it: an unlocked period whose last day for asking has not passed (G35-1, the company's own number of days), a
    day already past, an atasan to send it to, and no request for it already waiting or approved. A closed period is
    read-only.
  * G36-2: a T / PC / TP / TM / A day may have been tugas luar: the day itself offers "Ajukan tugas luar" on the same
    terms, and shows what the atasan answered.
"""
from datetime import date as Date, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .ask_deadline import deadline                                                          # G36-2
from .models import AttendanceDay, ClockEvent, DutyRequest, ForgotTapRequest
from .rekap_codes import LEGEND

MON = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
DOW = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
BACK_PERIODS = 12                                  # how far back the arrows go
GREY_CODES = {"A", "TP", "TM", ""}                 # what a late machine file can make look wrong
PRESENT_CODES = {"H", "T", "PC", "LK", "DL"}
FIX = {"TP": "out", "TM": "in"}
DUTY_CODES = {"T", "PC", "TP", "TM", "A"}          # G36-2: days that tugas luar could explain
OPEN = ("pending", "approved")
NO_DATA = "Belum ada data mesin"
WORKER_WORDS = {"DL": "Tugas luar / tidak wajib absen (dihitung hadir)"}            # G33-5


def legend():
    """G33-5: what every code on the worker's calendar means: HR's Rekap list, plus "?" (no machine data yet)."""
    return [{"code": c, "label": WORKER_WORDS.get(c, label)} for c, label in LEGEND] + [{"code": "?", "label": NO_DATA}]


def period_label(start, end):
    if start.year == end.year:
        return f"{start.day} {MON[start.month - 1]} – {end.day} {MON[end.month - 1]} {end.year}"
    return f"{start.day} {MON[start.month - 1]} {start.year} – {end.day} {MON[end.month - 1]} {end.year}"


def covered_until(last_import, last_tap_day):
    """The last day the machine data can be trusted for: before the import day, and not past the file's last day.
    None = no machine file ever (taps come from the phone only): nothing is grey."""
    if last_import is None:
        return None
    limit = last_import - timedelta(days=1)
    return min(limit, last_tap_day) if last_tap_day else limit


def shape_days(cells, today, covered, can_fix, requests, counted, hr_days=frozenset()):
    """Rekap cells (rekap_codes.day_cell) -> the worker's days. Pure.
    requests: {(date, kind): {"status", "time", "next_day"}} of lupa finger; counted: minutes -> counted minutes;
    hr_days (G27-6b): dates HR corrected or decided, never grey."""
    out = []
    for c in cells:
        d = Date.fromisoformat(c["d"])
        code, label = c["c"], c["l"]
        no_data = (covered is not None and d > covered and d < today and code in GREY_CODES
                   and d not in hr_days)
        if no_data:
            code, label = "?", NO_DATA
        if d >= today and code in GREY_CODES:                  # today and later: not judged yet
            code, label = "", ("Hari ini" if d == today else "")
        fi, lo = c.get("fi"), c.get("lo")
        kind = FIX.get(code)
        req = requests.get((d, kind)) if kind else None
        out.append({
            "date": d.isoformat(), "dow": DOW[d.weekday()], "day": d.day, "code": code, "label": label,
            "in": f"{fi:%H:%M}" if fi else None, "out": f"{lo:%H:%M}" if lo else None,
            "out_next_day": bool(lo and lo.date() > d),
            "late_minutes": c.get("late") or 0,
            "overtime": counted(c.get("ot") or 0), "overtime_waiting": counted(c.get("otp") or 0),
            "today": d == today, "future": d > today, "no_data": no_data,
            "forgot": req,
            "fix": kind if (kind and can_fix and d < today and not req) else None,
        })
    return out


def add_duty(days, duties, can_ask):
    """G36-2: tugas luar on each day. duties: [(start, end, {"status", "status_text", "task"})], the newest last.
    "duty" = the latest answer for that day; "ask_duty" = the button. Pure."""
    for x in days:
        d = Date.fromisoformat(x["date"])
        x["duty"] = next((info for start, end, info in reversed(duties) if start <= d <= end), None)
        x["ask_duty"] = bool(can_ask and x["code"] in DUTY_CODES and not x["future"]
                             and (x["duty"] is None or x["duty"]["status"] not in OPEN)
                             and (x["forgot"] is None or x["forgot"]["status"] not in OPEN))
    return days


def summary(days, annual_left):
    return {
        "present": sum(1 for x in days if x["code"] in PRESENT_CODES),
        "late": sum(1 for x in days if x["code"] == "T"),
        "to_fix": sum(1 for x in days if x["code"] in FIX and (not x["forgot"] or x["forgot"]["status"] == "rejected")),
        "waiting": sum(1 for x in days if x["forgot"] and x["forgot"]["status"] == "pending"),
        "overtime": sum(x["overtime"] for x in days),
        "overtime_waiting": sum(x["overtime_waiting"] for x in days),
        "annual_left": annual_left,
    }


def _local(dt):
    return timezone.localtime(dt) if dt else None


def build(me, month=None):
    from apps.leave.services import annual_balance
    from apps.payroll.models import PayrollSettings
    from apps.payroll.payrun import _days_by_employee, _leaves_by_employee, collect_numbers

    from .rekap import _shift_month, period_of
    from .ringkasan import counted
    from .team_verify import _locked_ranges

    org = me.organization
    today = timezone.localdate()
    y, mo, start, end = period_of(org, month)
    current = period_of(org, None)
    if end > current[3]:                                                   # never a period still to come
        y, mo, start, end = current
    cfg = PayrollSettings.for_org(org)
    cells = []
    collect_numbers(me, start, end, cfg, _days_by_employee(org, start, end, [me.id]).get(me.id, {}),
                    _leaves_by_employee(org, start, end, [me.id]).get(me.id, {}), timezone.now(), cells=cells)
    cells = [{**c, "fi": _local(c["fi"]), "lo": _local(c["lo"])} for c in cells]

    machine = ClockEvent.objects.filter(organization=org, source=ClockEvent.Source.FINGERPRINT)
    last = machine.order_by("-received_at").values_list("received_at", flat=True).first()
    last_day = machine.order_by("-day__date").values_list("day__date", flat=True).first()
    covered = covered_until(_local(last).date() if last else None, last_day)

    locked = bool(_locked_ranges(org, start, end))
    is_open = today <= deadline(org, end) and not locked                  # G36-2: was end >= today, G35-1's days forgotten
    can_fix = is_open and bool(me.mandor_id)
    status_text = dict(ForgotTapRequest.Status.choices)
    requests = {}                                                         # the latest lupa finger per (date, kind)
    for x in ForgotTapRequest.objects.filter(employee=me, date__gte=start, date__lte=end,
                                             status__in=OPEN + ("rejected",)).order_by("created_at"):
        tap = _local(x.occurred_at)
        requests[(x.date, x.kind)] = {"status": x.status, "status_text": status_text[x.status],
                                      "time": f"{x.time:%H:%M}", "next_day": bool(tap and tap.date() > x.date)}
    hr_days = set(AttendanceDay.objects.filter(employee=me, date__gte=start, date__lte=end)               # G27-6b
                  .filter(Q(hr_in__isnull=False) | Q(hr_out__isnull=False) | ~Q(decision=""))
                  .values_list("date", flat=True))
    days = shape_days(cells, today, covered, can_fix, {k: v for k, v in requests.items() if v["status"] in OPEN},
                      lambda m: counted(m, cfg), hr_days)
    for x in days:                                                        # a refused request: say so, offer again
        k = (Date.fromisoformat(x["date"]), FIX.get(x["code"]))
        if x["forgot"] is None and k in requests:
            x["forgot"] = requests[k]
    duty_text = dict(DutyRequest.Status.choices)                          # G36-2
    add_duty(days, [(r.start, r.end, {"status": r.status, "status_text": duty_text[r.status], "task": r.task})
                    for r in DutyRequest.objects.filter(employee=me, start__lte=end, end__gte=start)
                    .exclude(status=DutyRequest.Status.CANCELLED).order_by("created_at")], can_fix)

    try:
        annual_left = annual_balance(me, min(today, end))["left"]
    except Exception:                                                     # a balance problem never hides the days
        annual_left = None

    prev_y, prev_m = _shift_month(y, mo, -1)
    next_y, next_m = _shift_month(y, mo, 1)
    first_allowed = _shift_month(current[0], current[1], -BACK_PERIODS)
    return {
        "period": {
            "month": f"{y}-{mo:02d}", "start": start.isoformat(), "end": end.isoformat(),
            "label": period_label(start, end), "current": start <= today <= end,
            "day_no": (today - start).days + 1 if start <= today <= end else None, "days": (end - start).days + 1,
            "open": is_open, "locked": locked,
            "prev": (f"{prev_y}-{prev_m:02d}" if (prev_y, prev_m) >= first_allowed and me.join_date <= start else None),
            "next": f"{next_y}-{next_m:02d}" if end < current[3] else None,
        },
        "machine": {"last_import": _local(last).isoformat() if last else None,
                    "covered_until": covered.isoformat() if covered else None},
        "atasan": me.mandor.full_name if me.mandor_id else None,
        "can_fix": can_fix,
        "days": days,
        "legend": legend(),                                                # G33-5
        "summary": summary(days, annual_left),
    }


class MyDaysView(APIView):
    """G27-6: GET ?month=YYYY-MM -> my days of that pay period (codes, times, hours; never rupiah)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .team_views import _me_or_403
        me, refused = _me_or_403(request)
        if refused:
            return refused
        return Response(build(me, request.query_params.get("month")))
