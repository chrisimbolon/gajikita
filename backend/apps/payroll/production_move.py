# =============================================================================
# === backend/apps/payroll/production_move.py ===
# =============================================================================
"""
G48 (30 Des 2026) — «Pindahkan catatan»: one person's entries of one payroll go from one tarif to another.

Why: two tarif can look alike (the same machine, one for a site that is paid by calendar month), so a period is easily
entered under the wrong one; and a tarif with entries keeps its period, so the entries move to the new tarif instead.
Only the tarif of the entries changes: dates, quantities, vehicles, notes and who entered them stay.

All or nothing, and refused with the reason when it could pay something twice or change a locked payroll:
  both are entered per date in the same unit, neither is bagi hasil (routes and fuel belong to one rate)
  the person is entitled to the new one; a vehicle is there when it asks for one
  no date holds an entry under the new one already, or a day HR counted by hand under the old one
  neither the payroll that pays them now nor the one that will is locked
Moving back is the same action the other way. The open payrolls are recalculated.

  POST /api/hr/production/move/  {employee, from, to, month: "2026-12"}     HR only
"""
import re

from django.db import transaction
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.money import NoMoneyForStaff
from apps.organizations.permissions import IsCompanyHR

from . import engine
from . import piece_rates as P
from . import production as D
from .loans import month_text
from .models import PayrollSettings, ProductionDayFix, ProductionEntry


def pair_problem(old, new, employee_id):
    """Why entries cannot go from rate `old` to rate `new`, or None. Pure."""
    if old is None or new is None:
        return "Pilih tarif yang dicatat per hari."
    if old.code == new.code:
        return "Pilih tarif lain sebagai tujuannya."
    if old.shared or new.shared:
        return "Catatan bagi hasil kendaraan tidak bisa dipindahkan (rute dan solarnya milik tarif itu)."
    if old.entry_unit.lower() != new.entry_unit.lower():
        return f"Satuannya beda: {old.label} dicatat dalam {old.entry_unit}, {new.label} dalam {new.entry_unit}."
    if str(employee_id) not in new.eligible:
        return f"Karyawan itu belum ada di daftar yang berhak menerima {new.label}. Diatur di Pengaturan payroll."
    return None


def move(*, org, user, by_name, emp, old, new, start, end, start_day):
    """The entries `old` pays in the payroll start..end -> `new`. -> (message, None) or (None, the problem)."""
    problem = pair_problem(old, new, emp.pk)
    if problem:
        return None, problem
    a, b = old.span(start, end)
    with transaction.atomic():
        rows = list(ProductionEntry.objects.select_for_update().filter(organization=org, employee=emp, code=old.code,
                                                                       date__gte=a, date__lte=b).order_by("date"))
        if not rows:
            return None, f"Tidak ada catatan {old.label} {emp.full_name} tanggal {a:%d-%m-%Y} s/d {b:%d-%m-%Y}."
        days = sorted({x.date for x in rows})
        words = lambda ds: ", ".join(f"{d:%d-%m-%Y}" for d in sorted(ds)[:5]) + (" …" if len(ds) > 5 else "")
        if any(D.date_locked(org.id, d, r.calendar) for r in (old, new) for d in days):
            return None, D.LOCKED
        there = set(ProductionEntry.objects.filter(organization=org, employee=emp, code=new.code, date__in=days)
                    .values_list("date", flat=True))
        if there:
            return None, (f"{new.label} sudah punya catatan di tanggal {words(there)}. Periksa dulu supaya tidak "
                          f"terhitung dua kali.")
        fixed = set(ProductionDayFix.objects.filter(organization=org, employee=emp, code=old.code, date__in=days)
                    .values_list("date", flat=True))
        if fixed:
            return None, f"Hitungan hari {words(fixed)} diubah HR. Kembalikan ke aturan dulu, lalu pindahkan."
        if new.ask_tool and any(not x.tool for x in rows):
            return None, (f"{new.label} butuh alat / kendaraan. Lengkapi dulu tanggal "
                          f"{words({x.date for x in rows if not x.tool})}.")
        ProductionEntry.objects.filter(pk__in=[x.pk for x in rows]).update(code=new.code, unit=new.entry_unit)
        total = f"{P.quantity_text(sum(x.quantity for x in rows))} {new.entry_unit}"
        record_audit(organization=org, actor=user, action="payroll.production_move", target=emp,
                     summary=f"{emp.full_name}: {len(rows)} catatan ({total}, {days[0]:%d-%m-%Y} s/d {days[-1]:%d-%m-%Y}) "
                             f"dipindahkan dari {old.label} ke {new.label}, oleh {by_name}",
                     before={"code": old.code, "entries": [str(x.pk) for x in rows]}, after={"code": new.code})
        split = [[], []]
        for r in (old, new):
            split[r.calendar] += days
        D.recalc_lines(org, emp.pk, *split)
    paid = {(engine.period_for(d.year, d.month, start_day) if new.calendar else D.period_containing(d, start_day))[1]
            for d in days}
    return (f"{len(rows)} catatan {emp.full_name} ({total}) dipindahkan ke {new.label}, dibayar di payroll "
            f"{' dan '.join(month_text(e) for e in sorted(paid))}."), None


class ProductionMoveView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        body = request.data if isinstance(request.data, dict) else {}
        cfg = PayrollSettings.for_org(org)
        rates = D.production_rates(cfg)
        m = re.fullmatch(r"(\d{4})-(\d{2})", str(body.get("month") or ""))
        if not m or not 1 <= int(m.group(2)) <= 12:
            return D._bad("Bulan tidak dikenal.")
        emp_id = str(body.get("employee") or "").strip().lower()
        emp = Employee.objects.filter(organization=org, pk=emp_id).first() if P.UUID.fullmatch(emp_id) else None
        if emp is None:
            return D._bad("Karyawan tidak ditemukan.")
        start, end = engine.period_for(int(m.group(1)), int(m.group(2)), cfg.period_start_day)
        message, problem = move(org=org, user=request.user, by_name=D._user_name(request.user), emp=emp,
                                old=rates.get(str(body.get("from") or "")), new=rates.get(str(body.get("to") or "")),
                                start=start, end=end, start_day=cfg.period_start_day)
        return D._bad(problem) if problem else Response({"success": True, "message": message})
