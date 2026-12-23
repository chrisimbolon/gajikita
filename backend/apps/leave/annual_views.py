# =============================================================================
# === backend/apps/leave/annual_views.py ===
# =============================================================================
"""
G36-1 (19 Des 2026) — Pengaturan cuti → Jatah cuti tahunan, and the saldo awal. All under /api/hr/leave/.

  GET  annual/               the company's rules, the dates a rule may start, and every worker's saldo awal
  POST annual/rule/          {start, monthly, credit, carry_months, opening, newcomer}. A rule that has not started is
                             changed or moved. G41: credit "period" = the payroll period's first day (kept with the
                             rule: Pengaturan payroll's day when it is saved); opening "zero" = nothing carried;
                             newcomer "monthly" = after 12 months the days just start coming.
                             Once a rule has started, the same start corrects it; another start (1 January, later) is a
                             NEW rule that takes over from that day, and the years before it stay as they were
  POST annual/rule/cancel/   take back the last rule while it has not started yet
  POST annual/opening/       {rows: [{employee, days: {"2026": 4.5 | null}}]}; null = not filled in yet
  GET  preview/?employee=&start=&end=&half=    what a cuti would leave (the paper form)
Everything is audited ("leave.annual_rule", "leave.annual_opening").
"""
from datetime import date as Date

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.models import Organization
from apps.organizations.permissions import IsCompanyHR, IsCompanyStaff, IsCompanyStaffRead   # G38-1, G38-3

from . import annual
from .annual_book import company_rules, dmy, num, open_books, to_rule
from .models import AnnualLeaveOpening, AnnualLeaveRule
from .rules import one_year_after
from .services import tidy_days
from .views import preview

MOST_DAYS = 60                                              # saldo awal per year: a typing mistake, not a real balance


def refuse(message):
    return Response({"success": False, "message": message}, status=status.HTTP_400_BAD_REQUEST)


def begins(r):
    """G41: the first day a rule row counts (its start, or its first payroll period's first day)."""
    return annual.begin(to_rule(r))


