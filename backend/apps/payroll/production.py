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
"""
import re
from collections import defaultdict
from datetime import date as Date, timedelta
from decimal import Decimal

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
from .models import PayrollSettings, PayRun, PayRunLine, ProductionEntry

OPERATOR_DAYS = 40
MAX_REF, MAX_NOTE = 40, 200
LOCKED = "Payroll periode itu sudah dikunci HR. Hubungi HR bila perlu diubah."
NOT_OPERATOR = "Anda bukan operator produksi. Diatur HR di Pengaturan payroll."
NOT_YOUR_JENIS = "Anda bukan operator untuk jenis ini."


# ── rules ───────────────────────────────────────────────────────────────────────────────────────────────────────
def production_rates(cfg):
    """{code: PieceRate} of the rates filled through Produksi."""
    return {c: r for c, r in P.by_code(cfg.piece_rates).items() if r.from_production}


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


def production_extras(line, cfg):
    """(slip lines, codes) for a payroll line: one line per Produksi rate with a quantity in the period. `codes` are
    every Produksi code: items typed with them are ignored by payroll, so nothing is paid twice."""
    rates = production_rates(cfg)
    if not rates:
        return (), set()
    run = line.run
    sums = totals(run.organization_id, rates, [line.employee_id], run.period_start, run.period_end)
    extras = []
    for code, r in rates.items():
        q = sums.get((line.employee_id, code))
        if q:
            extras.append(engine.Extra(code, r.label, P.amount(q, r.rate), quantity=q, unit=r.unit, rate=r.rate))
    return tuple(extras), set(rates)


def recalc_lines(org, employee_id, dates):
    """Recalculate the person's line in every open payroll holding one of these dates (locked ones never change)."""
    from .payrun import calculate_line
    cover = Q()
    for d in set(dates):
        cover |= Q(run__period_start__lte=d, run__period_end__gte=d)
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
            "entered_by": x.entered_by_name, "entered_at": x.created_at.isoformat(), "can_delete": can_delete}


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
    jenis = []
    for r in my_jenis(me, PayrollSettings.for_org(org)):
        entries = (ProductionEntry.objects.filter(organization=org, code=r.code, date__gte=earliest)
                   .select_related("employee").order_by("-date", "-created_at")[:1500])          # G26-3: a day grid
        jenis.append({"code": r.code, "label": r.label, "unit": r.unit,
                      "people": [_emp(e) for e in _people(org, r.eligible, today)],
                      "entries": [_entry(x, not _in(locked, x.date)) for x in entries]})
    return {"success": True, "employee": _emp(me), "today": today.isoformat(), "earliest": earliest.isoformat(),
            "jenis": jenis}


def hr_payload(org, cfg, start, end):
    rates = production_rates(cfg)
    run = PayRun.objects.filter(organization=org, period_start=start).first()
    locked = bool(run and run.is_locked)
    entries = list(ProductionEntry.objects.filter(organization=org, code__in=list(rates), date__gte=start,
                                                  date__lte=end).select_related("employee").order_by("-date", "-created_at"))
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
        people = [{"employee": _emp(by_id[i]), "eligible": i in r.eligible, "quantity": str(qty[i]),
                   "amount": str(P.amount(qty[i], r.rate)), "entries": count[i]} for i in order]
        people.sort(key=lambda p: (not p["eligible"], p["employee"]["full_name"]))
        total = sum(qty.values(), Decimal("0"))
        jenis.append({"code": r.code, "label": r.label, "unit": r.unit, "rate": str(r.rate),
                      "operators": [by_id[i].full_name for i in r.operators if i in by_id],
                      "eligible": [_emp(by_id[i]) for i in r.eligible if i in by_id],
                      "people": people, "total_quantity": str(total),
                      "total_amount": str(sum((P.amount(q, r.rate) for q in qty.values()), Decimal("0"))),
                      "entries": [_entry(x, not locked) for x in mine]})
    return {"success": True, "period": {"start": start.isoformat(), "end": end.isoformat(), "locked": locked,
                                        "run": {"id": str(run.id), "name": run.name} if run else None},
            "jenis": jenis}


# ── add / delete (phone and HR) ──────────────────────────────────────────────────────────────────────────────────
def _qty_words(q, unit):
    return f"{P.quantity_text(q)} {unit}"


