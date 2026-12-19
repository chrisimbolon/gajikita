# =============================================================================
# === backend/apps/leave/annual_book.py ===
# =============================================================================
"""
G36-1 (19 Des 2026) — one worker's cuti tahunan under his company's rule: reads the database once, annual.py counts.

  open_book(employee, on)   his Book, or None when no rule is in force on that date (the old count applies then)
  open_books(org, people)   the same for many workers, with a handful of queries (the saldo awal page)

What takes days: whole-day cuti tahunan (waiting or approved), ½ days (recorded, or still waiting), and cuti bersama
when the company chose that it does. A cuti that runs over the start of the rule is split: the days before it belong to
the old count, the days from it to the jars.
"""
from datetime import date as Date, timedelta

from apps.attendance.models import AttendanceDay

from . import annual, rules
from .models import AnnualLeaveOpening, AnnualLeaveRule, HalfDayRequest, LeaveRequest, LeaveSettings
from .services import ACTIVE, collective_dates, holiday_dates, long_rest_balance, tidy_days, working_days_of

NO_OPENING = "Saldo awal cuti tahunan belum diisi. HR mengisinya di Cuti & Izin → Pengaturan cuti."


def dmy(d):
    return f"{d:%d-%m-%Y}"


def num(x):
    return str(tidy_days(x)).replace(".", ",")


def company_rules(organization):
    return [annual.Rule(r.start, r.monthly, r.credit == AnnualLeaveRule.Credit.END, r.carry_months)
            for r in AnnualLeaveRule.objects.filter(organization=organization).order_by("start")]


def spread(dates, days, end):
    """The dates a request takes, one a day. `days` was counted when it was asked (the shift may have changed since)."""
    return (dates + [end] * days)[:days]


class Book:
    def __init__(self, employee, cfg, company, openings, uses, rest_years):
        self.employee, self.cfg, self.rules = employee, cfg, company
        self.openings, self.rest_years = openings, rest_years            # openings None = HR has not filled them in
        self.entries = sorted(uses, key=lambda u: u[0])                  # [(date, days, id of the request or None)]
        self.one = rules.one_year_after(employee.join_date)
        self.missing = openings is None and annual.needs_opening(company, employee.join_date)

    def uses(self, without=None):
        return [(d, n) for d, n, ref in self.entries if without is None or ref != without]

    def lots(self, on, extra=()):
        last = max([on, *(d for d, _, _ in self.entries), *extra])
        return annual.lots(self.rules, self.employee.join_date, self.openings or {}, last + timedelta(days=400),
                           skip_years=self.rest_years, left_on=self.employee.end_date)

    def free(self, on, without=None):
        """What he can still take on that day, keeping everything already asked for."""
        return 0 if self.missing else tidy_days(annual.free_on(self.lots(on), self.uses(without), on))

    def has(self, on):
        """What is really in the jars on that day, whatever is booked later (the final pay)."""
        return 0 if self.missing else tidy_days(sum(annual.jars_on(self.lots(on), self.uses(), on).values()))

    def balance(self, on, end=None):
        """The shape of services.annual_balance, plus the jars. `over`: on..end takes more than he has."""
        lots, uses = self.lots(on), self.uses()
        jars = {} if self.missing else annual.jars_on(lots, uses, on)
        free = self.free(on)
        counted = annual.count(lots, uses)
        owed = 0 if self.missing else annual.count(lots, uses, on=on).debt.get(on.year, 0)
        coming = next((l for l in lots if l.day > on), None)
        entitled = 0 if self.missing else rules.ANNUAL_DAYS if any(l.day <= on for l in lots) or on >= self.one else 0
        return {
            "mode": "jar", "year": on.year, "entitled": entitled, "left": free,
            "used": tidy_days(sum(n for d, n in uses if d.year == on.year)),
            "over": not self.missing and any(on <= d <= (end or on) for d in counted.short),
            "needs_opening": self.missing,
            "jars": [{"year": y, "left": tidy_days(n), "until": annual.last_day(self.rules, y).isoformat()}
                     for y, n in annual.split_free(jars, free).items()],
            "booked": tidy_days(sum(n for d, n in uses if d > on)),
            "debt": tidy_days(owed),
            "next": {"date": coming.day.isoformat(), "days": tidy_days(coming.days)} if coming else None,
            "from_date": self.one.isoformat(),
            "collective": len([1 for d, _, ref in self.entries if ref == "collective" and d.year == on.year]),
            "long_rest_year": on.year in self.rest_years,
            "long_rest": long_rest_balance(self.employee, on, self.cfg),
        }

    def problem(self, new, total=None):
        """Why these days [(date, days)] can't be taken, or None. total: the days of the whole request."""
        if not new:
            return None
        if self.missing:
            return NO_OPENING
        start, end, days = new[0][0], new[-1][0], total or sum(n for _, n in new)
        lots, uses = self.lots(end), self.uses()
        if annual.fits(lots, uses, new):
            return None
        if start < self.one and not any(l.day <= start for l in lots):
            return f"Cuti tahunan mulai {dmy(self.one)} (setelah 12 bulan bekerja)."
        free = self.free(start)
        if free >= days:                                                 # enough on the first day, not on the last
            return (f"Sebagian sisa cuti hangus sebelum {dmy(end)}, jadi tidak cukup untuk semua tanggal itu. "
                    f"Pilih tanggal yang lebih awal.")
        later = " (sudah dikurangi cuti lain yang diajukan)" if any(d > start for d, _ in uses) else ""
        if free <= 0:
            return f"Tidak ada sisa cuti tahunan pada {dmy(start)}{later}."
        return f"Sisa cuti tahunan pada {dmy(start)}: {num(free)} hari{later}. Pengajuan ini {num(days)} hari."

    def after(self, new):
        """What is left on the last day when these days are taken."""
        lots, end = self.lots(new[-1][0]), new[-1][0]
        return tidy_days(annual.free_on(lots, self.uses() + list(new), end))


