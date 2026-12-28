# =============================================================================
# === backend/apps/leave/services.py ===
# =============================================================================
"""
Making and deciding leave (G7). Used by the phone views, HR's views and tests,
so the rules live in one place. Every change writes an audit entry.
"""
import os
from datetime import date as Date, timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.attendance.models import AttendanceDay, CompanyEvent
from apps.core.audit import record_audit
from apps.employees.models import Employee

from . import rules
from .models import AnnualLeaveRule, HalfDayRequest, LeaveRequest, LeaveSettings

ACTIVE = (LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED)
ATTACHMENT_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024
LOCKED = "Ada tanggal yang sudah masuk pay run (terkunci), jadi cuti ini tidak bisa diubah."
MC_NEEDED = "Pilih: surat dokter ada (dibayar) atau tanpa surat dokter (tidak dibayar)."               # G25-5b-1


class LeaveError(Exception):
    def __init__(self, errors):
        self.errors = errors if isinstance(errors, dict) else {"message": str(errors)}
        super().__init__(next(iter(self.errors.values())))

    @property
    def message(self):
        return next(iter(self.errors.values()))


def working_days_of(employee):
    shift = employee.default_shift
    return shift.working_days if shift else None


def _holiday_events(employee, start, end, collective_only=False):
    qs = CompanyEvent.objects.filter(organization_id=employee.organization_id, kind=CompanyEvent.Kind.HOLIDAY,
                                     start__lte=end, end__gte=start)
    if collective_only:
        qs = qs.filter(collective_leave=True)
    return [e.as_rule() for e in qs.prefetch_related("sites", "employees")]


def holiday_dates(employee, start, end):
    """G14-1: the dates in start..end that a "Libur" Kejadian gives this employee off (cuti bersama included)."""
    events = _holiday_events(employee, start, end)
    out, d = set(), start
    while events and d <= end:
        if any(e.applies(employee.pk, employee.default_site_id, d) for e in events):
            out.add(d)
        d += timedelta(days=1)
    return out


def leave_dates(employee, start, end):
    """The dates a cuti takes: the worker's shift working days, minus Libur days (G14-1: a Libur / cuti bersama day is
    not a leave day)."""
    off = holiday_dates(employee, start, end) if end >= start else set()
    return [d for d in rules.working_dates(start, end, working_days_of(employee)) if d not in off]


def count_days(employee, start, end, kind=None):
    """How many days that is. G14-2: cuti melahirkan, istirahat keguguran and istirahat panjang count calendar days."""
    if kind in rules.CALENDAR_KINDS:
        return rules.calendar_days(start, end)
    return len(leave_dates(employee, start, end))


def collective_dates(employee, year, cfg=None):
    """
    G14-1: cuti bersama days that come out of annual leave. None unless the company chose so in Pengaturan cuti
    (UU 27/2026 Pasal 118 ayat 6: by law they don't). Only the employee's working days, from the day they are
    entitled to annual leave.
    """
    cfg = cfg or LeaveSettings.for_org(employee.organization)
    if not cfg.collective_leave_reduces_annual:
        return []
    first, last = Date(year, 1, 1), Date(year, 12, 31)
    entitled_from = rules.one_year_after(employee.join_date)
    working = working_days_of(employee)
    out = set()
    for e in _holiday_events(employee, first, last, collective_only=True):
        for d in rules.working_dates(max(e.start, first), min(e.end, last), working):
            if d >= entitled_from and e.applies(employee.pk, employee.default_site_id, d):
                out.add(d)
    return sorted(out)


def jars_from(employee):
    """G36-1: from this date the company's rule counts cuti tahunan in jars (annual_book.py); None = it has no rule.
    G41: a rule on the payroll period counts from its first period's first day (26 Dec for a rule from January)."""
    from .annual import begin
    from .annual_book import to_rule
    r = AnnualLeaveRule.objects.filter(organization_id=employee.organization_id).order_by("start").first()
    return begin(to_rule(r)) if r is not None else None


def _before_jars(rows, employee):
    """G36-1: only the rows the old count still looks at (their dates are before the company's rule)."""
    first = jars_from(employee)
    return rows if first is None else rows.filter(date__lt=first)


