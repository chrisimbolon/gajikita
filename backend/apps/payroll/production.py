# =============================================================================
# === backend/apps/payroll/production.py ===
# =============================================================================
"""
G26-2 (3 Des 2026) — Produksi: kubikasi / bongkar semen entered by the operator, paid by itself.

Chris, 3 Des: no more "Item manual" for Kubikasi TM, Kubikasi CP and Bongkar Semen; the operator (admin of the
batching plant; Feny Saputra, Kepala Logistik, for Bongkar Semen) fills it in for each person entitled to it.

  * Pengaturan payroll -> Tarif per satuan: a rate "Diisi lewat: Produksi" names its operators and the people
    entitled to it (piece_rates.py). Operators are employees: they use their phone login (/absen/produksi), no new
    account, and they never see rupiah.
  * One entry = one date, one person, a quantity (a DO ticket or a day's total), optional No. DO and note.
    The same No. DO twice for one rate is refused. Up to OPERATOR_DAYS back on the phone; HR any date.
    A locked payroll refuses adding and deleting. Deleting is allowed (a typo), audited with what was deleted.
  * Payroll adds up each person's entries dated in the period: one slip line "Bongkar Semen · 4 truk · 800.000"
    at the rate in Pengaturan when calculated. Items typed with that code are ignored (one source only), and
    Item manual shows the column read-only. Saving or deleting an entry recalculates that person's open payroll.

  Worker (phone):
    GET  /api/worker/production/                 {"today", "earliest", "jenis": [{code, label, unit, people, entries}]}
                                                 ?brief=1 -> {"jenis": n} (the /absen card)
    POST /api/worker/production/                 {code, date, employee, quantity, ref, note}
    POST /api/worker/production/<id>/delete/
    POST /api/worker/production/day/             G26-3 "Isi per hari": {code, date, rows: [{employee, quantity}]}
  HR:
    GET    /api/hr/production/?month=2026-12     the period ending that month: totals per person and every entry
    POST   /api/hr/production/                   same body as the phone
    DELETE /api/hr/production/<id>/
    POST   /api/hr/production/day/               G26-3, same body as the phone's
    POST   /api/hr/production/fuel/              G43-2a: {code, employee, date, liters, price?, tool, note} (Isi solar)
    DELETE /api/hr/production/fuel/<id>/         G43-2a
    GET    /api/hr/production/person/?month=2026-11&employee=<id>   G43-1a: one person's period («Per karyawan»)
                                                 G43-1b: &download=xlsx -> the same as an Excel file (production_book.py)
    POST   /api/hr/production/day-fix/           G43-1a: {code, employee, date, value: "1"|"0,5"|"0"|null, reason}

G43-1a (24 Des 2026) — "Dicatat per hari" (piece_rates.py): a «Jadi hari» rate pays each date 1 / ½ / 0 from the
entries of that date (Basri: 2 trip = 1 hari), HR may count one date by hand (ProductionDayFix, a reason, audited),
a rate may ask for the vehicle or machine of every entry (ProductionEntry.tool), a person may have his own rate, and a
«Hari kerja» rate counts the dates a person has a counted day in other rates (uang makan per hari kerja). One function
works the period out for everyone (paid_quantities): payroll, Item manual, the Produksi page and «Per karyawan» all
read it, so they can never disagree. A rate without these options is paid exactly as before (the sum).
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date as Date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.money import NoMoneyForStaff                                      # G38-3
from apps.organizations import access                                                      # G39-0
from apps.organizations.permissions import IsCompanyHR, IsCompanyStaffRead, own_problem

from . import engine
from . import piece_rates as P
from .models import FuelFill, PayrollSettings, PayRun, PayRunLine, ProductionDayFix, ProductionEntry

OPERATOR_DAYS = 40
MAX_REF, MAX_NOTE, MAX_TOOL, MAX_REASON = 40, 200, 60, 200
LOCKED = "Payroll periode itu sudah dikunci HR. Hubungi HR bila perlu diubah."
NOT_OPERATOR = "Anda bukan operator produksi. Diatur HR di Pengaturan payroll."
NOT_YOUR_JENIS = "Anda bukan operator untuk jenis ini."


# ── rules ───────────────────────────────────────────────────────────────────────────────────────────────────────
def production_rates(cfg):
    """{code: PieceRate} of the rates filled through Produksi (entered per date)."""
    return {c: r for c, r in P.by_code(cfg.piece_rates).items() if r.from_production}


def made_rates(cfg):
    """G43-1a: {code: PieceRate} of every rate payroll works out by itself: entered per date, and «Hari kerja»."""
    return {c: r for c, r in P.by_code(cfg.piece_rates).items() if r.made}


@dataclass
class Paid:
    """G43-1a: one person, one rate, one period."""
    quantity: Decimal = Decimal("0")         # what is paid, in the rate's unit (7,5 hari)
    recorded: Decimal = Decimal("0")         # what was entered, in the entry unit (21 trip)
    days: set = field(default_factory=set)   # the dates that counted (more than 0)
    twice: int = 0                           # G48: «Hari kerja» dates that count 2 (extra_over)


def day_value(rate, total, fix=None):
    """One person's entries on one date for a rate -> what it pays (in the rate's unit). Pure.
    «Jadi hari»: HR's value for that date when set, else the rule. Otherwise the quantity itself."""
    if rate.per_day is None:
        return Decimal(total)
    return fix if fix is not None else rate.per_day.value(total)


def worked_on(rate, day_totals, emp, d):
    """G48: what the rates a «Hari kerja» rate counts have together on one date (24 jam)."""
    return sum((day_totals.get((emp, c, d), Decimal("0")) for c in rate.from_codes), Decimal("0"))


def count_period(rates, day_totals, fixes, employee_ids=None):
    """The whole calculation, pure. rates = {code: PieceRate} (every made rate: «Hari kerja» needs the ones it counts);
    day_totals = {(employee_id str, code, date): Decimal}; fixes = {(employee_id str, code, date): Decimal}.
    -> {(employee_id str, code): Paid}. A «Hari kerja» rate pays its eligible people the dates with a counted day in
    its from_codes (a day counted 0, e.g. 1 trip with «tidak dihitung», is not a working day).
    G43-2a: HR's fixes on a «Hari kerja» rate add a date (1, e.g. «klaim uang makan» on a day without a trip) or take
    one away (0)."""
    out = {}
    counted_fixes = defaultdict(list)
    for (emp, code, d), v in fixes.items():
        r = rates.get(code)
        if r is not None and r.counted:
            counted_fixes[(emp, code)].append((d, v))
    for (emp, code, d), total in day_totals.items():
        r = rates.get(code)
        if r is None or not r.from_production:
            continue
        v = day_value(r, total, fixes.get((emp, code, d)))
        p = out.setdefault((emp, code), Paid())
        p.recorded += Decimal(total)
        p.quantity += v
        if v > 0:
            p.days.add(d)
    for code, r in rates.items():
        if not r.counted:
            continue
        for emp in r.eligible:
            if employee_ids is not None and emp not in employee_ids:
                continue
            days = {d: r.workday(worked_on(r, day_totals, emp, d))                      # G48: 1, or 2 above extra_over
                    for d in set().union(*[out[(emp, c)].days for c in r.from_codes if (emp, c) in out])}
            for d, v in counted_fixes.get((emp, code), ()):                            # G43-2a
                if v > 0:
                    days[d] = v
                else:
                    days.pop(d, None)
            if days:
                n = sum(days.values(), Decimal("0"))
                out[(emp, code)] = Paid(n, n, set(days), sum(1 for v in days.values() if v > 1))
    for p in out.values():                                     # one shape everywhere: "7.50", "27.00", "8.00"
        p.quantity, p.recorded = p.quantity.quantize(P.CENT), p.recorded.quantize(P.CENT)
    return out


def paid_quantities(org_id, rates, employee_ids, start, end):
    """{(employee_id str, code): Paid} for the period start..end (employee_ids None = everyone). See count_period."""
    codes = [c for c, r in rates.items() if r.from_production]
    if not codes:
        return {}
    ids = None if employee_ids is None else [str(i).lower() for i in employee_ids]
    qs = ProductionEntry.objects.filter(organization_id=org_id, code__in=codes, date__gte=start, date__lte=end)
    fixed = codes + [c for c, r in rates.items() if r.counted]                            # G43-2a: «Hari kerja» too
    fx = ProductionDayFix.objects.filter(organization_id=org_id, code__in=fixed, date__gte=start, date__lte=end)
    if ids is not None:
        qs, fx = qs.filter(employee_id__in=ids), fx.filter(employee_id__in=ids)
    day_totals = {(str(r["employee_id"]), r["code"], r["date"]): r["q"]
                  for r in qs.values("employee_id", "code", "date").annotate(q=Sum("quantity"))}
    fixes = {(str(f.employee_id), f.code, f.date): f.value for f in fx}
    return count_period(rates, day_totals, fixes, None if ids is None else set(ids))


