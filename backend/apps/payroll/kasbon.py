# =============================================================================
# === backend/apps/payroll/kasbon.py ===
# =============================================================================
"""
G29-1 (9 Des 2026) — pengajuan kasbon dari HP. The rules (and the settings) are in kasbon_rules.py.

  Worker (phone):
    GET  /api/worker/kasbon/              his requests, what he may still ask this month, (atasan) his crew's waiting
    GET  /api/worker/kasbon/?brief=1      {"enabled", "to_decide", "latest"} for the Absen home card
    POST /api/worker/kasbon/              {kind: "kasbon" | "cicilan", amount, months?, reason}
    POST /api/worker/kasbon/<id>/withdraw/     take it back while it waits
    POST /api/worker/kasbon/<id>/decide/       (atasan, approver "atasan_hr") {decision, note}
  HR (Payroll → Pinjaman → Pengajuan):
    GET  /api/hr/payroll/kasbon/?show=open|all
    POST /api/hr/payroll/kasbon/<id>/decide/   {decision, note, pay?: {paid_on, via}}  approve (and hand over) / reject
    POST /api/hr/payroll/kasbon/<id>/pay/      {paid_on, via}                          "Dicairkan"
    GET  /api/hr/payroll/kasbon/export/?month=YYYY-MM     G37-K: the Excel for finance (kasbon_export.py)
    GET  /api/hr/payroll/kasbon/export/periods/           G37-K: the periods to pick, with how many rows each
  The settings ride on Payroll → Pengaturan (PayrollSettings.kasbon_requests, validated in payrun_views).

Only "Dicairkan" touches the pay: it creates an ordinary EmployeeLoan (kasbon = deducted in full; cicilan = per
month), starting in the pay month that holds the hand-over date (kasbon_rules.pay_month; a locked month moves it to
the next one), and recalculates the draft payrolls. From then on it is the loan page's like any other loan
(change, tunda, hentikan). The worker never sees his pay here, only his own kasbon. Every step is audited.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.organizations.permissions import IsCompanyHR

from . import kasbon_rules as K
from . import loans as L
from .models import EmployeeLoan, KasbonRequest, PayrollSettings, PayRun, PayRunItem

ZERO = Decimal("0")
RECENT_DAYS = 14                                   # a decided request stays on his home card this long
NOT_FOUND = "Pengajuan tidak ditemukan."


def _bad(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "message": message}, status=code)


def _me(request):
    from apps.attendance.views import NOT_AN_EMPLOYEE, _my_employee
    me = _my_employee(request.user)
    return me, (None if me is not None else _bad(NOT_AN_EMPLOYEE, status.HTTP_403_FORBIDDEN))


def _crew(me, today):
    from apps.attendance.team_views import crew_of
    return crew_of(me, today)


def _money(v):
    return str(Decimal(v).quantize(Decimal("1")))


def _name(user):
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "") if user else ""


def rules_of(org):
    cfg = PayrollSettings.for_org(org)
    return cfg, K.parse_or_off(cfg.kasbon_requests)


def _has_atasan(emp, today):
    m = emp.mandor if emp.mandor_id else None
    return bool(m and m.status == m.Status.ACTIVE and (m.end_date is None or m.end_date >= today))


def kasbon_used(emp, month, start_day, cutoff_day, exclude=None):
    """KASBON already taken for that pay month (loans starting then) + kasbon asked and not decided for good whose
    hand-over would fall in it if it happened today. Cicilan does not count towards the kasbon limit."""
    loans = EmployeeLoan.objects.filter(employee=emp, start_month=month, status=EmployeeLoan.Status.ACTIVE)
    total = sum((l.amount for l in loans if l.is_kasbon), ZERO)
    today_month = K.pay_month(timezone.localdate(), start_day, cutoff_day)
    if today_month == month:
        qs = KasbonRequest.objects.filter(employee=emp, kind=K.KASBON, status__in=K.OPEN)
        if exclude is not None:
            qs = qs.exclude(pk=exclude)
        total += sum((r.final_amount for r in qs.only("amount", "approved_amount")), ZERO)   # G29-4: as approved
    return total


def _limit(emp, rules):
    return K.limit_for(rules, K.monthly_base(emp.pay_type, emp.base_rate))


def _row(x, today, **extra):
    loan = x.loan
    return {
        "id": str(x.pk), "kind": x.kind, "kind_text": K.KIND_TEXT.get(x.kind, x.kind),
        "amount": _money(x.amount), "months": x.months,
        "approved_amount": _money(x.approved_amount) if x.approved_amount is not None else None,      # G29-4
        "final_amount": _money(x.final_amount), "above_limit": x.above_limit,
        "installment": _money(K.installment_for(x.final_amount, x.months)) if x.kind == K.CICILAN else None,
        "reason": x.reason, "status": x.status, "status_text": K.STATUS_TEXT.get(x.status, x.status),
        "asked_on": timezone.localtime(x.created_at).date().isoformat(),
        "atasan_by": _name(x.atasan_by), "atasan_note": x.atasan_note,
        "decided_by": _name(x.decided_by), "decision_note": x.decision_note,
        "paid_on": x.paid_on.isoformat() if x.paid_on else None, "via": x.paid_via,
        "deduct_month": L.month_text(loan.start_month) if loan else None,
        **extra,
    }


def _emp(e):
    return {"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}


# ── the phone ───────────────────────────────────────────────────────────────────────────────────────────────────
def worker_home(me, brief=False):
    today = timezone.localdate()
    cfg, rules = rules_of(me.organization)
    crew_ids = [e.pk for e in _crew(me, today)] if rules.approver == K.APPROVER_ATASAN_HR else []
    waiting_qs = KasbonRequest.objects.filter(organization_id=me.organization_id, employee_id__in=crew_ids,
                                              status=K.ATASAN)
    if brief:
        since = timezone.now() - timedelta(days=RECENT_DAYS)
        latest = (KasbonRequest.objects.filter(employee=me).filter(Q(status__in=K.OPEN) | Q(updated_at__gte=since))
                  .exclude(status=K.CANCELLED).select_related("loan").order_by("-updated_at").first())
        return {"success": True, "enabled": rules.enabled, "to_decide": waiting_qs.count() if crew_ids else 0,
                "latest": _row(latest, today) if latest else None}
    month = K.pay_month(today, cfg.period_start_day, rules.cutoff_day)
    limit = _limit(me, rules)
    used = kasbon_used(me, month, cfg.period_start_day, rules.cutoff_day)
    mine = [_row(x, today, can_withdraw=K.withdraw_problem(x.status) is None)
            for x in KasbonRequest.objects.filter(employee=me).select_related("loan", "atasan_by", "decided_by")
            .order_by("-created_at")[:40]]
    team = [_row(x, today, employee=_emp(x.employee))
            for x in waiting_qs.select_related("employee", "loan").order_by("created_at")[:100]] if crew_ids else []
    return {
        "success": True, "employee": _emp(me), "enabled": rules.enabled,
        "rules": {"approver": rules.approver, "installment": rules.installment, "max_months": rules.max_months,
                  "cutoff_day": rules.cutoff_day, "atasan": me.mandor.full_name if _has_atasan(me, today) else None,
                  "above_limit": rules.above_limit,                                                     # G29-4
                  "ask_until_day": rules.ask_until_day},                                                # G37-K
        "ask": K.ask_window(today, cfg.period_start_day, rules.ask_until_day),                         # G37-K
        "month": L.month_text(month),
        "limit": _money(limit) if limit is not None else None,
        "left": _money(max(ZERO, limit - used)) if limit is not None else None,
        "mine": mine, "team": team, "to_decide": len(team),
    }


class WorkerKasbonView(APIView):
    """GET the screen; POST = the worker asks."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, refused = _me(request)
        if refused:
            return refused
        return Response(worker_home(me, brief=request.query_params.get("brief") == "1"))

    def post(self, request):
        me, refused = _me(request)
        if refused:
            return refused
        body = request.data if isinstance(request.data, dict) else {}
        kind = str(body.get("kind") or K.KASBON)
        amount = K.amount_of(body.get("amount"))
        months = 1
        if kind == K.CICILAN:
            try:
                months = int(str(body.get("months")).strip())
            except (TypeError, ValueError):
                months = None
        reason = str(body.get("reason") or "").strip()[:200]
        org, today = me.organization, timezone.localdate()
        with transaction.atomic():
            cfg = PayrollSettings.objects.select_for_update().get(pk=PayrollSettings.for_org(org).pk)  # one at a time
            rules = K.parse_or_off(cfg.kasbon_requests)
            month = K.pay_month(today, cfg.period_start_day, rules.cutoff_day)
            used = kasbon_used(me, month, cfg.period_start_day, rules.cutoff_day)
            limit = _limit(me, rules)
            problem = ((K.deadline_problem(rules, today, cfg.period_start_day) if rules.enabled else None)   # G37-K
                       or K.ask_problem(rules, kind, amount, months, reason, used, limit))
            above = K.over_limit(kind, amount, used, limit)                                         # G29-4
            if problem:
                return _bad(problem, status.HTTP_403_FORBIDDEN if problem == K.DISABLED else status.HTTP_400_BAD_REQUEST)
            if KasbonRequest.objects.filter(employee=me, status__in=K.WAITING).exists():
                return _bad("Masih ada pengajuan yang menunggu. Tunggu keputusannya, atau batalkan dulu.")
            first = K.first_status(rules, _has_atasan(me, today))
            x = KasbonRequest.objects.create(organization=org, employee=me, kind=kind, amount=amount,
                                             months=months if kind == K.CICILAN else 1, reason=reason, status=first,
                                             above_limit=above)
            what = K.rp(amount) + (f", cicilan {months} bulan" if kind == K.CICILAN else "")
            record_audit(organization=org, actor=request.user, action="payroll.kasbon_ask", target=x,
                         summary=f"{me.full_name}: mengajukan {K.KIND_TEXT[kind].lower()} {what}"
                                 + (f" ({reason})" if reason else "")
                                 + (f", melebihi batas {K.rp(limit)}: perlu persetujuan khusus" if above else ""),
                         after={"kind": kind, "amount": str(amount), "months": x.months, "reason": reason,
                                "status": first, "above_limit": above})
        out = worker_home(me)
        out["message"] = ("Pengajuan terkirim. Tunggu persetujuan atasan Anda." if first == K.ATASAN
                          else "Pengajuan terkirim. Tunggu keputusan HR.")
        if above:
            out["message"] += " Melebihi batas kasbon: perlu persetujuan khusus."
        return Response(out, status=status.HTTP_201_CREATED)