def half_days_used(employee, year):
    """
    G23-3 (Anthony, 27 Nov 2026, F9 d): a paid ½-day cuti HR set on a day ("½ hari cuti dibayar") takes ½ day of the
    year's cuti tahunan. A rejected day has no ½ day (the decision clears it). -> days (0.5 each).
    """
    return _before_jars(AttendanceDay.objects.filter(employee=employee, date__year=year, half_day_leave="paid"),
                        employee).count() / 2


def half_days_waiting(employee, year):
    """G33-3: ½ hari cuti asked on the phone and not decided yet: kept aside like any waiting request. -> days."""
    return _before_jars(HalfDayRequest.objects.filter(employee=employee, date__year=year, kind=HalfDayRequest.Kind.PAID,
                                                      status=HalfDayRequest.Status.PENDING), employee).count() / 2


def half_day_in(employee, start, end):
    """G33-3: why a whole-day request can't cover these dates: a ½ day is already there (waiting or recorded)."""
    d = (HalfDayRequest.objects.filter(employee=employee, status=HalfDayRequest.Status.PENDING, date__gte=start,
                                       date__lte=end).order_by("date").values_list("date", flat=True).first()
         or AttendanceDay.objects.filter(employee=employee, date__gte=start, date__lte=end).exclude(half_day_leave="")
         .order_by("date").values_list("date", flat=True).first())
    return f"Sudah ada ½ hari cuti / izin pada {d:%d-%m-%Y}. Batalkan dulu, atau hubungi HR." if d else None


def tidy_days(value):
    """11.0 -> 11, 11.5 -> 11.5: whole days stay whole numbers for the pages and the slip (G23-3)."""
    return int(value) if float(value).is_integer() else float(value)


def _days_in_jars(employee, requests):
    """G36-1: of these requests, the days from the start of the company's rule on: the jars count those."""
    first = jars_from(employee)
    if first is None:
        return 0
    from .annual_book import spread
    return sum(len([d for d in spread(leave_dates(employee, l.start_date, l.end_date), l.days, l.end_date)
                    if d >= first]) for l in requests.filter(end_date__gte=first))


def annual_used(employee, year, exclude=None):
    qs = LeaveRequest.objects.filter(employee=employee, kind=rules.ANNUAL, status__in=ACTIVE, start_date__year=year)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return tidy_days((qs.aggregate(n=Sum("days"))["n"] or 0) - _days_in_jars(employee, qs)             # G36-1
                     + len([d for d in collective_dates(employee, year)                                # G14-1
                            if jars_from(employee) is None or d < jars_from(employee)])                # G36-1
                     + half_days_used(employee, year)                                                   # G23-3
                     + half_days_waiting(employee, year))                                               # G33-3


def took_long_rest(employee, year):
    """G14-2: an istirahat panjang (waiting or approved) starts in that year."""
    return LeaveRequest.objects.filter(employee=employee, kind=rules.LONG_REST, status__in=ACTIVE,
                                       start_date__year=year).exists()


def zeroed_on(employee, on_date):
    """G41c: the day HR saved «Mulai dari 0», when on_date falls between it and the first day of the rule (the old
    count has nothing left then); None otherwise."""
    r = AnnualLeaveRule.objects.filter(organization_id=employee.organization_id).order_by("start").first()
    if r is None or r.opening != AnnualLeaveRule.Opening.ZERO or r.zero_from is None or on_date < r.zero_from:
        return None
    from .annual import begin
    from .annual_book import to_rule
    return r.zero_from if on_date < begin(to_rule(r)) else None


def annual_entitled(employee, on_date):
    """12 days after 12 months; none in a year with istirahat panjang (G14-2, Pasal 118 ayat 4).
    G41c: none either once HR saved «Mulai dari 0» for the coming rule (the old count stops that day)."""
    if took_long_rest(employee, on_date.year) or zeroed_on(employee, on_date):
        return 0
    return rules.annual_entitlement(employee.join_date, on_date)