def slip_label(rate, paid, span=""):
    """"Hari Fuso (21 trip)" for a «Jadi hari» rate (the slip's quantity column says 7,5 hari), else the name.
    G48: a rate by calendar month says its dates, "Jam alat berat BAI (1–31 Des)", and dates counted twice are named."""
    more = ([f"{P.quantity_text(paid.recorded)} {rate.per_day.unit}"] if rate.per_day else []) + ([span] if span else [])
    if paid.twice:
        more.append(f"{paid.twice} {rate.unit} dihitung 2×")
    return f"{rate.label} ({', '.join(more)})" if more else rate.label


# ── G48: which dates a rate pays, and which payroll pays a date ──────────────────────────────────────────────────
SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def span_text(rate, start, end):
    """"1–31 Des" for a rate by calendar month, "" for the payroll's own period (nothing to say)."""
    if not rate.calendar:
        return ""
    a, b = rate.span(start, end)
    return f"{a.day}–{b.day} {SHORT_MONTHS[b.month - 1]}"


def by_span(rates, start, end):
    """[(rates, start, end)]: the rates grouped by the dates they pay in this payroll. Without a rate by calendar month
    that is one group with the payroll's own period, as before G48."""
    groups = {}
    for c, r in rates.items():
        groups.setdefault(r.span(start, end), {})[c] = r
    return [(rs, a, b) for (a, b), rs in groups.items()]


def span_q(rates, start, end):
    """The entries, fills or day counts these rates pay in this payroll, as one filter."""
    q = Q(pk__in=[])
    for rs, a, b in by_span(rates, start, end):
        q |= Q(code__in=list(rs), date__gte=a, date__lte=b)
    return q


def is_calendar(cfg_or_rates, code):
    rates = cfg_or_rates if isinstance(cfg_or_rates, dict) else made_rates(cfg_or_rates)
    r = rates.get(code)
    return bool(r and r.calendar)


def date_locked(org_id, d, calendar):
    """Is the payroll that pays date d locked? A rate by calendar month: the payroll of d's month."""
    if not calendar:
        return bool(_locked_ranges(org_id, d, d))
    return PayRun.objects.filter(organization_id=org_id, status=PayRun.Status.LOCKED, period_end__gte=d.replace(day=1),
                                 period_end__lte=P.month_end(d)).exists()


def calendar_info(run, cfg):
    """For the payroll page before locking: the people paid by calendar month and up to where their work is recorded, or
    None when no rate works that way. A warning, never a block."""
    rates = {c: r for c, r in production_rates(cfg).items() if r.calendar and r.eligible}
    if not rates or run.is_locked:
        return None
    _, until = next(iter(rates.values())).span(run.period_start, run.period_end)
    last = {}
    for emp, d in ProductionEntry.objects.filter(span_q(rates, run.period_start, run.period_end),
                                                 organization_id=run.organization_id).values_list("employee_id", "date"):
        last[str(emp)] = max(d, last.get(str(emp), d))
    ids = {i for r in rates.values() for i in r.eligible} | set(last)
    people = [{"name": e.full_name, "last": last[str(e.pk)].isoformat() if str(e.pk) in last else None}
              for e in Employee.objects.filter(organization_id=run.organization_id, pk__in=list(ids)).order_by("full_name")
              if str(e.pk) in last or not (e.end_date and e.end_date < until.replace(day=1))]
    return {"start": until.replace(day=1).isoformat(), "until": until.isoformat(),
            "over": timezone.localdate() > until, "labels": [r.label for r in rates.values()], "people": people}


def late_joiners(run, cfg):
    """G48: people paid per job who started after the payroll's period but within its calendar month, and already have
    work recorded there: without this the payroll would have no line for them."""
    rates = {c: r for c, r in production_rates(cfg).items() if r.calendar}
    if not rates:
        return []
    ids = ProductionEntry.objects.filter(span_q(rates, run.period_start, run.period_end),
                                         organization_id=run.organization_id).values("employee_id")
    return list(Employee.objects.filter(organization_id=run.organization_id, pk__in=ids, join_date__gt=run.period_end,
                                        pay_type=Employee.PayType.PIECE).select_related("default_shift"))


def period_containing(d, start_day):
    """The payroll period holding date d. Start day 26: 20 Okt -> 26 Sep - 25 Okt; 26 Okt -> 26 Okt - 25 Nov."""
    if start_day > 1 and d.day >= start_day:
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        return engine.period_for(y, m, start_day)
    return engine.period_for(d.year, d.month, start_day)


def entry_problem(rate, employee_id, d, today, by_operator):
    """Why this entry cannot be saved, or None. Pure."""
    if d > today:
        return "Tanggalnya belum lewat."
    if by_operator and d < today - timedelta(days=OPERATOR_DAYS):
        return f"Paling lama {OPERATOR_DAYS} hari ke belakang. Untuk yang lebih lama, hubungi HR."
    if str(employee_id) not in rate.eligible:
        return f"Karyawan itu tidak ada di daftar yang berhak menerima {rate.label}. Diatur HR di Pengaturan payroll."
    return None


def _locked_ranges(org_id, start, end):
    return list(PayRun.objects.filter(organization_id=org_id, status=PayRun.Status.LOCKED, period_start__lte=end,
                                      period_end__gte=start).values_list("period_start", "period_end"))


def _in(ranges, d):
    return any(s <= d <= e for s, e in ranges)


def totals(org_id, codes, employee_ids, start, end):
    """{(employee_id, code): Decimal quantity} for the entries dated start..end (employee_ids None = everyone)."""
    if not codes:
        return {}
    qs = ProductionEntry.objects.filter(organization_id=org_id, code__in=list(codes), date__gte=start, date__lte=end)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    return {(r["employee_id"], r["code"]): r["q"] for r in qs.values("employee_id", "code").annotate(q=Sum("quantity"))}


# ── G43-2a: «Bagi hasil kendaraan» — (fares - fuel) x share% ──────────────────────────────────────────────────────
def rp(v):
    """Decimal -> "4.805.500" (whole rupiah, for labels and warnings)."""
    v = Decimal(v).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return ("-" if v < 0 else "") + f"{abs(int(v)):,}".replace(",", ".")


@dataclass
class Share:
    """One driver, one bagi hasil rate, one period."""
    trips: Decimal = Decimal("0")
    fares: Decimal = Decimal("0")            # rupiah of his trips, each at its route's fare on its date
    route_liters: Decimal = Decimal("0")     # liters his trips should take by the route list (the fuel check)
    fuel_liters: Decimal = Decimal("0")
    fuel_cost: Decimal = Decimal("0")        # liters x price of each fill
    unpriced: int = 0                        # trips whose route has no fare on their date (route removed later)
    amount: Decimal = Decimal("0")           # his share

    @property
    def net(self):
        return self.fares - self.fuel_cost


def count_shares(rates, trips, fills):
    """Pure. rates = {code: PieceRate} (the bagi hasil ones are used); trips = [(employee str, code, route, date,
    Decimal trips)]; fills = [(employee str, code, Decimal liters, Decimal price)]. -> {(employee str, code): Share}"""
    out = {}
    for emp, code, route, d, q in trips:
        r = rates.get(code)
        if r is None or not r.shared:
            continue
        s = out.setdefault((emp, code), Share())
        s.trips += Decimal(q)
        rt = r.route_on(route, d)
        if rt is None:
            s.unpriced += 1
            continue
        s.fares += Decimal(q) * rt.fare
        s.route_liters += Decimal(q) * rt.liters
    for emp, code, liters, price in fills:
        r = rates.get(code)
        if r is None or not r.shared:
            continue
        s = out.setdefault((emp, code), Share())
        s.fuel_liters += Decimal(liters)
        s.fuel_cost += Decimal(liters) * Decimal(price)
    for (emp, code), s in out.items():
        s.fares = s.fares.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        s.fuel_cost = s.fuel_cost.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        s.trips, s.route_liters, s.fuel_liters = (x.quantize(P.CENT) for x in (s.trips, s.route_liters, s.fuel_liters))
        s.amount = rates[code].share_of(s.net)
    return out