class WorkerKasbonWithdrawView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me(request)
        if refused:
            return refused
        with transaction.atomic():
            x = KasbonRequest.objects.select_for_update().filter(pk=pk, employee=me).first()
            if x is None:
                return _bad(NOT_FOUND, status.HTTP_404_NOT_FOUND)
            problem = K.withdraw_problem(x.status)
            if problem:
                return _bad(problem)
            before = x.status
            x.status = K.CANCELLED
            x.save(update_fields=["status", "updated_at"])
            record_audit(organization=x.organization, actor=request.user, action="payroll.kasbon_withdraw", target=x,
                         summary=f"{me.full_name}: membatalkan pengajuan {K.KIND_TEXT[x.kind].lower()} {K.rp(x.amount)}",
                         before={"status": before}, after={"status": x.status})
        out = worker_home(me)
        out["message"] = "Pengajuan dibatalkan."
        return Response(out)


class WorkerKasbonDecideView(APIView):
    """The atasan says yes (it goes on to HR) or no (with the reason) for his crew."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me(request)
        if refused:
            return refused
        today = timezone.localdate()
        ids = [e.pk for e in _crew(me, today)]
        decision = str(request.data.get("decision") or "")
        note = str(request.data.get("note") or "").strip()[:200]
        with transaction.atomic():
            x = (KasbonRequest.objects.select_for_update().select_related("employee")
                 .filter(pk=pk, organization_id=me.organization_id, employee_id__in=ids).first()) if ids else None
            if x is None:
                return _bad("Pengajuan tidak ditemukan (bukan tim Anda).", status.HTTP_404_NOT_FOUND)
            problem = K.atasan_problem(x.status, decision, note)
            if problem:
                return _bad(problem)
            x.status = K.HR if decision == K.APPROVED else K.REJECTED
            x.atasan_by, x.atasan_at, x.atasan_note = request.user, timezone.now(), note
            x.save(update_fields=["status", "atasan_by", "atasan_at", "atasan_note", "updated_at"])
            word = "menyetujui (lanjut ke HR)" if decision == K.APPROVED else "menolak"
            record_audit(organization=x.organization, actor=request.user, action="payroll.kasbon_atasan", target=x,
                         summary=f"Atasan {me.full_name} {word} {K.KIND_TEXT[x.kind].lower()} {x.employee.full_name} "
                                 f"{K.rp(x.amount)}" + (f": {note}" if note else ""),
                         before={"status": K.ATASAN}, after={"status": x.status, "note": note})
        out = worker_home(me)
        out["message"] = "Disetujui, diteruskan ke HR." if decision == K.APPROVED else "Pengajuan ditolak."
        return Response(out)


# ── HR ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _locked(org, month):
    return PayRun.objects.filter(organization=org, status=PayRun.Status.LOCKED,
                                 period_end__year=month.year, period_end__month=month.month).first()


def _estimate(org, emp, month):
    """HR only: this person's draft payroll for that month, as it stands (the kasbon already in it included)."""
    run = PayRun.objects.filter(organization=org, period_end__year=month.year, period_end__month=month.month).first()
    if run is None:
        return None
    line = run.lines.filter(employee=emp).first()
    if line is None:
        return None
    taken = (PayRunItem.objects.filter(line=line, code=L.CODE).aggregate(s=Sum("amount"))["s"] or ZERO)
    return {"run": run.name, "locked": run.is_locked, "net": _money(line.net), "kasbon": _money(taken)}