def long_rest_balance(employee, on_date, cfg=None):
    """G14-2: the istirahat panjang earned at the latest 5-year mark, taken and left (calendar days). It stays
    until the next 5-year mark."""
    cfg = cfg or LeaveSettings.for_org(employee.organization)
    since = rules.long_rest_since(employee.join_date, on_date)
    nxt = rules.next_long_rest(employee.join_date, on_date) if employee.join_date else None
    taken = 0
    if since:
        taken = (LeaveRequest.objects.filter(employee=employee, kind=rules.LONG_REST, status__in=ACTIVE,
                                             start_date__gte=since, start_date__lt=nxt)
                 .aggregate(n=Sum("days"))["n"] or 0)
    days = rules.LONG_REST_DAYS if since else 0
    return {"on": cfg.long_rest, "from_date": since.isoformat() if since else None,
            "next_date": nxt.isoformat() if nxt else None, "days": days, "taken": taken,
            "left": max(0, days - taken)}


def long_sick_note(employee, period_start, period_end):
    """G14-2: the Pasal 149 ayat 3 note when approved sick leave has run unbroken past 4 months (gaps of up to
    4 days, e.g. a weekend between two letters, don't break it). "" otherwise."""
    rows = list(LeaveRequest.objects.filter(employee=employee, kind=rules.SICK, status=LeaveRequest.Status.APPROVED,
                                            start_date__lte=period_end).exclude(mc=rules.MC_NONE)    # G25-5b-1
                .order_by("-start_date").values_list("start_date", "end_date")[:60])
    if not rows or rows[0][1] < period_start:
        return ""
    first = rows[0][0]
    for s, e in rows[1:]:
        if e < first - timedelta(days=5):
            break
        first = min(first, s)
    return rules.long_sick_text(first, min(rows[0][1], period_end))


def annual_balance(employee, on_date, end=None):
    """What the phone and HR show: entitled days, used (pending + approved + cuti bersama if the company chose so)
    and what is left this year. G36-1: a company with a rule in force on that date: the jars (annual_book.py), where
    "left" is what can still be taken on on_date. end: "over" looks at every day from on_date to end."""
    from .annual_book import open_book                                                  # G36-1
    book = open_book(employee, on_date)
    if book is not None:
        return book.balance(on_date, end)
    entitled = annual_entitled(employee, on_date)                                       # G14-2
    used = annual_used(employee, on_date.year)
    earned = rules.annual_entitlement(employee.join_date, on_date)                         # G41c
    return {
        "mode": "year", "over": used > entitled, "needs_opening": False,                   # G36-1
        "long_rest_year": took_long_rest(employee, on_date.year),                          # G14-2
        "long_rest": long_rest_balance(employee, on_date),
        "year": on_date.year, "entitled": entitled, "used": used, "left": tidy_days(max(0, entitled - used)),
        "collective": len(collective_dates(employee, on_date.year)),                            # G14-1
        "from_date": _from_date(employee, on_date).isoformat(),                                  # G41b
        # G41c: before «Mulai dari 0» (G41c-2: only for who had cuti; a new worker keeps "mulai <his first day>")
        "zeroed_on": (lambda z: z.isoformat() if z and earned else None)(zeroed_on(employee, on_date)),
        "earned": earned,
    }


def slip_left(employee, period_end, pay_date=None):
    """
    G45-1 (28 Des 2026): "SISA CUTI" on a slip: the days left on the last day of the period, or None ("-") for someone
    who has no cuti tahunan yet (under 12 months, or a year with istirahat panjang).
    «Mulai dari 0»: when the company's first rule has started by the day the slip is PAID, the days from before the rule
    no longer exist, so the slip says 0, whenever HR saved the rule (DKCB: period until 25 Des, rule from 26 Des, paid
    5 Jan = 0). Slips paid before the rule keep the balance they had. Someone who left before the rule started keeps his
    days: they did not lapse, they belong to his hak akhir. Reading only: no balance changes here.
    """
    b = annual_balance(employee, period_end)
    if b["mode"] == "jar":                                                  # the rule itself already counts
        return b["left"] if b["entitled"] else None
    if b["long_rest_year"] or not b["earned"]:
        return None
    return 0 if _lapsed_by(employee, period_end, pay_date) else b["left"]