def start_choices(rules, today):
    """The dates HR may choose for "Aturan ini mulai" (rules: AnnualLeaveRule rows, oldest first)."""
    last = rules[-1] if rules else None
    before = [r for r in rules if begins(r) <= today]
    if before:                                              # one is running: correct it, or a new one from a 1 January
        januaries = [Date(y, 1, 1) for y in range(today.year, today.year + 3) if Date(y, 1, 1) > before[-1].start]
        return sorted({before[-1].start, *januaries, *([last.start] if last else [])})
    months = [Date(today.year + (today.month - 1 + i) // 12, (today.month - 1 + i) % 12 + 1, 1) for i in range(14)]
    return sorted({*(Date(today.year, m, 1) for m in range(1, today.month)), *months,
                   *([last.start] if last else [])})


def rule_json(r, today):
    return {"start": r.start.isoformat(), "monthly": r.monthly, "credit": r.credit, "carry_months": r.carry_months,
            "opening": r.opening, "newcomer": r.newcomer, "period_day": r.period_day,                  # G41
            "zero_from": r.zero_from.isoformat() if r.zero_from else None,                           # G41c
            "begins": begins(r).isoformat(), "started": begins(r) <= today}


def people(org, first):
    """Who the saldo awal is about: everyone active who was already working when the first rule starts.
    G36-1c: not who has left before that day (his Tanggal Keluar), even while he is still marked Aktif."""
    return (Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE, join_date__lt=first)
            .filter(Q(end_date__isnull=True) | Q(end_date__gte=first))
            .select_related("default_shift", "organization").order_by("full_name"))


def page(org):
    today, rows = timezone.localdate(), list(AnnualLeaveRule.objects.filter(organization=org).order_by("start"))
    from apps.payroll.models import PayrollSettings                                    # G41: the period's first day
    out = {"success": True, "today": today.isoformat(), "rules": [rule_json(r, today) for r in rows],
           "period_day": PayrollSettings.for_org(org).period_start_day,
           "starts": [d.isoformat() for d in start_choices(rows, today)], "years": [], "as_of": None, "people": [],
           "missing": 0}
    company = company_rules(org)
    if not company or not annual.opening_years(company):
        return out
    first, years = company[0].start, annual.opening_years(company)
    staff = list(people(org, annual.begin(company[0])))                                  # G41: who works by then
    given = {}
    for o in AnnualLeaveOpening.objects.filter(organization=org, starts_on=first):
        given.setdefault(o.employee_id, {})[str(o.jar_year)] = tidy_days(o.days)
    books = open_books(org, staff, today)                   # {} until the first rule has started
    for e in staff:
        needs = annual.needs_opening(company, e.join_date)
        book = books.get(e.pk)
        out["people"].append({
            "employee": {"id": str(e.pk), "employee_no": e.employee_no, "full_name": e.full_name},
            "needs": needs, "eligible_from": one_year_after(e.join_date).isoformat(),
            "days": {str(y): given.get(e.pk, {}).get(str(y)) for y in years},
            "left": None if book is None or book.missing else book.free(today),
        })
        out["missing"] += needs and e.pk not in given
    out["years"] = [{"year": y, "until": annual.last_day(company, y).isoformat()} for y in years]
    out["as_of"] = (annual.begin(company[0]) - annual.ONE_DAY).isoformat()
    return out


class AnnualRulesView(APIView):
    permission_classes = [IsCompanyStaffRead]                                    # G38-3: Staf HR reads the rule

    def get(self, request):
        return Response(page(request.hr_org))


class RuleInput(serializers.Serializer):
    start = serializers.DateField()
    monthly = serializers.BooleanField()
    credit = serializers.ChoiceField(choices=AnnualLeaveRule.Credit.choices)
    carry_months = serializers.IntegerField(min_value=0, max_value=annual.MAX_CARRY)
    opening = serializers.ChoiceField(choices=AnnualLeaveRule.Opening.choices, required=False,          # G41
                                      default=AnnualLeaveRule.Opening.CARRY)
    newcomer = serializers.ChoiceField(choices=AnnualLeaveRule.Newcomer.choices, required=False,
                                       default=AnnualLeaveRule.Newcomer.LUMP)


def rule_words(r):
    if r.monthly and r.credit == AnnualLeaveRule.Credit.PERIOD:                                       # G41
        gives = f"1 hari setiap tanggal {r.period_day} (awal periode gaji)" if r.period_day > 1 else "1 hari setiap awal bulan"
    else:
        gives = f"1 hari setiap {'akhir' if r.credit == 'end' else 'awal'} bulan" if r.monthly else "12 hari setiap 1 Januari"
    stays = f"sisa berlaku {r.carry_months} bulan setelah tahunnya" if r.carry_months else "sisa hangus 31 Desember"
    extra = (", sisa sebelumnya tidak dibawa" if r.opening == AnnualLeaveRule.Opening.ZERO else "") + (
        ", karyawan baru: 1 hari setiap bulan setelah 12 bulan" if r.monthly and r.newcomer == AnnualLeaveRule.Newcomer.MONTHLY
        else "")
    return f"mulai {dmy(begins(r))}: {gives}, {stays}{extra}"


def _facts(r):
    return {"start": r.start.isoformat(), "monthly": r.monthly, "credit": r.credit, "carry_months": r.carry_months,
            "opening": r.opening, "newcomer": r.newcomer, "period_day": r.period_day,
            "zero_from": r.zero_from.isoformat() if r.zero_from else None}                            # G41c


class AnnualRuleSaveView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org, today = request.hr_org, timezone.localdate()
        ser = RuleInput(data=request.data)
        if not ser.is_valid():
            return refuse("Periksa pilihan aturan cuti tahunan.")
        v = ser.validated_data
        if v["credit"] == AnnualLeaveRule.Credit.PERIOD and not v["monthly"]:                           # G41
            return refuse("«Awal periode gaji» hanya untuk «1 hari setiap bulan».")
        if not v["monthly"]:                                    # 12 at once: these choices mean nothing, keep them plain
            v["newcomer"] = AnnualLeaveRule.Newcomer.LUMP
        from apps.payroll.models import PayrollSettings
        period_day = (PayrollSettings.for_org(org).period_start_day
                      if v["credit"] == AnnualLeaveRule.Credit.PERIOD else 0)
        with transaction.atomic():
            Organization.objects.select_for_update().get(pk=org.pk)                          # two tabs: one at a time
            rows = list(AnnualLeaveRule.objects.filter(organization=org).order_by("start"))
            if v["start"] not in start_choices(rows, today):
                return refuse("Tanggal mulai itu tidak bisa dipilih. Muat ulang halaman ini.")
            same = next((r for r in rows if r.start == v["start"]), None)
            waiting = rows[-1] if rows and begins(rows[-1]) > today else None
            r = same or waiting or AnnualLeaveRule(organization=org)
            before, moved = (_facts(r) if r.pk else {}), bool(r.pk) and r.start != v["start"] and r is rows[0]
            old, running = r.start, bool(r.pk) and begins(r) <= today
            for k in ("start", "monthly", "credit", "carry_months", "opening", "newcomer"):
                setattr(r, k, v[k])
            if not (running and before.get("credit") == r.credit == AnnualLeaveRule.Credit.PERIOD):
                r.period_day = period_day       # G41: a running "period" rule keeps its day (days given stay put)
            first_rule = not rows or r is rows[0] or r.start < rows[0].start
            if not (first_rule and r.opening == AnnualLeaveRule.Opening.ZERO):
                r.zero_from = None                                                     # G41c
            elif not (before.get("opening") == AnnualLeaveRule.Opening.ZERO and r.zero_from):
                r.zero_from = today             # G41c: «Mulai dari 0» counts from today (the old count stops)
            if _facts(r) != before:
                r.save()
                record_audit(organization=org, actor=request.user, action="leave.annual_rule", target=org,
                             summary=f"Aturan cuti tahunan {rule_words(r)}", before=before, after=_facts(r))
                if moved:                           # the saldo awal was counted for another day: HR checks it again
                    AnnualLeaveOpening.objects.filter(organization=org, starts_on=old).delete()
        return Response(page(org))


class AnnualRuleCancelView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        with transaction.atomic():
            Organization.objects.select_for_update().get(pk=org.pk)
            r = AnnualLeaveRule.objects.filter(organization=org).order_by("-start").first()
            if r is None or begins(r) <= timezone.localdate():
                return refuse("Aturan yang sudah berjalan tidak bisa dibatalkan. Ubah aturannya, atau buat aturan baru "
                              "mulai 1 Januari.")
            before, words = _facts(r), rule_words(r)
            r.delete()
            record_audit(organization=org, actor=request.user, action="leave.annual_rule", target=org,
                         summary=f"Aturan cuti tahunan dibatalkan ({words})", before=before)
        return Response(page(org))


class OpeningRow(serializers.Serializer):
    employee = serializers.UUIDField()
    days = serializers.DictField(child=serializers.FloatField(allow_null=True, min_value=0, max_value=MOST_DAYS))


class OpeningInput(serializers.Serializer):
    rows = OpeningRow(many=True, allow_empty=False)


class AnnualOpeningView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        ser = OpeningInput(data=request.data)
        if not ser.is_valid():
            return refuse(f"Periksa saldo awal: angka 0 sampai {MOST_DAYS}.")
        with transaction.atomic():
            Organization.objects.select_for_update().get(pk=org.pk)
            company = company_rules(org)
            years = annual.opening_years(company) if company else []
            if not years:
                return refuse("Simpan aturan cuti tahunan dulu, lalu isi saldo awal.")
            first = company[0].start
            staff = {e.pk: e for e in people(org, first)}
            have = {(o.employee_id, o.jar_year): o
                    for o in AnnualLeaveOpening.objects.filter(organization=org, starts_on=first)}
            before, after = {}, {}
            for row in ser.validated_data["rows"]:
                e = staff.get(row["employee"])
                if e is None:
                    return refuse("Ada karyawan yang tidak ditemukan. Muat ulang halaman ini.")
                for text, days in row["days"].items():
                    if not text.isdigit() or int(text) not in years:
                        return refuse("Tahun cutinya berubah. Muat ulang halaman ini.")
                    if days is not None and days * 2 != int(days * 2):
                        return refuse(f"{e.full_name}: saldo awal per ½ hari, mis. 4 atau 4,5.")
                    o, key = have.get((e.pk, int(text))), f"{e.full_name} {text}"
                    now = float(o.days) if o else None
                    if days == now:
                        continue
                    before[key], after[key] = now, days
                    if days is None:
                        o.delete()
                    elif o:
                        o.days, o.updated_by = days, request.user
                        o.save(update_fields=["days", "updated_by", "updated_at"])
                    else:
                        have[(e.pk, int(text))] = AnnualLeaveOpening.objects.create(
                            organization=org, employee=e, starts_on=first, jar_year=int(text), days=days,
                            updated_by=request.user)
            if after:
                one = next(iter(after))
                what = f"{one}: {num(after[one]) if after[one] is not None else 'kosong'} hari" if len(after) == 1 else f"{len(after)} angka"
                record_audit(organization=org, actor=request.user, action="leave.annual_opening", target=org,
                             summary=f"Saldo awal cuti diisi ({what})", before=before, after=after)
        return Response({**page(org), "changed": len(after)})


class HrLeavePreviewView(APIView):
    permission_classes = [IsCompanyStaff]                                     # G38-1: Staf HR too

    def get(self, request):
        ser = serializers.UUIDField()
        try:
            pk = ser.to_internal_value(request.query_params.get("employee") or "")
        except serializers.ValidationError:
            return Response({"success": True, "preview": None})
        emp = get_object_or_404(Employee, pk=pk, organization=request.hr_org)
        return Response({"success": True, "preview": preview(emp, request.query_params)})


# ── G41c (23 Des 2026): Cuti & Izin → «Sisa cuti» (HR and Staf HR: days only, no rupiah) ──────────────────────────

class AnnualBalancesView(APIView):
    """GET annual/balances/ : everyone's sisa cuti today; ?download=xlsx : the same as an Excel file.
    (G41c-1: not ?format=, which DRF keeps for choosing its own renderer and answers 404 for "xlsx".)"""
    permission_classes = [IsCompanyStaff]

    def get(self, request):
        from django.http import HttpResponse
        from . import annual_list
        today = timezone.localdate()
        if request.query_params.get("download") == "xlsx":
            r = HttpResponse(annual_list.workbook(request.hr_org, today),
                             content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            r["Content-Disposition"] = f'attachment; filename="Sisa_cuti_SeeGaji_{today:%Y-%m-%d}.xlsx"'
            return r
        return Response(annual_list.rows(request.hr_org, today))


class AnnualLedgerView(APIView):
    """GET annual/balances/<employee>/ : the lines behind one worker's number."""
    permission_classes = [IsCompanyStaff]

    def get(self, request, employee_id):
        from . import annual_list
        e = Employee.objects.filter(organization=request.hr_org, pk=employee_id).select_related("organization").first()
        if e is None:
            return Response({"success": False, "message": "Karyawan tidak ditemukan."}, status=404)
        return Response(annual_list.ledger(e, timezone.localdate()))