def share_totals(org_id, rates, employee_ids, start, end):
    """{(employee str, code): Share} for the bagi hasil rates in `rates`, period start..end."""
    codes = [c for c, r in rates.items() if r.shared]
    if not codes:
        return {}
    qs = ProductionEntry.objects.filter(organization_id=org_id, code__in=codes, date__gte=start, date__lte=end)
    fq = FuelFill.objects.filter(organization_id=org_id, code__in=codes, date__gte=start, date__lte=end)
    if employee_ids is not None:
        ids = [str(i).lower() for i in employee_ids]
        qs, fq = qs.filter(employee_id__in=ids), fq.filter(employee_id__in=ids)
    trips = [(str(e), c, rt, d, q) for e, c, rt, d, q in qs.values_list("employee_id", "code", "route", "date", "quantity")]
    fills = [(str(e), c, l, p) for e, c, l, p in fq.values_list("employee_id", "code", "liters", "price")]
    return count_shares(rates, trips, fills)


@dataclass
class Pay:
    """G43-2a: what one made rate pays one person in a period — the one shape payroll, Item manual, Produksi and
    «Per karyawan» all read (period_pay)."""
    quantity: Decimal
    amount: Decimal
    label: str
    unit: str
    rate: Decimal = None                     # rupiah per unit (None for bagi hasil)
    paid: Paid = None
    share: Share = None


def share_label(rate, s, span=""):
    return (f"{rate.label} ({P.quantity_text(rate.share)}% × {rp(max(s.net, Decimal('0')))}"
            f"{f', {span}' if span else ''})")


def period_pay(org_id, rates, employee_ids, start, end):
    """{(employee str, code): Pay} for every made rate in `rates` (pass made_rates(cfg): «Hari kerja» needs the rates
    it counts)."""
    paid, shares = {}, {}
    for rs, a, b in by_span(rates, start, end):                                          # G48: each rate its own dates
        paid.update(paid_quantities(org_id, rs, employee_ids, a, b))
        shares.update(share_totals(org_id, rs, employee_ids, a, b))
    out = {}
    for key in set(paid) | set(shares):
        emp, code = key
        r = rates[code]
        p = paid.get(key)
        if r.shared:
            s = shares.get(key) or Share()
            out[key] = Pay(s.trips, s.amount, share_label(r, s, span_text(r, start, end)), r.unit, None, p, s)
        elif p is not None:
            rate = r.rate_for(emp)
            out[key] = Pay(p.quantity, P.amount(p.quantity, rate), slip_label(r, p, span_text(r, start, end)), r.unit, rate, p)
    return out


def share_warnings(rate, s):
    """What HR should know on the payroll line about a bagi hasil period. Pure."""
    out = []
    if s.unpriced:
        out.append(f"{rate.label}: {s.unpriced} catatan trip memakai rute yang tidak ada ongkosnya di tanggal itu "
                   f"(tidak dihitung). Periksa daftar rute di Pengaturan payroll.")
    if (s.trips or s.fuel_liters) and s.net <= 0:
        out.append(f"{rate.label}: ongkos {rp(s.fares)} − solar {rp(s.fuel_cost)} = {rp(s.net)}; "
                   f"bagian karyawan 0.")
    return out


def production_extras(line, cfg):
    """(slip lines, codes, warnings) for a payroll line: one line per made rate (Produksi, «Hari kerja», bagi hasil)
    paying something in the period. `codes` are every made code: items typed with them are ignored by payroll, so
    nothing is paid twice. G43-1a / G43-2a: all through period_pay."""
    rates = made_rates(cfg)
    if not rates:
        return (), set(), []
    run = line.run
    pay = period_pay(run.organization_id, rates, [line.employee_id], run.period_start, run.period_end)
    extras, warnings = [], []
    for code, r in rates.items():
        x = pay.get((str(line.employee_id), code))
        if x is None:
            continue
        if x.share is not None:
            warnings += share_warnings(r, x.share)
        if x.amount > 0 and x.quantity:
            extras.append(engine.Extra(code, x.label, x.amount, quantity=x.quantity, unit=x.unit, rate=x.rate))
    return tuple(extras), set(rates), warnings


def recalc_lines(org, employee_id, dates, calendar=()):
    """Recalculate the person's line in every open payroll holding one of these dates (locked ones never change).
    G48: `calendar` = dates of rates by calendar month: the payroll of that month."""
    from .payrun import calculate_line
    if not dates and not calendar:
        return
    cover = Q()
    for d in set(dates):
        cover |= Q(run__period_start__lte=d, run__period_end__gte=d)
    for d in {x.replace(day=1) for x in calendar}:
        cover |= Q(run__period_end__gte=d, run__period_end__lte=P.month_end(d))
    lines = (PayRunLine.objects.select_related("employee", "employee__default_shift", "run")
             .filter(cover, run__organization=org, employee_id=employee_id).exclude(run__status=PayRun.Status.LOCKED))
    cfg = PayrollSettings.for_org(org)
    for line in lines:
        calculate_line(line, cfg)
        line.save()