def _lapsed_by(employee, period_end, pay_date):
    r = AnnualLeaveRule.objects.filter(organization_id=employee.organization_id).order_by("start").first()
    if r is None or r.opening != AnnualLeaveRule.Opening.ZERO:
        return False
    from .annual import begin
    from .annual_book import to_rule
    first = begin(to_rule(r))
    if employee.end_date and employee.end_date < first:
        return False
    return first <= max(pay_date or period_end, period_end)


def _from_date(employee, on_date):
    """G41b: 12 months after he joined; when the company's coming rule gives a new worker 1 day a month after that,
    the first such day (26 Sep 2027 for 3 Sep 2026, not 3 Sep 2027), so the phone says the same before and after
    the rule starts."""
    one = rules.one_year_after(employee.join_date)
    if one <= on_date or not AnnualLeaveRule.objects.filter(organization_id=employee.organization_id).exists():
        return one
    from .annual_book import company_rules, starts_for
    return starts_for(company_rules(employee.organization), employee.join_date)


def annual_left_at_exit(employee, end_date):
    """G36-1: the days to pay out when he leaves (UU 27/2026 Pasal 232 ayat 4): what is really in the jars on his last
    day. A cuti booked for after that day no longer takes anything."""
    from .annual_book import open_book
    book = open_book(employee, end_date)
    return book.has(end_date) if book is not None else annual_balance(employee, end_date)["left"]


def half_day_left(employee, d, without=None):
    """G36-1: the cuti left for a ½ day on d; without = the ½ day request being decided, whose own ½ day is free."""
    from .annual_book import open_book
    book = open_book(employee, d)
    if book is not None:
        return book.free(d, without)
    bal = annual_balance(employee, d)
    own = 0.5 if without is not None else 0
    return tidy_days(max(0, bal["entitled"] - bal["used"] + own))


def annual_check(employee, start, end, half=False):
    """
    G36-1: what a cuti tahunan from start to end would do: {"days", "before": what can be taken on the first day,
    "after": what is left on the last day when it is taken, "problem": why not, or None}. Both counts are asked when
    it runs over the start of the company's rule. create_leave refuses with the same problem.
    """
    from .annual_book import num, open_book
    dates = leave_dates(employee, start, end)
    if not dates:
        return {"days": 0, "before": None, "after": None, "problem": "Tanggal itu hari libur, tidak perlu cuti."}
    n = 0.5 if half else 1
    days, book = tidy_days(len(dates) * n), open_book(employee, dates[-1])
    from .annual import begin
    first = begin(book.rules[0]) if book is not None else None                          # G41
    old = [d for d in dates if first is None or d < first]
    new = [(d, n) for d in dates if first is not None and d >= first]
    problem, before, after = None, None, None
    if old:
        before = tidy_days(max(0, annual_entitled(employee, old[0]) - annual_used(employee, old[0].year)))
        after = tidy_days(max(0, before - len(old) * n))
        if len(old) * n > before:
            part = "" if not new else f" (untuk tanggal sebelum {first:%d-%m-%Y})"
            problem = (f"Sisa cuti tahunan {num(before)} hari, pengajuan ini {num(len(old) * n)} hari{part}."
                       if before > 0 else f"Belum ada sisa cuti tahunan{part}.")
            if before <= 0 and first is None and zeroed_on(employee, old[0]):                       # G41c
                from .annual import begin
                from .annual_book import company_rules
                problem = (f"Sisa cuti tahunan {old[0].year} sudah 0 (aturan baru: mulai dari 0). Cuti tahunan "
                           f"bertambah lagi mulai {begin(company_rules(employee.organization)[0]):%d-%m-%Y}.")
            elif before <= 0 and zeroed_on(employee, old[0]):
                problem = f"Sisa cuti tahunan {old[0].year} sudah 0 (aturan baru: mulai dari 0){part}."
    if new:
        problem = problem or book.problem(new, total=len(new) * n)
        before = book.free(new[0][0]) if before is None else before
        after = None if problem else book.after(new)
    return {"days": days, "before": before, "after": None if problem else after, "problem": problem}


