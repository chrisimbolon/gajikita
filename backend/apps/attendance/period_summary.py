# =============================================================================
# === backend/apps/attendance/period_summary.py ===
# =============================================================================
"""
G55 (2 Jan 2027) — Ringkasan per pay period, for a company whose taps come by file.

Why (Chris, 2 Jan, on seegaji.com): one week into the period, before any file, Ringkasan said "Tidak hadir 22",
"Semua beres" and "Rp 0". None of it was known. And after a whole month is imported at once, "7 hari terakhir" showed
only its last week. "Today" is right for taps that arrive live (a phone); a file is about a period.

Where the taps come from decides the screen (source()); nobody has to set anything:
  phone   taps from the phone / kiosk only (or hours HR types in): today's Ringkasan, unchanged
  file    a finger machine: the pay period(s)
  mixed   both: the pay period(s), and "hari ini" for the people who tap on the phone
  none    nothing ever tapped: the pay period, which then says that nothing has come in

  GET /api/hr/summary/           carries "attendance" (below): light, so the page shows at once
  GET /api/hr/summary/period/    ?month=YYYY-MM: one period's counts. Read only. No names, no rupiah.

Every count comes from Perlu Tinjau (checklist.build) and from the payroll's own day-by-day decisions, so a number here
is the number on the page it opens. Nothing here changes an attendance day or a payroll.
"""
from datetime import timedelta

from django.db.models import Max
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.money import NoMoneyForStaff
from apps.organizations.permissions import IsCompanyStaffRead

from .coverage import covered_by_worker, not_judged, span_text
from .models import AttendanceDay, AttendanceSettings, ClockEvent
from .rekap import _shift_month, period_of

RECENT = 45                                     # days: taps older than this don't say how people tap today
PHONE = (ClockEvent.Source.APP, ClockEvent.Source.KIOSK)


# ── where the taps come from ──

def phone_people(org, today):
    """{employee id}: the people whose latest tap in the last RECENT days came from a phone (or kiosk)."""
    last = {}
    for emp, src, at in (ClockEvent.objects.filter(organization=org, day__date__gte=today - timedelta(days=RECENT),
                                                   source__in=[*PHONE, ClockEvent.Source.FINGERPRINT])
                         .order_by().values_list("employee_id", "source").annotate(at=Max("occurred_at"))):
        if emp not in last or at > last[emp][0]:
            last[emp] = (at, src)
    return {e for e, (_, src) in last.items() if src in PHONE}


def source(org, today):
    """("phone" | "file" | "mixed" | "none", phone people). See the module text."""
    taps = ClockEvent.objects.filter(organization=org).order_by()
    machine = taps.filter(source=ClockEvent.Source.FINGERPRINT).aggregate(m=Max("day__date"))["m"]
    live = phone_people(org, today) if AttendanceSettings.for_org(org).phone_clock else set()
    if live:
        return ("mixed", live) if machine and (today - machine).days <= RECENT else ("phone", live)
    if machine:
        return "file", live
    by_hand = AttendanceDay.objects.filter(organization=org, hr_in__isnull=False).exists()       # HR types the hours
    was_phone = AttendanceSettings.for_org(org).phone_clock and taps.filter(source__in=PHONE).exists()
    return "phone" if was_phone or by_hand else "none", live


# ── which periods ──

def _has_data(org, start, end):
    return (ClockEvent.objects.filter(organization=org, day__date__gte=start, day__date__lte=end).exists()
            or AttendanceDay.objects.filter(organization=org, date__gte=start, date__lte=end, hr_in__isnull=False).exists())


def _run(org, end):
    from apps.payroll.models import PayRun
    run = PayRun.objects.filter(organization=org, period_end__year=end.year, period_end__month=end.month).first()
    return {"id": str(run.pk), "name": run.name, "locked": run.is_locked} if run else None


def _card(org, month, today):
    from apps.payroll.payrun import MONTHS
    y, m, start, end = period_of(org, month)
    return {"month": f"{y}-{m:02d}", "label": f"{MONTHS[m - 1]} {y}", "month_name": MONTHS[m - 1],
            "start": start.isoformat(), "end": end.isoformat(), "dates": span_text(start, end),
            "days": (end - start).days + 1, "day_no": max(0, min((today - start).days, (end - start).days) + 1),
            "over": today > end, "has_data": _has_data(org, start, end), "run": _run(org, end)}


def overview(org, today):
    """What /api/hr/summary/ carries: the source, how far the machine data goes, and the periods to show. First the
    previous period while its payroll isn't locked (it is paid first), then the one holding today."""
    mode, live = source(org, today)
    if mode == "phone":
        return {"mode": mode, "phone_people": len(live), "last_data": None, "last_data_text": "", "periods": [],
                "old_drafts": []}, live
    last = (ClockEvent.objects.filter(organization=org, source=ClockEvent.Source.FINGERPRINT)
            .aggregate(m=Max("day__date"))["m"])
    y, m, start, _ = period_of(org)
    now = _card(org, f"{y}-{m:02d}", today)
    py, pm = _shift_month(y, m, -1)
    before = _card(org, f"{py}-{pm:02d}", today)
    begun = before["run"] or before["has_data"] or ClockEvent.objects.filter(organization=org, day__date__lt=start).exists()
    periods = [before, now] if begun and not (before["run"] and before["run"]["locked"]) else [now]
    return {"mode": mode, "phone_people": len(live), "last_data": last.isoformat() if last else None,
            "last_data_text": span_text(last, last) if last else "", "periods": periods,
            "old_drafts": _old_drafts(org, periods)}, live