# ── payloads ────────────────────────────────────────────────────────────────────────────────────────────────────
def _emp(e):
    return {"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}


def _entry(x, can_delete):
    return {"id": str(x.pk), "code": x.code, "date": x.date.isoformat(), "employee": _emp(x.employee),
            "quantity": str(x.quantity), "unit": x.unit, "ref": x.ref, "note": x.note, "source": x.source,
            "tool": x.tool, "route": x.route,                                                       # G43-1a, G43-2a
            "entered_by": x.entered_by_name, "entered_at": x.created_at.isoformat(), "can_delete": can_delete}


def _span_json(r, start, end):
    """G48: the dates a rate pays in this payroll, for every screen that shows or limits dates."""
    a, b = r.span(start, end)
    return {"start": a.isoformat(), "end": b.isoformat(), "calendar": r.calendar}


def _fill(f, can_delete):
    """G43-2a: one Isi solar row. "rate" (price per liter) and "amount" are stripped for staff roles."""
    return {"id": str(f.pk), "code": f.code, "date": f.date.isoformat(), "liters": str(f.liters),
            "rate": str(f.price), "amount": str(f.cost.quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
            "tool": f.tool, "note": f.note, "entered_by": f.entered_by_name, "entered_at": f.created_at.isoformat(),
            "can_delete": can_delete}


def recalc_day(org, employee_id, d, calendar):
    """G48: recalc_lines for one date of one rate."""
    recalc_lines(org, employee_id, *(((), [d]) if calendar else ([d],)))


def _rule_words(r):
    """G43-1a: how a rate counts, for the screens: "mulai 2 trip = 1 hari · kurang = ½ hari" or ""."""
    return r.per_day.words(r.unit) if r.per_day else ""


def _people(org, ids, today):
    """The entitled people who still work here (or left in the last OPERATOR_DAYS: their last days), by name."""
    return list(Employee.objects.filter(organization=org, pk__in=list(ids))
                .filter(Q(end_date__isnull=True) | Q(end_date__gte=today - timedelta(days=OPERATOR_DAYS)))
                .exclude(status=Employee.Status.RESIGNED, end_date__isnull=True).order_by("full_name"))


def my_jenis(me, cfg):
    return [r for r in production_rates(cfg).values() if str(me.pk) in r.operators]


def worker_home(me, today):
    org = me.organization
    earliest = today - timedelta(days=OPERATOR_DAYS)
    locked = _locked_ranges(org.id, earliest, today)
    months = set(PayRun.objects.filter(organization=org, status=PayRun.Status.LOCKED, period_end__gte=earliest.replace(day=1))
                 .values_list("period_end__year", "period_end__month"))                       # G48: by calendar month
    shut = lambda r, d: (d.year, d.month) in months if r.calendar else _in(locked, d)
    jenis = []
    for r in my_jenis(me, PayrollSettings.for_org(org)):
        entries = (ProductionEntry.objects.filter(organization=org, code=r.code, date__gte=earliest)
                   .select_related("employee").order_by("-date", "-created_at")[:1500])          # G26-3: a day grid
        jenis.append({"code": r.code, "label": r.label, "unit": r.entry_unit, "ask_tool": r.ask_tool,   # G43-1a
                      "shared": r.shared, "routes": [{"code": c, "name": n} for c, n in r.route_list()],   # G43-2a
                      "people": [_emp(e) for e in _people(org, r.eligible, today)],
                      "entries": [_entry(x, not shut(r, x.date)) for x in entries]})
    return {"success": True, "employee": _emp(me), "today": today.isoformat(), "earliest": earliest.isoformat(),
            "jenis": jenis}


def hr_payload(org, cfg, start, end):
    """The Produksi page. G43-1a: "unit" is what is entered (trip); each person's "paid_quantity" in "paid_unit"
    (7,5 hari) and "amount" come from paid_quantities, at his own rate."""
    rates = production_rates(cfg)
    pay = period_pay(org.id, made_rates(cfg), None, start, end)                           # G43-2a: one source
    run = PayRun.objects.filter(organization=org, period_start=start).first()
    locked = bool(run and run.is_locked)
    entries = list(ProductionEntry.objects.filter(span_q(rates, start, end), organization=org)                  # G48
                   .select_related("employee").order_by("-date", "-created_at"))
    ids = {str(x.employee_id) for x in entries} | {i for r in rates.values() for i in r.eligible + r.operators}
    by_id = {str(e.pk): e for e in Employee.objects.filter(organization=org, pk__in=list(ids))}
    jenis = []
    for r in rates.values():
        mine = [x for x in entries if x.code == r.code]
        qty, count = defaultdict(Decimal), defaultdict(int)
        for x in mine:
            qty[str(x.employee_id)] += x.quantity
            count[str(x.employee_id)] += 1
        order = [i for i in r.eligible if i in by_id] + sorted({i for i in qty if i not in r.eligible})
        people = []
        for i in order:
            x = pay.get((i, r.code))
            people.append({"employee": _emp(by_id[i]), "eligible": i in r.eligible, "quantity": str(qty[i]),
                           "paid_quantity": str(x.quantity if x else Decimal("0")),
                           "amount": str(x.amount if x else Decimal("0")), "entries": count[i]})
        people.sort(key=lambda p: (not p["eligible"], p["employee"]["full_name"]))
        total = sum(qty.values(), Decimal("0"))
        jenis.append({"code": r.code, "label": r.label, "unit": r.entry_unit, "rate": str(r.rate),
                      "paid_unit": r.unit, "rule": _rule_words(r), "ask_tool": r.ask_tool,               # G43-1a
                      "shared": r.shared,                                                                 # G43-2a
                      **_span_json(r, start, end),                                                        # G48
                      "share": str(r.share) if r.shared else None,
                      "routes": [{"code": c, "name": n} for c, n in r.route_list()],
                      "operators": [by_id[i].full_name for i in r.operators if i in by_id],
                      "eligible": [_emp(by_id[i]) for i in r.eligible if i in by_id],
                      "people": people, "total_quantity": str(total),
                      "total_amount": str(sum((Decimal(p["amount"]) for p in people), Decimal("0"))),
                      "entries": [_entry(x, not locked) for x in mine]})
    return {"success": True, "period": {"start": start.isoformat(), "end": end.isoformat(), "locked": locked,
                                        "run": {"id": str(run.id), "name": run.name} if run else None},
            "jenis": jenis}


# ── add / delete (phone and HR) ──────────────────────────────────────────────────────────────────────────────────
def _qty_words(q, unit):
    return f"{P.quantity_text(q)} {unit}"


def add_entry(*, org, user, by_name, source, rate, body, today, by_operator, recalc=True):
    """-> (entry, None) or (None, message). G45-2a: recalc=False = the caller recalculates once for many rows."""
    try:
        d = Date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        return None, "Pilih tanggalnya."
    emp_id = str(body.get("employee") or "").strip().lower()
    if not P.UUID.fullmatch(emp_id):
        return None, "Pilih karyawannya."
    problem = entry_problem(rate, emp_id, d, today, by_operator)
    if problem:
        return None, problem
    emp = Employee.objects.filter(organization=org, pk=emp_id).first()
    if emp is None:
        return None, "Karyawan tidak ditemukan."
    if rate.calendar and emp.pay_type != Employee.PayType.PIECE and emp.join_date:       # G48: see late_joiners
        end = engine.period_for(d.year, d.month, PayrollSettings.for_org(org).period_start_day)[1]
        if emp.join_date > end:
            return None, (f"{emp.full_name} baru masuk {emp.join_date:%d-%m-%Y}, sesudah periode payroll bulan itu "
                          f"({end:%d-%m-%Y}). Hanya karyawan «Per pekerjaan» yang bisa dibayar di payroll itu.")
    unit = rate.entry_unit                                                               # G43-1a: trip, not hari
    q = P.parse_quantity(body.get("quantity"), unit)
    if not q:
        return None, f"Isi jumlah {unit}, lebih dari 0 (pakai koma untuk desimal, mis. 84,8)."
    ref = re.sub(r"\s+", " ", str(body.get("ref") or "")).strip()
    note = re.sub(r"\s+", " ", str(body.get("note") or "")).strip()
    tool = re.sub(r"\s+", " ", str(body.get("tool") or "")).strip()                       # G43-1a
    if len(ref) > MAX_REF:
        return None, f"No. DO paling panjang {MAX_REF} huruf."
    if len(note) > MAX_NOTE:
        return None, f"Catatan paling panjang {MAX_NOTE} huruf."
    if len(tool) > MAX_TOOL:
        return None, f"Alat / kendaraan paling panjang {MAX_TOOL} huruf."
    if rate.ask_tool and not tool:
        return None, f"Isi alat / kendaraan untuk {rate.label}, mis. Fuso BP 8850 BU."
    route = ""
    if rate.shared:                                                                      # G43-2a: the fare comes from it
        route = str(body.get("route") or "").strip()
        names = dict(rate.route_list())
        if route not in names:
            return None, f"Pilih rutenya (ongkos per trip diatur di Pengaturan payroll → {rate.label})."
        if rate.route_on(route, d) is None:
            first = min(r.start for r in rate.routes if r.code == route)
            return None, f"Ongkos {names[route]} baru berlaku mulai {first:%d-%m-%Y}."
    if date_locked(org.id, d, rate.calendar):                                            # G48
        return None, LOCKED
    with transaction.atomic():
        if ref:
            same = (ProductionEntry.objects.select_for_update().filter(organization=org, code=rate.code, ref__iexact=ref)
                    .select_related("employee").first())
            if same:
                return None, f"No. {ref} sudah dicatat: {same.employee.full_name}, {same.date:%d-%m-%Y}."
        x = ProductionEntry.objects.create(organization=org, employee=emp, code=rate.code, date=d, quantity=q,
                                           unit=unit, ref=ref, note=note, tool=tool, route=route, source=source,
                                           entered_by=user if getattr(user, "is_authenticated", False) else None,
                                           entered_by_name=by_name[:120])
        record_audit(organization=org, actor=user, action="payroll.production_add", target=x,
                     summary=f"{rate.label} {emp.full_name} {d:%d-%m-%Y}: {_qty_words(q, unit)}"
                             f"{f' {dict(rate.route_list())[route]}' if route else ''}"
                             f"{f' (No. {ref})' if ref else ''}{f', {tool}' if tool else ''}, dicatat {by_name}",
                     after={"code": rate.code, "date": d.isoformat(), "employee": str(emp.pk), "quantity": str(q),
                            "unit": unit, "ref": ref, "note": note, "tool": tool, "route": route, "source": source})
        if recalc:
            recalc_day(org, emp.pk, d, rate.calendar)
    return x, None


def _orphan_fix(org, employee_id, code, d, leaving=None):
    """G43-1a: HR's count for that date when no entry is left for it once `leaving` (an entry id) goes, else None.
    Nothing left to count -> the count goes too (the caller deletes it)."""
    rest = ProductionEntry.objects.filter(organization=org, employee_id=employee_id, code=code, date=d)
    if leaving is not None:
        rest = rest.exclude(pk=leaving)
    if rest.exists():
        return None
    return ProductionDayFix.objects.filter(organization=org, employee_id=employee_id, code=code, date=d).first()


def remove_entry(*, org, user, by_name, x):
    """-> None or the message why not."""
    calendar = is_calendar(PayrollSettings.for_org(org), x.code)                         # G48
    if date_locked(org.id, x.date, calendar):
        return LOCKED
    with transaction.atomic():
        before = {"code": x.code, "date": x.date.isoformat(), "employee": str(x.employee_id),
                  "quantity": str(x.quantity), "unit": x.unit, "ref": x.ref, "note": x.note, "tool": x.tool,
                  "entered_by": x.entered_by_name}
        summary = f"{x.employee.full_name} {x.date:%d-%m-%Y}: {_qty_words(x.quantity, x.unit)} ({x.code}) dihapus oleh {by_name}"
        fix = _orphan_fix(org, x.employee_id, x.code, x.date, leaving=x.pk)                 # G43-1a
        if fix:
            summary += f"; hitungan HR tanggal itu ({P.quantity_text(fix.value)}) ikut dihapus"
            before["day_fix"] = {"value": str(fix.value), "reason": fix.reason}
        record_audit(organization=org, actor=user, action="payroll.production_delete", target=x,
                     summary=summary, before=before)
        emp_id, d = x.employee_id, x.date
        x.delete()
        if fix:
            fix.delete()
        recalc_day(org, emp_id, d, calendar)
    return None


# ── G26-3: "Isi per hari" — one date, every entitled person, the day's quantity each (DKCB's TM sheet) ─────────
MAX_DAY_ROWS = 300


def plan_day(current, wanted):
    """What saving a day changes. Pure.

    current: {employee_id: [(entry_id, quantity, ref), ...]} for that rate and date
    wanted:  {employee_id: Decimal}  the day's quantity each (0 = nothing)
    -> (actions, problems)
       actions:  ("add", emp, q) | ("change", emp, entry_id, old, q) | ("delete", emp, entry_id, old)
       problems: [(emp, message)]  a person whose day is several tickets or has a No. DO: the grid never
                 rewrites those (their detail would be lost); they are changed one by one in the list.
    A row equal to what is there already changes nothing.
    """
    actions, problems = [], []
    for emp, q in wanted.items():
        have = current.get(emp, [])
        if q == sum((x[1] for x in have), Decimal("0")):
            continue
        if not have:
            actions.append(("add", emp, q))
        elif len(have) == 1 and not have[0][2]:
            x_id, old = have[0][0], have[0][1]
            actions.append(("delete", emp, x_id, old) if q == 0 else ("change", emp, x_id, old, q))
        else:
            what = f"{len(have)} catatan" if len(have) > 1 else "catatan dengan No. DO"
            problems.append((emp, f"sudah ada {what} di tanggal itu: ubah satu per satu di daftar."))
    return actions, problems


def save_day(*, org, user, by_name, source, rate, body, today, by_operator):
    """-> (number of changes, None, []) or (None, message, [messages])."""
    try:
        d = Date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        return None, "Pilih tanggalnya.", []
    if rate.ask_tool or rate.shared:                                                     # G43-1a, G43-2a
        msg = (f"{rate.label} dicatat satu per satu (dengan rute), bukan isi per hari." if rate.shared
               else f"{rate.label} dicatat satu per satu (dengan alat / kendaraan), bukan isi per hari.")
        return None, msg, [msg]
    unit = rate.entry_unit
    rows = body.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_DAY_ROWS:
        return None, "Tidak ada yang diubah.", []
    ids = [str((r or {}).get("employee") or "").strip().lower() for r in rows]
    if any(not P.UUID.fullmatch(i) for i in ids) or len(set(ids)) != len(ids):
        return None, "Ada baris yang tidak dikenal. Muat ulang halaman.", []
    names = {str(e.pk): e for e in Employee.objects.filter(organization=org, pk__in=ids)}
    errors, wanted = [], {}
    for i, r in zip(ids, rows):
        e = names.get(i)
        if e is None:
            errors.append("Ada karyawan yang tidak dikenal. Muat ulang halaman.")
            continue
        problem = entry_problem(rate, i, d, today, by_operator)
        q = P.parse_quantity(r.get("quantity"), unit)
        if problem:
            errors.append(f"{e.full_name}: {problem}")
        elif q is None:
            errors.append(f"{e.full_name}: \"{r.get('quantity')}\" bukan jumlah {unit} (pakai koma, mis. 7,5).")
        else:
            wanted[e.pk] = q
    if errors:
        return None, errors[0], errors[:30]
    if date_locked(org.id, d, rate.calendar):                                            # G48
        return None, LOCKED, [LOCKED]
    with transaction.atomic():
        have = defaultdict(list)
        for x in (ProductionEntry.objects.select_for_update()
                  .filter(organization=org, code=rate.code, date=d, employee_id__in=list(wanted)).order_by("created_at")):
            have[x.employee_id].append((x.pk, x.quantity, x.ref))
        actions, problems = plan_day(have, wanted)
        if problems:
            msgs = [f"{names[str(emp)].full_name}: {m}" for emp, m in problems]
            return None, msgs[0], msgs
        by_pk = {x.pk: x for x in ProductionEntry.objects.filter(pk__in=[a[2] for a in actions if a[0] != "add"])}
        day = f"{d:%d-%m-%Y}"
        for a in actions:
            emp = names[str(a[1])]
            if a[0] == "add":
                x = ProductionEntry.objects.create(organization=org, employee=emp, code=rate.code, date=d, quantity=a[2],
                                                   unit=unit, source=source, entered_by_name=by_name[:120],
                                                   entered_by=user if getattr(user, "is_authenticated", False) else None)
                record_audit(organization=org, actor=user, action="payroll.production_add", target=x,
                             summary=f"{rate.label} {emp.full_name} {day}: {_qty_words(a[2], unit)}, dicatat {by_name} "
                                     f"(isi per hari)",
                             after={"code": rate.code, "date": d.isoformat(), "employee": str(emp.pk),
                                    "quantity": str(a[2]), "unit": unit, "source": source})
            elif a[0] == "change":
                x = by_pk[a[2]]
                x.quantity = a[4]
                x.save(update_fields=["quantity"])
                record_audit(organization=org, actor=user, action="payroll.production_change", target=x,
                             summary=f"{rate.label} {emp.full_name} {day}: {_qty_words(a[3], unit)} -> "
                                     f"{_qty_words(a[4], unit)}, diubah {by_name}",
                             before={"quantity": str(a[3])}, after={"quantity": str(a[4])})
            else:
                x = by_pk[a[2]]
                fix = _orphan_fix(org, emp.pk, rate.code, d, leaving=x.pk)                    # G43-1a
                record_audit(organization=org, actor=user, action="payroll.production_delete", target=x,
                             summary=f"{rate.label} {emp.full_name} {day}: {_qty_words(a[3], unit)} dihapus oleh "
                                     f"{by_name} (isi per hari)",
                             before={"code": x.code, "date": d.isoformat(), "employee": str(emp.pk),
                                     "quantity": str(x.quantity), "unit": x.unit, "entered_by": x.entered_by_name})
                x.delete()
                if fix:
                    fix.delete()
        for emp_id in {a[1] for a in actions}:
            recalc_day(org, emp_id, d, rate.calendar)
    return len(actions), None, []


# ── G43-2a: Isi solar (the fuel log of a bagi hasil rate) ───────────────────────────────────────────────────────
MAX_FUEL_LITERS = Decimal("2000")


def add_fill(*, org, user, by_name, rate, body, today, recalc=True):                    # G45-2a: recalc
    """-> (FuelFill, None) or (None, message)."""
    if not rate.shared:
        return None, f"{rate.label} bukan bagi hasil kendaraan: tidak ada isi solar."
    try:
        d = Date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        return None, "Pilih tanggal isi solar."
    if d > today:
        return None, "Tanggalnya belum lewat."
    emp_id = str(body.get("employee") or "").strip().lower()
    if not P.UUID.fullmatch(emp_id):
        return None, "Pilih karyawannya."
    if emp_id not in rate.eligible:
        return None, f"Karyawan itu tidak ada di daftar yang berhak menerima {rate.label}."
    emp = Employee.objects.filter(organization=org, pk=emp_id).first()
    if emp is None:
        return None, "Karyawan tidak ditemukan."
    liters = P.parse_quantity(body.get("liters"), "L")
    if not liters or liters > MAX_FUEL_LITERS:
        return None, "Isi jumlah liter, lebih dari 0 (pakai koma untuk desimal, mis. 72,5)."
    raw_price = body.get("price")
    price = rate.fuel_price if raw_price in (None, "") else P._rupiah_number(raw_price)
    if price is None or price <= 0 or price > P.MAX_RATE or price != price.quantize(P.CENT):
        return None, "Isi harga solar per liter dalam rupiah, mis. 18.500."
    tool = re.sub(r"\s+", " ", str(body.get("tool") or "")).strip()
    note = re.sub(r"\s+", " ", str(body.get("note") or "")).strip()
    if len(tool) > MAX_TOOL:
        return None, f"Kendaraan paling panjang {MAX_TOOL} huruf."
    if len(note) > MAX_NOTE:
        return None, f"Catatan paling panjang {MAX_NOTE} huruf."
    if date_locked(org.id, d, rate.calendar):                                            # G48
        return None, LOCKED
    with transaction.atomic():
        f = FuelFill.objects.create(organization=org, employee=emp, code=rate.code, date=d, liters=liters,
                                    price=price.quantize(P.CENT), tool=tool, note=note, entered_by_name=by_name[:120],
                                    entered_by=user if getattr(user, "is_authenticated", False) else None)
        record_audit(organization=org, actor=user, action="payroll.fuel_add", target=f,
                     summary=f"{rate.label} {emp.full_name} {d:%d-%m-%Y}: isi solar {P.quantity_text(liters)} L x "
                             f"{rp(price)} = {rp(f.cost)}{f', {tool}' if tool else ''}, dicatat {by_name}",
                     after={"code": rate.code, "date": d.isoformat(), "employee": str(emp.pk), "liters": str(liters),
                            "price": str(price), "tool": tool, "note": note})
        if recalc:
            recalc_day(org, emp.pk, d, rate.calendar)
    return f, None


def remove_fill(*, org, user, by_name, f):
    """-> None or the message why not."""
    calendar = is_calendar(PayrollSettings.for_org(org), f.code)                         # G48
    if date_locked(org.id, f.date, calendar):
        return LOCKED
    with transaction.atomic():
        record_audit(organization=org, actor=user, action="payroll.fuel_delete", target=f,
                     summary=f"{f.employee.full_name} {f.date:%d-%m-%Y}: isi solar {P.quantity_text(f.liters)} L "
                             f"({f.code}) dihapus oleh {by_name}",
                     before={"code": f.code, "date": f.date.isoformat(), "employee": str(f.employee_id),
                             "liters": str(f.liters), "price": str(f.price), "tool": f.tool, "note": f.note,
                             "entered_by": f.entered_by_name})
        emp_id, d = f.employee_id, f.date
        f.delete()
        recalc_day(org, emp_id, d, calendar)
    return None


# ── G43-1a: HR counts one date by hand («Jadi hari» rates) ───────────────────────────────────────────────────────
def parse_day_value(raw, two=False):
    """"1" / "0,5" / "0.5" / "½" / "0" -> Decimal from P.DAY_VALUES; "" or None -> None (back to the rule);
    anything else -> False. G48: two = also "2", for a «Hari kerja» rate with extra_over."""
    if raw is None or str(raw).strip() == "":
        return None
    text = str(raw).strip().replace("½", "0,5").replace(" ", "").lower().removesuffix("hari")
    q = P.parse_quantity(text)
    return q.normalize() if q is not None and (q in P.DAY_VALUES or two and q == P.TWO) else False


def set_day_fix(*, org, user, by_name, rate, body, recalc=True):                         # G45-2a: recalc
    """-> (message, None) or (None, the problem). HR's own count for one person, one date, one «Jadi hari» rate.
    The same value as the rule removes HR's count (the date simply follows the rule again).
    G43-2a: also a «Hari kerja» rate: 1 adds a date (uang makan on a day without a trip, «klaim uang makan»), 0 takes
    one away; the rule there = whether the rates it counts have a counted day on that date."""
    if rate.per_day is None and not rate.counted:
        return None, f"{rate.label} dihitung apa adanya; hanya tarif «Jadi hari» yang bisa diubah per tanggal."
    try:
        d = Date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        return None, "Pilih tanggalnya."
    emp_id = str(body.get("employee") or "").strip().lower()
    emp = Employee.objects.filter(organization=org, pk=emp_id).first() if P.UUID.fullmatch(emp_id) else None
    if emp is None:
        return None, "Karyawan tidak ditemukan."
    two = rate.extra_over is not None                                                    # G48
    value = parse_day_value(body.get("value"), two)
    if value is False or (rate.counted and value not in (None, P.ONE, P.ZERO, *([P.TWO] if two else []))):
        return None, (f"Pilih {'2 atau ' if two else ''}1 {rate.unit} (dihitung) atau 0 (tidak dihitung)." if rate.counted
                      else f"Pilih 1 {rate.unit}, ½ {rate.unit}, atau 0.")
    if rate.counted and str(emp.pk) not in rate.eligible:
        return None, f"{emp.full_name} tidak ada di daftar yang berhak menerima {rate.label}."
    reason = re.sub(r"\s+", " ", str(body.get("reason") or "")).strip()
    if len(reason) > MAX_REASON:
        return None, f"Alasan paling panjang {MAX_REASON} huruf."
    if date_locked(org.id, d, rate.calendar):                                            # G48
        return None, LOCKED
    if rate.counted:                                                                     # G43-2a
        sources = {c: r for c, r in made_rates(PayrollSettings.for_org(org)).items() if c in rate.from_codes}
        base = paid_quantities(org.id, sources, [emp.pk], d, d)
        rule = P.ZERO
        if any(d in p.days for p in base.values()):                                      # G48: 1, or 2 above extra_over
            rule = rate.workday(sum((p.recorded for p in base.values()), Decimal("0")))
        recorded = "ada catatan hari itu" if rule else "tanpa catatan hari itu"
    else:
        total = (ProductionEntry.objects.filter(organization=org, employee=emp, code=rate.code, date=d)
                 .aggregate(q=Sum("quantity"))["q"])
        if not total:
            return None, f"Belum ada catatan {rate.label} {emp.full_name} tanggal {d:%d-%m-%Y}. Catat dulu, baru diubah."
        rule = rate.per_day.value(total)
        recorded = _qty_words(total, rate.per_day.unit)
    if value is not None and value != rule and not reason:          # G43-1a-1: back to the rule needs no reason
        return None, ("Tulis alasannya, mis. «klaim uang makan, menunggu muatan»." if rate.counted
                      else "Tulis alasannya, mis. «hari pertama, 1 trip dihitung 1 hari (disetujui Pak Anthony)».")
    day = f"{d:%d-%m-%Y}"
    with transaction.atomic():
        fix = (ProductionDayFix.objects.select_for_update()
               .filter(organization=org, employee=emp, code=rate.code, date=d).first())
        old = fix.value if fix else None
        if value is None or value == rule:
            if fix is None:
                return f"{emp.full_name} {day}: sudah mengikuti aturan ({P.quantity_text(rule)} {rate.unit}).", None
            record_audit(organization=org, actor=user, action="payroll.production_day_fix", target=fix,
                         summary=f"{rate.label} {emp.full_name} {day}: kembali ke aturan, {recorded} = "
                                 f"{P.quantity_text(rule)} {rate.unit} (sebelumnya diubah HR: {P.quantity_text(old)}), "
                                 f"oleh {by_name}",
                         before={"value": str(old), "reason": fix.reason}, after={"value": None})
            fix.delete()
            message = f"{emp.full_name} {day}: kembali ke aturan ({P.quantity_text(rule)} {rate.unit})."
        else:
            if fix is None:
                fix = ProductionDayFix(organization=org, employee=emp, code=rate.code, date=d)
            fix.value, fix.reason, fix.set_by_name = value, reason, by_name[:120]
            fix.set_by = user if getattr(user, "is_authenticated", False) else None
            fix.save()
            record_audit(organization=org, actor=user, action="payroll.production_day_fix", target=fix,
                         summary=f"{rate.label} {emp.full_name} {day}: {recorded} dihitung {P.quantity_text(value)} "
                                 f"{rate.unit} (aturan: {P.quantity_text(rule)}), alasan: {reason}, oleh {by_name}",
                         before={"value": str(old) if old is not None else None},
                         after={"value": str(value), "reason": reason, "rule": str(rule)})
            message = f"{emp.full_name} {day}: dihitung {P.quantity_text(value)} {rate.unit}."
        if recalc:
            recalc_day(org, emp.pk, d, rate.calendar)
    return message, None


# ── G43-1a: «Per karyawan» — one person's period, the way his paper rekapan reads ────────────────────────────────
def person_choices(org, rates, start, end):
    """Everyone with a made rate (eligible) or an entry in the period, by name."""
    ids = {i for r in rates.values() for i in r.eligible}
    ids |= {str(i) for i in ProductionEntry.objects.filter(span_q(rates, start, end), organization=org)          # G48
            .values_list("employee_id", flat=True)}
    return list(Employee.objects.filter(organization=org, pk__in=list(ids)).order_by("full_name"))


def signatures_of(cfg):
    """G43-3a: the boxes under «Cetak rekapan» and its Excel (rekap_signatures.py); [] = none."""
    from .rekap_signatures import safe
    return safe(getattr(cfg, "rekap_signatures", None))


def person_payload(org, cfg, emp, start, end):
    """Every entry of one person in the period with what each date counts, a summary per rate, and his payroll line.
    Money keys (rate, amount, net_amount, loan_deduction) are stripped for staff roles by NoMoneyForStaff."""
    rates = made_rates(cfg)
    run = PayRun.objects.filter(organization=org, period_start=start).first()
    locked = bool(run and run.is_locked)
    choices = person_choices(org, rates, start, end)
    out = {"success": True, "period": {"start": start.isoformat(), "end": end.isoformat(), "locked": locked,
                                       "run": {"id": str(run.id), "name": run.name} if run else None},
           "people": [{**_emp(e), "position": e.position} for e in choices], "person": None,
           "signatures": signatures_of(cfg)}                                             # G43-3a
    if emp is None:
        return out
    eid = str(emp.pk)
    entries = list(ProductionEntry.objects.filter(span_q(rates, start, end), organization=org, employee=emp)     # G48
                   .select_related("employee").order_by("date", "created_at"))
    fixes = {(f.code, f.date): f for f in ProductionDayFix.objects.filter(span_q(rates, start, end),
                                                                          organization=org, employee=emp)}
    pay = period_pay(org.id, rates, [emp.pk], start, end)                                 # G43-2a: one source
    paid = {k: x.paid for k, x in pay.items() if x.paid is not None}
    totals_by_day = defaultdict(Decimal)
    for x in entries:
        totals_by_day[(x.code, x.date)] += x.quantity
    days = []
    for (code, d), total in sorted(totals_by_day.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        r = rates[code]
        f = fixes.get((code, d))
        rule = r.per_day.value(total) if r.per_day else total
        c2 = lambda v: str(Decimal(v).quantize(P.CENT))                                   # "0.50", "1.00", "4.00"
        days.append({"code": code, "date": d.isoformat(), "recorded": c2(total), "rule": c2(rule),
                     "value": c2(day_value(r, total, f.value if f else None)), "unit": r.unit,
                     "can_fix": bool(r.per_day) and not locked,
                     "fix": {"reason": f.reason, "by": f.set_by_name, "at": f.updated_at.isoformat()} if f else None})
    by_day = {(eid, c, d): q for (c, d), q in totals_by_day.items()}                       # G48: as count_period's
    # G43-2a: «Hari kerja» dates — counted from other rates, or added / taken away by HR
    for code, r in rates.items():
        if not r.counted or eid not in r.eligible:
            continue
        base = set().union(*[paid[(eid, c)].days for c in r.from_codes if (eid, c) in paid])
        mine = paid.get((eid, code))
        for d in sorted(base | (mine.days if mine else set()) | {fd for (fc, fd) in fixes if fc == code}):
            f = fixes.get((code, d))
            rule = r.workday(worked_on(r, by_day, eid, d)) if d in base else P.ZERO                   # G48: 1 or 2
            value = P.ZERO if not (mine and d in mine.days) else f.value if f else rule
            days.append({"code": code, "date": d.isoformat(), "recorded": "", "unit": r.unit,
                         "rule": str(Decimal(rule).quantize(P.CENT)),
                         "value": str(Decimal(value).quantize(P.CENT)), "can_fix": not locked,
                         "fix": {"reason": f.reason, "by": f.set_by_name, "at": f.updated_at.isoformat()} if f else None})
    days.sort(key=lambda x: (x["date"], x["code"]))
    summary, total_amount = [], Decimal("0")
    for code, r in rates.items():
        x = pay.get((eid, code))
        if eid not in r.eligible and not x:
            continue
        p = (x.paid if x else None) or Paid()
        amt = x.amount if x else Decimal("0")
        total_amount += amt
        row = {"code": code, "label": r.label, "source": r.source, "unit": r.unit,
               "entry_unit": r.entry_unit, "rule": _rule_words(r), "ask_tool": r.ask_tool,
               "from": [rates[c].label for c in r.from_codes if c in rates], **_span_json(r, start, end),        # G48
               "extra_over": str(r.extra_over) if r.extra_over is not None else None, "twice": p.twice,
               "eligible": eid in r.eligible,
               "recorded": str(p.recorded), "quantity": str(p.quantity), "days": len(p.days), "amount": str(amt)}
        if r.shared:                                                                      # G43-2a: no rate per unit
            s = (x.share if x else None) or Share()
            row.update(share=str(r.share), fares_amount=str(s.fares), fuel_amount=str(s.fuel_cost),
                       net_amount=str(s.net), fuel_liters=str(s.fuel_liters), route_liters=str(s.route_liters),
                       unpriced=s.unpriced, fuel_price_rate=str(r.fuel_price),
                       routes=[{"code": c, "name": n} for c, n in r.route_list()])
        else:
            rate = r.rate_for(eid)
            row.update(rate=str(rate), own_rate=rate != r.rate)
        summary.append(row)
    fills = list(FuelFill.objects.filter(span_q({c: r for c, r in rates.items() if r.shared}, start, end),       # G48
                                         organization=org, employee=emp).order_by("date", "created_at"))
    line = (PayRunLine.objects.filter(run=run, employee=emp).first() if run else None)
    loan = sum((Decimal(x.get("amount") or 0) for x in ((line.result or {}).get("deductions") or [])
                if x.get("code") == "loan"), Decimal("0")) if line else None
    out["person"] = {**_emp(emp), "position": emp.position,
                     "entries": [_entry(x, not locked) for x in entries], "days": days, "summary": summary,
                     "fuel": [_fill(f, not locked) for f in fills],                                       # G43-2a
                     "total_amount": str(total_amount),
                     "payroll": ({"line_id": str(line.id), "net_amount": str(line.net), "loan_deduction": str(loan)}
                                 if line else None)}
    return out


def _period_of(request, cfg):
    """The period of ?month=YYYY-MM (the one ending in that month), else the one holding today."""
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(request.query_params.get("month") or ""))
    if m and 1 <= int(m.group(2)) <= 12:
        return engine.period_for(int(m.group(1)), int(m.group(2)), cfg.period_start_day)
    return period_containing(timezone.localdate(), cfg.period_start_day)


def _day_message(n, d):
    return f"Tersimpan: {n} perubahan untuk {d}." if n else "Tidak ada yang berubah."


def _user_name(user):
    return getattr(user, "full_name", "") or getattr(user, "email", "") or "HR"


def _bad(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "message": message}, status=code)


def _me(request):
    from apps.attendance.views import NOT_AN_EMPLOYEE, _my_employee
    me = _my_employee(request.user)
    return me, (None if me is not None else _bad(NOT_AN_EMPLOYEE, status.HTTP_403_FORBIDDEN))


# ── views: the operator's phone ─────────────────────────────────────────────────────────────────────────────────
class ProductionHomeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, refused = _me(request)
        if refused:
            return refused
        if request.query_params.get("brief"):
            return Response({"success": True, "jenis": len(my_jenis(me, PayrollSettings.for_org(me.organization)))})
        return Response(worker_home(me, timezone.localdate()))

    def post(self, request):
        me, refused = _me(request)
        if refused:
            return refused
        mine = {r.code: r for r in my_jenis(me, PayrollSettings.for_org(me.organization))}
        if not mine:
            return _bad(NOT_OPERATOR, status.HTTP_403_FORBIDDEN)
        body = request.data if isinstance(request.data, dict) else {}
        rate = mine.get(str(body.get("code") or ""))
        if rate is None:
            return _bad(NOT_YOUR_JENIS, status.HTTP_403_FORBIDDEN)
        today = timezone.localdate()
        x, problem = add_entry(org=me.organization, user=request.user, by_name=me.full_name,
                               source=ProductionEntry.Source.PHONE, rate=rate, body=body, today=today, by_operator=True)
        if problem:
            return _bad(problem)
        out = worker_home(me, today)
        out["message"] = f"Tersimpan: {x.employee.full_name}, {x.date:%d-%m-%Y}, {_qty_words(x.quantity, x.unit)}."
        return Response(out, status=status.HTTP_201_CREATED)


class ProductionDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me(request)
        if refused:
            return refused
        mine = {r.code for r in my_jenis(me, PayrollSettings.for_org(me.organization))}
        if not mine:
            return _bad(NOT_OPERATOR, status.HTTP_403_FORBIDDEN)
        x = get_object_or_404(ProductionEntry.objects.select_related("employee"), pk=pk, organization_id=me.organization_id)
        if x.code not in mine:
            return _bad(NOT_YOUR_JENIS, status.HTTP_403_FORBIDDEN)
        today = timezone.localdate()
        if x.date < today - timedelta(days=OPERATOR_DAYS):
            return _bad(f"Lebih dari {OPERATOR_DAYS} hari: hubungi HR.")
        problem = remove_entry(org=me.organization, user=request.user, by_name=me.full_name, x=x)
        if problem:
            return _bad(problem)
        out = worker_home(me, today)
        out["message"] = "Catatan dihapus."
        return Response(out)


# ── views: HR ────────────────────────────────────────────────────────────────────────────────────────────────────
class HrProductionView(NoMoneyForStaff, APIView):
    """G38-3: Staf HR reads the quantities (rates and rupiah stripped, money.py); adding stays with HR."""
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        org = request.hr_org
        cfg = PayrollSettings.for_org(org)
        month = str(request.query_params.get("month") or "")
        m = re.fullmatch(r"(\d{4})-(\d{2})", month)
        if m and 1 <= int(m.group(2)) <= 12:
            start, end = engine.period_for(int(m.group(1)), int(m.group(2)), cfg.period_start_day)
        else:
            start, end = period_containing(timezone.localdate(), cfg.period_start_day)
        data = hr_payload(org, cfg, start, end)
        if access.level(request, "produksi") != access.EDIT:     # G38-3 / G39-0: only «Ubah» deletes
            for j in data["jenis"]:
                for x in j["entries"]:
                    x["can_delete"] = False
        return Response(data)

    def post(self, request):
        org = request.hr_org
        body = request.data if isinstance(request.data, dict) else {}
        rate = production_rates(PayrollSettings.for_org(org)).get(str(body.get("code") or ""))
        if rate is None:
            return _bad("Jenis itu tidak diisi lewat Produksi. Atur di Pengaturan payroll.")
        mine = own_problem(request, body.get("employee"))                     # G39-0: a staff role, never her own
        if mine:
            return _bad(mine, status.HTTP_403_FORBIDDEN)
        x, problem = add_entry(org=org, user=request.user, by_name=_user_name(request.user),
                               source=ProductionEntry.Source.HR, rate=rate, body=body, today=timezone.localdate(),
                               by_operator=False)
        if problem:
            return _bad(problem)
        return Response({"success": True, "id": str(x.pk),
                         "message": f"Tersimpan: {x.employee.full_name}, {x.date:%d-%m-%Y}, {_qty_words(x.quantity, x.unit)}."},
                        status=status.HTTP_201_CREATED)


class ProductionDayView(APIView):
    """G26-3: the operator saves one date for every entitled person at once."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _me(request)
        if refused:
            return refused
        mine = {r.code: r for r in my_jenis(me, PayrollSettings.for_org(me.organization))}
        if not mine:
            return _bad(NOT_OPERATOR, status.HTTP_403_FORBIDDEN)
        body = request.data if isinstance(request.data, dict) else {}
        rate = mine.get(str(body.get("code") or ""))
        if rate is None:
            return _bad(NOT_YOUR_JENIS, status.HTTP_403_FORBIDDEN)
        today = timezone.localdate()
        n, problem, errors = save_day(org=me.organization, user=request.user, by_name=me.full_name,
                                      source=ProductionEntry.Source.PHONE, rate=rate, body=body, today=today,
                                      by_operator=True)
        if problem:
            return Response({"success": False, "message": problem, "errors": errors}, status=status.HTTP_400_BAD_REQUEST)
        out = worker_home(me, today)
        out["message"] = _day_message(n, f"{Date.fromisoformat(body['date']):%d-%m-%Y}")
        return Response(out)


class HrProductionDayView(NoMoneyForStaff, APIView):
    """G26-3: HR saves one date for every entitled person at once (any past date).
    G39-0: a staff role with Produksi «Ubah» too (organizations/access.py), never with her own row."""
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        body = request.data if isinstance(request.data, dict) else {}
        rate = production_rates(PayrollSettings.for_org(org)).get(str(body.get("code") or ""))
        if rate is None:
            return _bad("Jenis itu tidak diisi lewat Produksi. Atur di Pengaturan payroll.")
        rows = body.get("rows") if isinstance(body.get("rows"), list) else []
        mine = own_problem(request, *[(r or {}).get("employee") for r in rows if isinstance(r, dict)])   # G39-0
        if mine:
            return _bad(mine, status.HTTP_403_FORBIDDEN)
        n, problem, errors = save_day(org=org, user=request.user, by_name=_user_name(request.user),
                                      source=ProductionEntry.Source.HR, rate=rate, body=body,
                                      today=timezone.localdate(), by_operator=False)
        if problem:
            return Response({"success": False, "message": problem, "errors": errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"success": True, "changed": n,
                         "message": _day_message(n, f"{Date.fromisoformat(body['date']):%d-%m-%Y}")})


class HrProductionPersonView(NoMoneyForStaff, APIView):
    """G43-1a: «Per karyawan». Staf HR with Produksi reads it without rupiah (money.py).
    G43-1b: ?download=xlsx (not ?format=, which DRF keeps for itself): the Excel rekapan; without rupiah for staff."""
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        org = request.hr_org
        cfg = PayrollSettings.for_org(org)
        start, end = _period_of(request, cfg)
        emp_id = str(request.query_params.get("employee") or "").strip().lower()
        emp = Employee.objects.filter(organization=org, pk=emp_id).first() if P.UUID.fullmatch(emp_id) else None
        if emp_id and emp is None:
            return _bad("Karyawan tidak ditemukan.", status.HTTP_404_NOT_FOUND)
        data = person_payload(org, cfg, emp, start, end)
        if request.query_params.get("download") == "xlsx":                                   # G43-1b
            if emp is None:
                return _bad("Pilih karyawannya dulu.")
            from django.http import HttpResponse
            from apps.organizations.permissions import is_staff
            from . import production_book
            r = HttpResponse(production_book.workbook(data, money=not is_staff(request)),
                             content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            r["Content-Disposition"] = f'attachment; filename="{production_book.filename(data["person"], data["period"])}"'
            return r
        if data["person"] and access.level(request, "produksi") != access.EDIT:
            for x in data["person"]["entries"]:
                x["can_delete"] = False
            for d in data["person"]["days"]:
                d["can_fix"] = False
        return Response(data)


class HrProductionDayFixView(NoMoneyForStaff, APIView):
    """G43-1a: HR counts one date by hand (or back to the rule). A staff role with Produksi «Ubah» too, never her own."""
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        body = request.data if isinstance(request.data, dict) else {}
        rate = made_rates(PayrollSettings.for_org(org)).get(str(body.get("code") or ""))    # G43-2a: + «Hari kerja»
        if rate is None:
            return _bad("Jenis itu tidak dicatat per hari. Atur di Pengaturan payroll.")
        mine = own_problem(request, body.get("employee"))
        if mine:
            return _bad(mine, status.HTTP_403_FORBIDDEN)
        message, problem = set_day_fix(org=org, user=request.user, by_name=_user_name(request.user), rate=rate,
                                       body=body)
        if problem:
            return _bad(problem)
        return Response({"success": True, "message": message})


class HrFuelView(NoMoneyForStaff, APIView):
    """G43-2a: Isi solar. HR (and a staff role with Produksi «Ubah», without rupiah), never for herself."""
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        body = request.data if isinstance(request.data, dict) else {}
        rate = made_rates(PayrollSettings.for_org(org)).get(str(body.get("code") or ""))
        if rate is None or not rate.shared:
            return _bad("Jenis itu bukan bagi hasil kendaraan. Atur di Pengaturan payroll.")
        mine = own_problem(request, body.get("employee"))
        if mine:
            return _bad(mine, status.HTTP_403_FORBIDDEN)
        f, problem = add_fill(org=org, user=request.user, by_name=_user_name(request.user), rate=rate, body=body,
                              today=timezone.localdate())
        if problem:
            return _bad(problem)
        return Response({"success": True, "id": str(f.pk),
                         "message": f"Tersimpan: isi solar {f.employee.full_name}, {f.date:%d-%m-%Y}, "
                                    f"{P.quantity_text(f.liters)} L."}, status=status.HTTP_201_CREATED)


class HrFuelDeleteView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyHR]

    def delete(self, request, pk):
        f = get_object_or_404(FuelFill.objects.select_related("employee"), pk=pk, organization=request.hr_org)
        mine = own_problem(request, f.employee_id)
        if mine:
            return _bad(mine, status.HTTP_403_FORBIDDEN)
        problem = remove_fill(org=request.hr_org, user=request.user, by_name=_user_name(request.user), f=f)
        if problem:
            return _bad(problem)
        return Response({"success": True, "message": "Isi solar dihapus."})


class HrProductionDeleteView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyHR]                     # G39-0: + a staff role with Produksi «Ubah» (access.py)

    def delete(self, request, pk):
        x = get_object_or_404(ProductionEntry.objects.select_related("employee"), pk=pk, organization=request.hr_org)
        mine = own_problem(request, x.employee_id)
        if mine:
            return _bad(mine, status.HTTP_403_FORBIDDEN)
        problem = remove_entry(org=request.hr_org, user=request.user, by_name=_user_name(request.user), x=x)
        if problem:
            return _bad(problem)
        return Response({"success": True, "message": "Catatan dihapus."})