def recount_leave(organization, start, end):
    """
    G14-1: after a Libur Kejadian is added, changed or removed, recount the days of active leave touching
    start..end. Leave on a locked payroll day stays as it was. -> how many changed.
    """
    changed = 0
    for leave in (LeaveRequest.objects.filter(organization=organization, status__in=ACTIVE,
                                              start_date__lte=end, end_date__gte=start)
                  .select_related("employee", "employee__default_shift")):
        if _locked_days(leave):
            continue
        days = count_days(leave.employee, leave.start_date, leave.end_date, leave.kind)        # G14-2
        if days != leave.days:
            leave.days = days
            leave.save(update_fields=["days", "updated_at"])
            changed += 1
    return changed


def _check_attachment(f):
    if not f:
        return
    if os.path.splitext(f.name)[1].lower() not in ATTACHMENT_TYPES:
        raise LeaveError({"attachment": "Lampiran harus foto (JPG/PNG) atau PDF."})
    if f.size > ATTACHMENT_MAX_BYTES:
        raise LeaveError({"attachment": "Lampiran paling besar 5 MB."})


def _locked_days(leave):
    return AttendanceDay.objects.filter(employee=leave.employee, date__gte=leave.start_date, date__lte=leave.end_date,
                                        is_locked=True).exists()


def _snapshot(leave):
    return {"status": leave.status, "kind": leave.kind, "special_reason": leave.special_reason,
            "start_date": leave.start_date.isoformat(), "end_date": leave.end_date.isoformat(), "days": leave.days,
            "note": leave.decision_note, "mc": leave.mc, "supervisor_ok": bool(leave.supervisor_ok_at)}   # G25-5b-1


def _period(leave):
    if leave.start_date == leave.end_date:
        return f"{leave.start_date:%d-%m-%Y}"
    return f"{leave.start_date:%d-%m-%Y} s/d {leave.end_date:%d-%m-%Y}"


