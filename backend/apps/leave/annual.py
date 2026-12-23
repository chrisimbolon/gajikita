# =============================================================================
# === backend/apps/leave/annual.py ===
# =============================================================================
"""
G36-1 (19 Des 2026) — cuti tahunan counted per year ("jars"). Pure Python, no Django: dates and numbers in, numbers out.

A company that has a rule (Pengaturan cuti → Jatah cuti tahunan) no longer gets "12 on 1 January, gone on 31 December":
  * every year has its own jar, with its own last day: 31 December + carry_months (6 = 30 June of the next year);
  * a jar fills with 12 days on 1 January, or with 1 day every month (at the end or at the start of the month);
  * a new worker gets the 12 days of his first year on the day he has worked 12 months (UU 27/2026 Pasal 118 ayat 5),
    in the jar of THAT year, so nothing can expire before he may use it. After that he follows the company's rule;
  * the days he still had when the rule started are HR's "saldo awal", in the jars of their own years;
  * a day of cuti always comes out of the jar that expires first.

A company without a rule keeps the old count (services.annual_balance); nothing changes for it.
Rules have a start date and are never applied backwards: a later rule takes over from its own start, and a jar keeps
the last day that the rule of its own year gave it.

Everything is counted again from the dates each time; no running total is stored that could drift.

G41 (23 Des 2026), each a choice of the rule (the defaults keep G36-1 exactly as it was):
  * period_day: the monthly day arrives on the payroll period's first day (DKCB: the 26th of the month before), and
    belongs to the year of that period's pay month: 26 Dec 2026 = cuti 2027. The rule then begins on that day;
  * zero_before: nothing is carried from before the rule (no saldo awal; the old count simply stops);
  * newcomer_monthly: a worker who reaches 12 months gets no 12 at once; the monthly days just start coming.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date as Date, timedelta

from .rules import ANNUAL_DAYS, add_months, one_year_after

ONE_DAY = timedelta(days=1)
MAX_CARRY = 12


@dataclass(frozen=True)
class Rule:
    start: Date                          # always the 1st of a month; a later rule always on 1 January
    monthly: bool = False                # True = 1 day a month, False = 12 days on 1 January
    credit_end: bool = True              # monthly only: the day arrives on the last day of the month (else on the 1st)
    carry_months: int = 0                # how long after 31 December a jar can still be used
    period_day: int = 0                  # G41 monthly: >1 = the day arrives on this day of the month before (else 1st)
    zero_before: bool = False            # G41: nothing carried from before the first rule
    newcomer_monthly: bool = False       # G41 monthly: after 12 months the days just start coming (no 12 at once)


@dataclass(frozen=True)
class Lot:
    day: Date                            # from when these days can be used
    jar: int                             # the year they belong to
    days: float
    until: Date                          # the last day they can be used


def month_end(year, month):
    return Date(year, month, monthrange(year, month)[1])


def by_period(r):
    return r.monthly and r.period_day > 0


def credit_day(r, y, m):
    """The day the monthly day of pay month (y, m) arrives under r."""
    if by_period(r) and r.period_day > 1:
        py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
        return Date(py, pm, min(r.period_day, monthrange(py, pm)[1]))
    if by_period(r) or not r.credit_end:
        return Date(y, m, 1)
    return month_end(y, m)


def begin(r):
    """G41: the first day a rule counts: its start, or (on the payroll period) the first day of its first period."""
    return credit_day(r, r.start.year, r.start.month) if by_period(r) else r.start


def rule_on(rules, d):
    """The rule in force on d (rules sorted by start), or None before the first one."""
    found = None
    for r in rules:
        if begin(r) <= d:
            found = r
    return found


def last_day(rules, jar):
    """The last day the jar of that year can be used. A jar from before the first rule follows the first rule."""
    r = rule_on(rules, Date(jar, 12, 31)) or rules[0]
    return add_months(Date(jar + 1, 1, 1), r.carry_months) - ONE_DAY


def opening_years(rules):
    """The jars HR may have to fill in (saldo awal): those that already exist when the first rule starts and can still
    be used then. Rule from 1 January with "gone on 31 December" = none."""
    if rules[0].zero_before:                                             # G41: nothing is carried
        return []
    first = begin(rules[0])
    years = [first.year - 1] + ([first.year] if first.month > 1 else [])
    return [y for y in years if last_day(rules, y) >= first]


def needs_opening(rules, join_date):
    """He already had cuti when the first rule started, so SeeGaji has to be told how much was left."""
    return bool(opening_years(rules)) and one_year_after(join_date) < begin(rules[0])


def lots(rules, join_date, openings, until, *, skip_years=(), left_on=None):
    """
    Every day of cuti this worker gets up to and including `until`, oldest first.
    openings    {jar year: days} (saldo awal), already there on the day before the first rule
    skip_years  years with an istirahat panjang: no cuti tahunan is earned in them (Pasal 118 ayat 4)
    left_on     his last working day: nothing is earned after it
    """
    first, one = begin(rules[0]), one_year_after(join_date)
    if left_on is not None:
        until = min(until, left_on)
    out = [(first - ONE_DAY, y, d) for y, d in sorted(openings.items()) if d and y in opening_years(rules)]
    at_one = rule_on(rules, one)
    if first <= one <= until and not (at_one and at_one.monthly and at_one.newcomer_monthly):
        out.append((one, one.year, ANNUAL_DAYS))
    full_month_later = add_months(one, 1) - ONE_DAY                      # his 13th month of work is complete
    y, m = rules[0].start.year, rules[0].start.month
    last_month = add_months(until, 1)                                    # G41: a period's day comes before its month
    while Date(y, m, 1) <= last_month:
        start = Date(y, m, 1)
        r = rule_on(rules, start)
        if r.monthly:
            day = credit_day(r, y, m)
            if first <= day <= until and day >= (full_month_later if (r.credit_end and not by_period(r)) else one):
                out.append((day, y, 1))
        elif m == 1 and one < start and start <= until:
            out.append((start, y, ANNUAL_DAYS))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return [Lot(day, jar, float(days), last_day(rules, jar))
            for day, jar, days in sorted(out, key=lambda x: (x[0], x[1])) if day < first or jar not in skip_years]


@dataclass
class Count:
    left: list                           # days still in each lot
    short: dict                          # {date: days that were taken without having them}
    debt: dict                           # {year: what of that is still owed}


def count(all_lots, uses, on=None):
    """
    Take the uses [(date, days)] out of the lots, in the order of the dates, the jar that expires first first.
    on: stop after this date (None = count everything).
    Days taken without having them (a cuti bersama, a saldo awal HR lowered later) are paid back by the next days of the
    same year; a new year starts without that debt, as it always did.
    """
    left, short, debt = [0.0] * len(all_lots), {}, {}
    order = sorted(range(len(all_lots)), key=lambda i: (all_lots[i].until, all_lots[i].day))
    events = [(l.day, 0, i, l.days) for i, l in enumerate(all_lots)] + [(d, 1, None, float(n)) for d, n in uses]
    for day, _, i, n in sorted(events, key=lambda e: (e[0], e[1])):
        if on is not None and day > on:
            break
        if i is not None:                                                # days arrive
            owed = min(n, debt.get(all_lots[i].jar, 0)) if day.year == all_lots[i].jar else 0
            if owed:
                debt[all_lots[i].jar] -= owed
            left[i] = n - owed
            continue
        for k in order:                                                  # days are taken
            l = all_lots[k]
            if n and left[k] and l.day <= day <= l.until:
                took = min(n, left[k])
                left[k] -= took
                n -= took
        if n:
            short[day] = short.get(day, 0) + n
            debt[day.year] = debt.get(day.year, 0) + n
    return Count(left, short, {y: v for y, v in debt.items() if v})


def jars_on(all_lots, uses, d):
    """{jar: days} he really has on d: what is taken up to d is gone, what is booked later is still there."""
    c, out = count(all_lots, uses, on=d), {}
    for l, left in zip(all_lots, c.left):
        if left and l.day <= d <= l.until:
            out[l.jar] = out.get(l.jar, 0) + left
    return out


def total_short(all_lots, uses):
    return sum(count(all_lots, uses).short.values())


def free_on(all_lots, uses, d):
    """The most days he can still take on d without spoiling any cuti already asked for (steps of ½ day)."""
    top = int(round(sum(jars_on(all_lots, uses, d).values()) * 2))
    base = total_short(all_lots, uses)
    low = 0
    while low < top:                                                     # more days never fit better: halve the range
        mid = (low + top + 1) // 2
        if total_short(all_lots, uses + [(d, mid / 2)]) <= base:
            low = mid
        else:
            top = mid - 1
    return low / 2


def fits(all_lots, uses, new):
    """Can these new days [(date, days)] be taken, with everything already asked for still covered?"""
    return total_short(all_lots, uses + list(new)) <= total_short(all_lots, uses)


def split_free(jars, free):
    """Which jars the free days are in: what is booked later is taken from the oldest jar, so the newest stay."""
    out = {}
    for jar in sorted(jars, reverse=True):
        n = min(free, jars[jar])
        if n:
            out[jar] = n
            free -= n
    return dict(sorted(out.items()))