def hr_list(org, show="open"):
    today = timezone.localdate()
    cfg, rules = rules_of(org)
    month = K.pay_month(today, cfg.period_start_day, rules.cutoff_day)
    qs = KasbonRequest.objects.filter(organization=org).select_related("employee", "employee__mandor", "loan",
                                                                         "atasan_by", "decided_by")
    if show != "all":
        qs = qs.filter(status__in=K.OPEN)
    rows = []
    for x in qs.order_by("-created_at")[:300]:
        extra = {"employee": _emp(x.employee),
                 "atasan": x.employee.mandor.full_name if x.employee.mandor_id else None,
                 "can_approve": K.hr_problem(x.status, K.APPROVED, "ok") is None,
                 "can_reject": K.hr_problem(x.status, K.REJECTED, "ok") is None,
                 "can_pay": x.status == K.APPROVED}
        if x.status in K.OPEN:
            limit = _limit(x.employee, rules)
            used = kasbon_used(x.employee, month, cfg.period_start_day, rules.cutoff_day, exclude=x.pk)
            extra.update(estimate=_estimate(org, x.employee, month),
                         limit=_money(limit) if limit is not None else None, used=_money(used),
                         over_limit=K.over_limit(x.kind, x.final_amount, used, limit))                 # G29-4
        rows.append(_row(x, today, **extra))
    counts = {s: 0 for s in K.OPEN}
    for s in KasbonRequest.objects.filter(organization=org, status__in=K.OPEN).values_list("status", flat=True):
        counts[s] += 1
    return {"success": True, "rules": rules.as_json(), "month": L.month_text(month), "today": today.isoformat(),
            "rows": rows, "counts": counts, "to_handle": counts[K.HR] + counts[K.APPROVED]}