def open_books(organization, employees, on=None):
    """{employee id: Book}; empty when the company has no rule (in force on `on`)."""
    company = company_rules(organization)
    if not company or (on is not None and annual.rule_on(company, on) is None):
        return {}
    employees = list(employees)
    cfg, first = LeaveSettings.for_org(organization), company[0].start
    ids = [e.pk for e in employees]
    openings, uses, rests = {}, {i: [] for i in ids}, {i: set() for i in ids}
    for o in AnnualLeaveOpening.objects.filter(employee_id__in=ids, starts_on=first):
        openings.setdefault(o.employee_id, {})[o.jar_year] = float(o.days)
    whole = {}
    for l in LeaveRequest.objects.filter(employee_id__in=ids, status__in=ACTIVE, end_date__gte=first,
                                         kind__in=(rules.ANNUAL, rules.LONG_REST)):
        if l.kind == rules.ANNUAL:
            whole.setdefault(l.employee_id, []).append(l)
        elif l.start_date >= first.replace(month=1):
            rests[l.employee_id].add(l.start_date.year)
    for emp_id, d in AttendanceDay.objects.filter(employee_id__in=ids, date__gte=first,
                                                  half_day_leave="paid").values_list("employee_id", "date"):
        uses[emp_id].append((d, 0.5, None))
    for x in HalfDayRequest.objects.filter(employee_id__in=ids, date__gte=first, kind=HalfDayRequest.Kind.PAID,
                                           status=HalfDayRequest.Status.PENDING):
        uses[x.employee_id].append((x.date, 0.5, x.pk))
    out = {}
    for e in employees:
        mine = uses[e.pk]
        asked = whole.get(e.pk, [])
        if asked:
            off = holiday_dates(e, min(l.start_date for l in asked), max(l.end_date for l in asked))
            for l in asked:
                dates = [d for d in rules.working_dates(l.start_date, l.end_date, working_days_of(e)) if d not in off]
                mine += [(d, 1, l.pk) for d in spread(dates, l.days, l.end_date) if d >= first]
        if cfg.collective_leave_reduces_annual:
            last = max([d.year for d, _, _ in mine] + [(on or first).year]) + 1
            for year in range(first.year, last + 1):
                mine += [(d, 1, "collective") for d in collective_dates(e, year, cfg) if d >= first]
        out[e.pk] = Book(e, cfg, company, openings.get(e.pk), mine, rests[e.pk])
    return out


def open_book(employee, on):
    return open_books(employee.organization, [employee], on).get(employee.pk)


def coming_rule(organization, on):
    """The first rule when it has not started yet on `on` (the phone announces it), else None."""
    company = company_rules(organization)
    return company[0] if company and company[0].start > on else None


def rule_text(r):
    """One sentence for the worker."""
    gives = ("cuti tahunan bertambah 1 hari setiap " + ("akhir" if r.credit_end else "awal") + " bulan" if r.monthly
             else "cuti tahunan 12 hari setiap 1 Januari")
    return f"Mulai {dmy(r.start)}: {gives}."