def _old_drafts(org, periods):
    """G55-2: payrolls older than the periods shown that nobody locked, newest first. A Draft still
    moves when something of its period changes, and the yearly PPh 21 reads it. Names and ids only, no rupiah."""
    from apps.payroll.models import PayRun
    shown = [p["run"]["id"] for p in periods if p["run"]]
    runs = (PayRun.objects.filter(organization=org, period_end__lt=periods[0]["start"])
            .exclude(status=PayRun.Status.LOCKED).exclude(pk__in=shown).order_by("-period_start"))
    return [{"id": str(r.pk), "name": r.name} for r in runs]


# ── one period's counts ──

def _line(key, count, people=None, note=""):
    return {"key": key, "count": count, "people": people, "note": note}


def _open_days(org, traced, today):
    """The days nobody can judge because the machine file isn't in (the payroll's own warning, coverage.gap)."""
    covered = covered_by_worker(org, [emp.id for emp, _, _ in traced], today)
    dates, people = set(), 0
    for emp, _, trace in traced:
        mine = {t["date"] for t in trace if not_judged(t, covered.get(emp.id), today)}
        dates |= mine
        people += bool(mine)
    return dates, people, covered


def absences(traced, today, until, covered):
    """(days, people) of Log kehadiran → UL / Mangkir (the payroll's own decision), on the days the data reaches."""
    days = people = 0
    for emp, _, trace in traced:
        n = sum(1 for t in trace if (t["absent"] or t["unpaid_leave"]) and t["date"] <= until
                and not not_judged(t, covered.get(emp.id), today))
        days += n
        people += bool(n)
    return days, people


def state_of(card, incomplete, waiting):
    if card["run"] and card["run"]["locked"]:
        return "locked"
    if not card["has_data"]:
        return "empty"
    if card["over"] and incomplete:
        return "incomplete"
    if waiting:
        return "decide"
    return "ready" if card["over"] else "running"


def detail(org, month=None, now=None):
    from datetime import date as Date
    from . import checklist
    now = now or timezone.now()
    today = timezone.localdate(now)
    card = _card(org, month, today)
    if not card["has_data"] or (card["run"] and card["run"]["locked"]):
        return {**card, "state": state_of(card, False, False), "until": None, "until_text": "", "filled": 0,
                "last_import": None, "missing": None, "decide": [], "rules": []}
    found = {}
    ck = checklist.build(org, card["month"], now, found)
    traced = found["traced"]
    until = Date.fromisoformat(ck["import"]["until"])
    gone, gone_people, covered = _open_days(org, traced, today)
    start, end = Date.fromisoformat(card["start"]), Date.fromisoformat(card["end"])
    gone_days, gone_who = absences(traced, today, until, covered)             # per person: before `until` moves below
    missing = None
    if gone:
        imported = ck["import"]["last_import"]
        # "after": a file came in after those days and still nobody tapped: perhaps a day off nobody wrote down
        missing = {"text": span_text(min(gone), max(gone)), "people": gone_people,
                   "after": bool(imported) and Date.fromisoformat(imported[:10]) > max(gone)}
        until = min(until, min(gone) - timedelta(days=1))
    elif ck["import"]["short"]:
        missing = {"text": span_text(until + timedelta(days=1), min(end, today)), "people": None, "after": False}

    ev, ot = ck["events"]["suggestions"], ck["overtime"]
    phone = sum(ck[k]["waiting"] for k in ("forgot", "late_permits", "duty"))
    decide = [
        _line("events", len(ev), None, ", ".join(
            f'{span_text(Date.fromisoformat(x["start"]), Date.fromisoformat(x["end"]))} ({x["people"]} orang)' for x in ev[:3])
            + (", …" if len(ev) > 3 else "")),
        _line("track", len(ck["no_track"])),
        _line("notes", (ck["notes"] or {}).get("todo", 0)),
        _line("overtime", ot["open_days"], len(ot["people"])),
        _line("conflicts", ck["conflicts"]["days"], len(ck["conflicts"]["people"])),
        _line("leave", ck["leave_open"]["count"]),
        _line("phone", phone),
    ]
    # the people of the same days that "open" counts in checklist.build
    one_tap = sum(1 for p in ck["missing"]["people"] if any(not d["forgiven"] and not d["confirmed"] for d in p["days"]))
    late = sum(1 for p in ck["late"]["people"] if any((d["charged"] or d["half"]) and not d["confirmed"] for d in p["days"]))
    rules = [
        _line("missing", ck["missing"]["open"], one_tap),
        _line("late", ck["late"]["open"], late),
        _line("absent", gone_days, gone_who),
        _line("saran", ck["saran"]["count"], len(ck["saran"]["people"])),
    ]
    decide, rules = [x for x in decide if x["count"]], [x for x in rules if x["count"]]
    return {**card, "state": state_of(card, missing is not None, bool(decide)),
            "until": until.isoformat(), "until_text": span_text(until, until) if until >= start else "",
            "filled": (100 if card["over"] and missing is None                          # nobody works on the last days
                       else max(0, min(100, round(100 * ((until - start).days + 1) / card["days"])))),
            "last_import": ck["import"]["last_import"], "missing": missing, "decide": decide, "rules": rules}


class PeriodSummaryView(NoMoneyForStaff, APIView):
    """Staf HR reads it too (the area Ringkasan): counts only."""
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        return Response({"success": True, "period": detail(request.hr_org, request.query_params.get("month"))})