class HrKasbonListView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        org = request.hr_org
        if request.query_params.get("brief") == "1":          # G29-3: the sidebar badge, one count query
            n = KasbonRequest.objects.filter(organization=org, status__in=(K.HR, K.APPROVED)).count()
            return Response({"success": True, "enabled": rules_of(org)[1].enabled, "to_handle": n})
        return Response(hr_list(org, request.query_params.get("show") or "open"))


def _date(raw):
    try:
        return date.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None


def _pay(org, user, x, paid_on, via):
    """Hand-over: the EmployeeLoan, in the first open pay month from the one holding paid_on. -> (month, moved)."""
    from .loan_views import resync
    cfg, rules = rules_of(org)
    month = K.pay_month(paid_on, cfg.period_start_day, rules.cutoff_day)
    first = month
    for _ in range(24):
        if not _locked(org, month):
            break
        month = K.add_months(month, 1)
    final = x.final_amount                         # G29-4: the approved amount; what he asked stays as "pengajuan"
    installment = K.installment_for(final, x.months) if x.kind == K.CICILAN else final
    note = f"HP, cair {paid_on.day} {L.month_text(paid_on).split()[0][:3]}"          # "Kasbon (HP, cair 12 Nov)"
    loan = EmployeeLoan.objects.create(organization=org, employee=x.employee, amount=final, installment=installment,
                                       start_month=month, note=note, created_by=user, original_amount=x.amount)
    x.status, x.loan = K.PAID, loan
    x.paid_on, x.paid_via, x.paid_by, x.paid_at = paid_on, via, user, timezone.now()
    x.save(update_fields=["status", "loan", "paid_on", "paid_via", "paid_by", "paid_at", "updated_at"])
    resync(org, x.employee)
    plan = (f"dipotong penuh di gaji {L.month_text(month)}" if x.kind == K.KASBON
            else L.plan_text(final, installment, month))
    record_audit(organization=org, actor=user, action="payroll.kasbon_pay", target=x,
                 summary=f"{x.employee.full_name}: {K.KIND_TEXT[x.kind].lower()} {K.rp(final)} dicairkan "
                         f"{paid_on:%d-%m-%Y} ({K.VIA_TEXT[via]}), {plan}",
                 after={"loan": str(loan.id), "paid_on": paid_on.isoformat(), "via": via,
                        "month": month.isoformat(), "moved_from": first.isoformat() if month != first else None})
    return month, month != first, plan