def create_leave(*, employee, kind, start, end, actor, special_reason="", reason="", attachment=None,
                 by_worker=True, approve=False, note="", check_half=False):
    """
    check_half G33-3: refuse when a ½ day is already in these dates (the phone and HR's form; the day panel and the
               notes page replace the ½ day themselves).
    by_worker  True from the phone (waits for approval, can't go far back);
               False when HR records the paper form.
    approve    HR's paper form: approved straight away.
    """
    _check_attachment(attachment)
    today = timezone.localdate()
    with transaction.atomic():
        # one request at a time per worker, so two quick taps can't both spend the same annual days
        Employee.objects.select_for_update().filter(pk=employee.pk).first()
        days = count_days(employee, start, end, kind) if end >= start else 0                  # G14-2: kind
        annual_left = 0
        jars = None                                                                       # G36-1
        if kind == rules.ANNUAL and end >= start:
            annual_left = tidy_days(max(0, annual_entitled(employee, start) - annual_used(employee, start.year)))
            jar_day = jars_from(employee)                                            # G41: 26 Dec for a period rule
            if (jar_day is not None and jar_day <= end) or (not annual_left and zeroed_on(employee, start)):
                jars, annual_left = annual_check(employee, start, end), days                # the jars decide below
                # (G41c: «Mulai dari 0» saved: annual_check says why there is nothing left, and from when)
        cfg = LeaveSettings.for_org(employee.organization)                               # G14-1
        errors = rules.check_request(kind=kind, special_reason=special_reason, start=start, end=end, days=days,
                                     annual_left=annual_left, today=today, by_worker=by_worker,
                                     notice_days=cfg.notice_days,                                # G25-4
                                     reasons=rules.special_reasons(cfg.paternity_extra_days, cfg.menstrual_leave))
        if errors:
            raise LeaveError(errors)
        if jars and jars["problem"]:                                                       # G36-1
            raise LeaveError({"end_date": jars["problem"]})
        if kind == rules.SPECIAL and special_reason == rules.MENSTRUAL:                    # G14-1
            if employee.gender != "P":
                raise LeaveError({"special_reason": "Cuti haid hanya untuk karyawan perempuan. "
                                                    "Isi Jenis kelamin di data Karyawan."})
            month = (LeaveRequest.objects.filter(employee=employee, kind=rules.SPECIAL, special_reason=rules.MENSTRUAL,
                                                 status__in=ACTIVE, start_date__year=start.year,
                                                 start_date__month=start.month)
                     .aggregate(n=Sum("days"))["n"] or 0)
            most = rules.SPECIAL_REASONS[rules.MENSTRUAL][1]
            if month + days > most:
                raise LeaveError({"end_date": f"Cuti haid paling banyak {most} hari sebulan "
                                              f"(sudah {month} hari di bulan ini)."})
        if kind in rules.WOMEN_ONLY and employee.gender != "P":                            # G14-2
            raise LeaveError({"kind": f"{rules.KIND_LABELS[kind]} hanya untuk karyawan perempuan. "
                                      f"Isi Jenis kelamin di data Karyawan."})
        if kind == rules.LONG_REST:                                                        # G14-2
            if not cfg.long_rest:
                raise LeaveError({"kind": "Istirahat panjang dimatikan di Pengaturan cuti."})
            bal = long_rest_balance(employee, start, cfg)
            if not bal["from_date"]:
                raise LeaveError({"kind": f"Belum berhak istirahat panjang: setelah {rules.LONG_REST_YEARS} tahun "
                                          f"bekerja berturut-turut (mulai {Date.fromisoformat(bal['next_date']):%d-%m-%Y})."})
            if days > bal["left"]:
                raise LeaveError({"end_date": f"Sisa istirahat panjang {bal['left']} hari kalender, "
                                              f"pengajuan ini {days} hari."})
        overlap = (LeaveRequest.objects.filter(employee=employee, status__in=ACTIVE, start_date__lte=end, end_date__gte=start)
                   .order_by("start_date").first())
        if overlap:
            raise LeaveError({"start_date": f"Sudah ada {overlap.label.lower()} {_period(overlap)} "
                                            f"({overlap.get_status_display().lower()})."})
        half = half_day_in(employee, start, end) if check_half else None                      # G33-3
        if half:
            raise LeaveError({"start_date": half})
        leave = LeaveRequest(
            organization=employee.organization, employee=employee, kind=kind,
            special_reason=special_reason if kind == rules.SPECIAL else "",
            start_date=start, end_date=end, days=days, reason=(reason or "").strip()[:500],
            source=LeaveRequest.Source.PHONE if by_worker else LeaveRequest.Source.FORM,
            requested_by=actor if getattr(actor, "is_authenticated", False) else None,
        )
        if attachment:
            leave.attachment = attachment
        if approve:
            if _locked_days(leave):
                raise LeaveError({"start_date": LOCKED})
            leave.status = LeaveRequest.Status.APPROVED
            leave.decided_by, leave.decided_at = leave.requested_by, timezone.now()
            leave.decision_note = (note or "").strip()[:255]
        leave.save()
        how = "dicatat HR dari formulir dan disetujui" if approve else "diajukan"
        record_audit(organization=leave.organization, actor=actor, action="leave.create", target=leave,
                     summary=f"{employee.full_name}: {leave.label} {_period(leave)} ({days} hari) {how}",
                     after=_snapshot(leave), note=leave.reason)
    return leave


def sick_needs_hr(leave, cfg=None):
    """G25-5b-1: a sick request from the phone that HR checks after the atasan (Pengaturan cuti switch)."""
    if leave.kind != rules.SICK or leave.source != LeaveRequest.Source.PHONE:
        return False
    cfg = cfg or LeaveSettings.for_org(leave.organization)
    return bool(cfg.sick_needs_hr)