def add_entry(*, org, user, by_name, source, rate, body, today, by_operator):
    """-> (entry, None) or (None, message)."""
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
    q = P.parse_quantity(body.get("quantity"), rate.unit)
    if not q:
        return None, f"Isi jumlah {rate.unit}, lebih dari 0 (pakai koma untuk desimal, mis. 84,8)."
    ref = re.sub(r"\s+", " ", str(body.get("ref") or "")).strip()
    note = re.sub(r"\s+", " ", str(body.get("note") or "")).strip()
    if len(ref) > MAX_REF:
        return None, f"No. DO paling panjang {MAX_REF} huruf."
    if len(note) > MAX_NOTE:
        return None, f"Catatan paling panjang {MAX_NOTE} huruf."
    if _locked_ranges(org.id, d, d):
        return None, LOCKED
    with transaction.atomic():
        if ref:
            same = (ProductionEntry.objects.select_for_update().filter(organization=org, code=rate.code, ref__iexact=ref)
                    .select_related("employee").first())
            if same:
                return None, f"No. {ref} sudah dicatat: {same.employee.full_name}, {same.date:%d-%m-%Y}."
        x = ProductionEntry.objects.create(organization=org, employee=emp, code=rate.code, date=d, quantity=q,
                                           unit=rate.unit, ref=ref, note=note, source=source,
                                           entered_by=user if getattr(user, "is_authenticated", False) else None,
                                           entered_by_name=by_name[:120])
        record_audit(organization=org, actor=user, action="payroll.production_add", target=x,
                     summary=f"{rate.label} {emp.full_name} {d:%d-%m-%Y}: {_qty_words(q, rate.unit)}"
                             f"{f' (No. {ref})' if ref else ''}, dicatat {by_name}",
                     after={"code": rate.code, "date": d.isoformat(), "employee": str(emp.pk), "quantity": str(q),
                            "unit": rate.unit, "ref": ref, "note": note, "source": source})
        recalc_lines(org, emp.pk, [d])
    return x, None


def remove_entry(*, org, user, by_name, x):
    """-> None or the message why not."""
    if _locked_ranges(org.id, x.date, x.date):
        return LOCKED
    with transaction.atomic():
        record_audit(organization=org, actor=user, action="payroll.production_delete", target=x,
                     summary=f"{x.employee.full_name} {x.date:%d-%m-%Y}: {_qty_words(x.quantity, x.unit)} ({x.code}) "
                             f"dihapus oleh {by_name}",
                     before={"code": x.code, "date": x.date.isoformat(), "employee": str(x.employee_id),
                             "quantity": str(x.quantity), "unit": x.unit, "ref": x.ref, "note": x.note,
                             "entered_by": x.entered_by_name})
        emp_id, d = x.employee_id, x.date
        x.delete()
        recalc_lines(org, emp_id, [d])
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
        q = P.parse_quantity(r.get("quantity"), rate.unit)
        if problem:
            errors.append(f"{e.full_name}: {problem}")
        elif q is None:
            errors.append(f"{e.full_name}: \"{r.get('quantity')}\" bukan jumlah {rate.unit} (pakai koma, mis. 7,5).")
        else:
            wanted[e.pk] = q
    if errors:
        return None, errors[0], errors[:30]
    if _locked_ranges(org.id, d, d):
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
                                                   unit=rate.unit, source=source, entered_by_name=by_name[:120],
                                                   entered_by=user if getattr(user, "is_authenticated", False) else None)
                record_audit(organization=org, actor=user, action="payroll.production_add", target=x,
                             summary=f"{rate.label} {emp.full_name} {day}: {_qty_words(a[2], rate.unit)}, dicatat {by_name} "
                                     f"(isi per hari)",
                             after={"code": rate.code, "date": d.isoformat(), "employee": str(emp.pk),
                                    "quantity": str(a[2]), "unit": rate.unit, "source": source})
            elif a[0] == "change":
                x = by_pk[a[2]]
                x.quantity = a[4]
                x.save(update_fields=["quantity"])
                record_audit(organization=org, actor=user, action="payroll.production_change", target=x,
                             summary=f"{rate.label} {emp.full_name} {day}: {_qty_words(a[3], rate.unit)} -> "
                                     f"{_qty_words(a[4], rate.unit)}, diubah {by_name}",
                             before={"quantity": str(a[3])}, after={"quantity": str(a[4])})
            else:
                x = by_pk[a[2]]
                record_audit(organization=org, actor=user, action="payroll.production_delete", target=x,
                             summary=f"{rate.label} {emp.full_name} {day}: {_qty_words(a[3], rate.unit)} dihapus oleh "
                                     f"{by_name} (isi per hari)",
                             before={"code": x.code, "date": d.isoformat(), "employee": str(emp.pk),
                                     "quantity": str(x.quantity), "unit": x.unit, "entered_by": x.entered_by_name})
                x.delete()
        for emp_id in {a[1] for a in actions}:
            recalc_lines(org, emp_id, [d])
    return len(actions), None, []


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