class HrKasbonDecideView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        org, d = request.hr_org, request.data
        decision = str(d.get("decision") or "")
        note = str(d.get("note") or "").strip()[:200]
        pay = d.get("pay") if isinstance(d.get("pay"), dict) else None
        today = timezone.localdate()
        with transaction.atomic():
            x = (KasbonRequest.objects.select_for_update().select_related("employee")
                 .filter(pk=pk, organization=org).first())
            if x is None:
                return _bad(NOT_FOUND, status.HTTP_404_NOT_FOUND)
            problem = K.hr_problem(x.status, decision, note)
            paid_on, via = (_date(pay.get("paid_on")), str(pay.get("via") or "")) if pay else (None, "")
            asked_on = timezone.localtime(x.created_at).date()
            # G29-4: the exact amount finance approves (empty = as asked)
            approved = x.amount if d.get("amount") in (None, "") else K.amount_of(d.get("amount"))
            if not problem and decision == K.APPROVED:
                problem = K.amount_problem(x.amount, approved)
            if not problem and decision == K.APPROVED and pay:
                problem = K.pay_problem(K.APPROVED, paid_on, via, today, asked_on)
            if problem:
                return _bad(problem)
            before = x.status
            skipped_atasan = before == K.ATASAN and decision == K.APPROVED
            x.status = K.APPROVED if decision == K.APPROVED else K.REJECTED
            x.decided_by, x.decided_at, x.decision_note = request.user, timezone.now(), note
            if decision == K.APPROVED:
                x.approved_amount = approved
            x.save(update_fields=["status", "decided_by", "decided_at", "decision_note", "approved_amount", "updated_at"])
            word = "menyetujui" if decision == K.APPROVED else "menolak"
            changed = decision == K.APPROVED and approved != x.amount
            record_audit(organization=org, actor=request.user, action="payroll.kasbon_decide", target=x,
                         summary=f"HR {word} {K.KIND_TEXT[x.kind].lower()} {x.employee.full_name} "
                                 + (f"{K.rp(approved)} (diajukan {K.rp(x.amount)})" if changed else K.rp(x.amount))
                                 + (" — persetujuan khusus, melebihi batas" if x.above_limit and decision == K.APPROVED else "")
                                 + (" (tanpa menunggu atasan)" if skipped_atasan else "") + (f": {note}" if note else ""),
                         before={"status": before},
                         after={"status": x.status, "note": note,
                                "approved_amount": str(approved) if decision == K.APPROVED else None})
            message = ("Pengajuan ditolak." if decision == K.REJECTED else
                       (f"Disetujui {K.rp(approved)} (diajukan {K.rp(x.amount)})." if changed else "Disetujui.")
                       + " Klik Cairkan saat uangnya diserahkan.")
            if decision == K.APPROVED and pay:
                month, moved, plan = _pay(org, request.user, x, paid_on, via)
                message = f"Disetujui dan dicairkan: {plan}." + (" (Payroll bulan sebelumnya sudah dikunci.)" if moved else "")
        out = hr_list(org)
        out["message"] = message
        return Response(out)


class HrKasbonPayView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        org, d = request.hr_org, request.data
        paid_on, via = _date(d.get("paid_on")), str(d.get("via") or "")
        with transaction.atomic():
            x = (KasbonRequest.objects.select_for_update().select_related("employee")
                 .filter(pk=pk, organization=org).first())
            if x is None:
                return _bad(NOT_FOUND, status.HTTP_404_NOT_FOUND)
            problem = K.pay_problem(x.status, paid_on, via, timezone.localdate(),
                                    timezone.localtime(x.created_at).date())
            if problem:
                return _bad(problem)
            month, moved, plan = _pay(org, request.user, x, paid_on, via)
        out = hr_list(org)
        out["message"] = f"Dicairkan: {plan}." + (" (Payroll bulan sebelumnya sudah dikunci.)" if moved else "")
        return Response(out)