def decide_leave(leave, *, action, actor, note="", mc="", by_supervisor=False):
    """
    action: approve | reject | cancel | mc. Reject needs a note. Cancel works on pending and approved leave.
    G25-5b-1: by_supervisor = the atasan on his phone. With "Sakit dari HP: HR memeriksa surat dokter" on, his
    approve of a sick request only records his yes and the request waits for HR. HR's approve of such a request
    needs mc = "ok" (surat dokter ada, dibayar) or "none" (tanpa surat dokter, tidak dibayar = UL); HR may give mc
    on any sick leave. action "mc": HR changes that choice on approved sick leave (the letter came late).
    """
    note = (note or "").strip()[:255]
    S = LeaveRequest.Status
    with transaction.atomic():
        leave = LeaveRequest.objects.select_for_update().select_related("employee").get(pk=leave.pk)
        before = _snapshot(leave)
        if action in ("approve", "reject"):
            if leave.status != S.PENDING:
                raise LeaveError({"message": f"Pengajuan ini sudah {leave.get_status_display().lower()}."})
            if by_supervisor and leave.supervisor_ok_at:                                     # G25-5b-1
                raise LeaveError({"message": "Sudah Anda setujui; sekarang menunggu HR memeriksa surat dokter."})
            if action == "reject" and not note:
                raise LeaveError({"note": "Tulis alasan penolakan."})
            if action == "approve" and _locked_days(leave):
                raise LeaveError({"message": LOCKED})
            hr_check = action == "approve" and sick_needs_hr(leave)
            if hr_check and by_supervisor:                                                   # G25-5b-1: on to HR
                leave.supervisor_ok_by = actor if getattr(actor, "is_authenticated", False) else None
                leave.supervisor_ok_at = timezone.now()
                leave.save(update_fields=["supervisor_ok_by", "supervisor_ok_at", "updated_at"])
                record_audit(organization=leave.organization, actor=actor, action="leave.supervisor_ok", target=leave,
                             summary=f"{leave.employee.full_name}: {leave.label} {_period(leave)} disetujui atasan, "
                                     f"menunggu HR memeriksa surat dokter",
                             before=before, after=_snapshot(leave), note=note)
                return leave
            if action == "approve" and leave.kind == rules.SICK and not by_supervisor:      # G25-5b-1
                if mc in (rules.MC_OK, rules.MC_NONE):
                    leave.mc = mc
                elif hr_check:
                    raise LeaveError({"mc": MC_NEEDED})
            leave.status = S.APPROVED if action == "approve" else S.REJECTED
            word = "disetujui" if action == "approve" else "ditolak"
            if action == "approve" and leave.mc:
                word += f" ({rules.MC_LABELS[leave.mc].lower()})"
        elif action == "mc":                                                                 # G25-5b-1
            if leave.status != S.APPROVED or leave.kind != rules.SICK:
                raise LeaveError({"message": "Surat dokter hanya dicatat pada sakit yang sudah disetujui."})
            if mc not in (rules.MC_OK, rules.MC_NONE):
                raise LeaveError({"mc": MC_NEEDED})
            if mc == leave.mc:
                return leave
            if _locked_days(leave):
                raise LeaveError({"message": LOCKED})
            leave.mc = mc
            word = f"diubah: {rules.MC_LABELS[mc].lower()}"
            note = note or leave.decision_note
        elif action == "cancel":
            if leave.status not in ACTIVE:
                raise LeaveError({"message": f"Pengajuan ini sudah {leave.get_status_display().lower()}."})
            if leave.status == S.APPROVED and _locked_days(leave):
                raise LeaveError({"message": LOCKED})
            leave.status = S.CANCELLED
            word = "dibatalkan"
        else:
            raise LeaveError({"action": "Aksi tidak dikenal."})
        leave.decided_by = actor if getattr(actor, "is_authenticated", False) else None
        leave.decided_at = timezone.now()
        leave.decision_note = note
        leave.save()
        record_audit(organization=leave.organization, actor=actor, action=f"leave.{action}", target=leave,
                     summary=f"{leave.employee.full_name}: {leave.label} {_period(leave)} {word}",
                     before=before, after=_snapshot(leave), note=note)
    return leave


def approved_leave_on(organization, day):
    """{employee_id: label} for everyone on approved leave that date (the attendance pages use it)."""
    qs = LeaveRequest.objects.filter(organization=organization, status=LeaveRequest.Status.APPROVED,
                                     start_date__lte=day, end_date__gte=day)
    return {l.employee_id: l.label for l in qs}


def can_approve_on_phone(approver, leave):
    """The site manager: the worker's "Mandor / atasan" on the Karyawan form."""
    return approver is not None and leave.employee.mandor_id == approver.id
