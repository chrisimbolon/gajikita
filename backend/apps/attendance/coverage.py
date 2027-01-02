# =============================================================================
# === backend/apps/attendance/coverage.py ===
# =============================================================================
"""
G36-3 (20 Des 2026) — until which day the finger machine data goes, in one place.

Why: the machine's taps come by file. Between two files the payroll (rightly) has nothing to count, and "no tap" looks
exactly like "tidak hadir": on 19 Des HR saw Feny with four absent days that were only days without a file. The worker's
phone already showed them grey (G27-6); HR's Ringkasan, and the payroll, now say the same.

  * The payroll's own numbers do NOT change here: a day without taps is still counted as absent until the file is in and
    the payroll is calculated again. These functions only know which of those days nobody can judge yet, so HR sees them
    and is warned before calculating and before locking. A warning, never a block: a machine can also be broken.
  * Per worker: the machine he last tapped on (DKCB has two, and one file can be newer than the other). No machine tap at
    all = the company's newest machine data. A company without a machine: nothing is ever "not judged".
  * A day HR decided or corrected, or a locked day, is settled. So is everything when the machine data is older than
    MAX_GAP days: that file is not "still coming" any more, and real absences must not stay hidden behind it.
"""
from datetime import timedelta
from uuid import UUID

from django.db.models import Max
from django.utils import timezone

MAX_GAP = 45
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
ONE_TAP = ("no_clock_out", "no_clock_in")                  # half a file can also leave one tap


# ── pure ──

def covered_until(last_import, last_tap_day):
    """The last day the machine data can be trusted for: before the import day, and not past the file's last day.
    None = no machine file ever (taps come from the phone only): nothing is grey."""
    if last_import is None:
        return None
    limit = last_import - timedelta(days=1)
    return min(limit, last_tap_day) if last_tap_day else limit


def fresh(covered, today):
    """covered, or None when it is so old that no file is coming any more."""
    return covered if covered is not None and (today - covered).days <= MAX_GAP else None


def not_judged(t, covered, today):
    """t = one traced day of the payroll (collect_numbers): absent or one tap, only because the file isn't in yet?"""
    return bool(covered is not None and covered < t["date"] <= today
                and (t["absent"] or t["one_tap"] or t["status"] in ONE_TAP)
                and not (t["decision"] or t["hr_fixed"] or t["forgiven"] or t.get("locked")))


def span_text(first, last):
    """"16–19 Des", "28 Nov – 2 Des", "16 Des"."""
    if first == last:
        return f"{first.day} {MONTHS[first.month - 1]}"
    if (first.year, first.month) == (last.year, last.month):
        return f"{first.day}–{last.day} {MONTHS[last.month - 1]}"
    return f"{first.day} {MONTHS[first.month - 1]} – {last.day} {MONTHS[last.month - 1]}"


# ── the database part ──

def covered_by_worker(org, employee_ids, today=None):
    """{employee id: the last day his machine's data goes to, or None}. Two queries, however many workers."""
    from .models import ClockEvent
    today = today or timezone.localdate()
    taps = ClockEvent.objects.filter(organization=org, source=ClockEvent.Source.FINGERPRINT).order_by()
    machines = {m: (timezone.localtime(received).date(), day) for m, received, day in
                taps.values_list("machine_id").annotate(r=Max("received_at"), d=Max("day__date"))}
    if not machines:
        return {i: None for i in employee_ids}
    company = fresh(covered_until(max(r for r, _ in machines.values()), max(d for _, d in machines.values())), today)
    last = {}                                                             # {worker: (his last tapped day, machines)}
    for i, m, day in (taps.filter(employee_id__in=employee_ids).values_list("employee_id", "machine_id")
                      .annotate(d=Max("day__date"))):
        if i not in last or day > last[i][0]:
            last[i] = (day, [m])
        elif day == last[i][0]:
            last[i][1].append(m)
    out = {}
    for i in employee_ids:
        out[i] = fresh(min(covered_until(*machines[m]) for m in last[i][1]), today) if i in last else company
    return out


NO_DATA = "Belum ada data"
NO_DATA_PART = "Data belum lengkap"


def unreached(org, day, employee_ids, today):
    """G55: {employee id} of the people whose attendance of that day can't be known yet, because the machine file hasn't
    reached it. Never who taps on the phone (live), nor anybody on a day in the future."""
    if day > today:
        return set()
    from .models import ClockEvent
    from .period_summary import source
    mode, live = source(org, today)
    if mode == "phone":
        return set()
    last = (ClockEvent.objects.filter(organization=org, source=ClockEvent.Source.FINGERPRINT)
            .aggregate(m=Max("day__date"))["m"])
    covered = covered_by_worker(org, [i for i in employee_ids if i not in live], today)
    # past the whole company's last machine day nobody is known, however old that file is
    return {i for i, reach in covered.items() if last is None or day > last or (reach is not None and day > reach)}


def hide_unknown(org, day, rows, today):
    """G55: the rows of one day (review.row), in place. A day the machine file hasn't reached is "Belum ada data", not
    "Tidak hadir"; one tap of half a file is "Data belum lengkap". The status becomes "not_yet" (grey, a key every
    browser knows) with its own tag "no_data", so it has its own counter. Screen only: the payroll doesn't read this.
    What HR decided or corrected, and a locked day, stay as they are."""
    open_ = [r for r in rows if _unknown(r)]
    waiting = unreached(org, day, [UUID(r["employee"]["id"]) for r in open_], today) if open_ else set()
    for r in open_:
        if UUID(r["employee"]["id"]) in waiting:
            part = bool(r["first_in"] or r["last_out"])
            r.update({"status": "not_yet", "status_label": NO_DATA_PART if part else NO_DATA, "tags": ["no_data"],
                      "needs_review": False, "review_reasons": []})
    return rows


def _unknown(r):
    return (r["status"] in ("absent", "not_yet", "working", *ONE_TAP)
            and not (r["decision"] or r["hr_fixed"] or r["is_locked"]))


def gap(org, start, end, now=None):
    """For HR before calculating or locking: the days in this period that count as absent or ½ day only because the
    machine file isn't in. None = nothing open. {"until", "first", "last", "until_text", "days_text", "people"}."""
    from apps.payroll.payrun import employees_in_period
    from .attendance_log import period_traces
    now = now or timezone.now()
    today = timezone.localdate(now)
    limit = min(end, today)
    covered = covered_by_worker(org, [e.id for e in employees_in_period(org, start, end)], today)
    if not any(c is not None and c < limit for c in covered.values()):
        return None                                                       # the usual case: no heavy work
    dates, people, until = set(), 0, None
    for emp, _, trace in period_traces(org, start, end, now)[1]:
        mine = [t["date"] for t in trace if not_judged(t, covered.get(emp.id), today)]
        if mine:
            dates.update(mine)
            people += 1
            until = min(until or covered[emp.id], covered[emp.id])
    if not dates:
        return None
    first, last = min(dates), max(dates)
    return {"until": until.isoformat(), "first": first.isoformat(), "last": last.isoformat(),
            "until_text": span_text(until, until), "days_text": span_text(first, last), "people": people}
