# =============================================================================
# === backend/apps/payroll/phone_slip_views.py ===
# =============================================================================
"""
G42 (24 Des 2026) — Slip gaji di HP.

  GET /api/worker/slips/              the worker's own slips that are on the phone (no amounts in the list);
                                      ?brief=1 for the Beranda tile
  GET /api/worker/slips/<run>/        one slip, exactly the printed one (slip_views.slip_line); counts as opened
                                      G49a: + "explain", where every amount comes from (slip_explain.py)
  GET /api/hr/payroll/runs/<run>/phone-slips/   HR: on the phone since when, how many opened, how many have no login

Only the worker's own line, only locked payrolls, only when Pengaturan payroll says so (phone_slip.py). The worker
is always taken from the login, never from the link.
"""
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.permissions import IsCompanyHR

from . import phone_slip as PS
from . import slip_explain
from .models import PayrollSettings, PayRun, PayRunLine, PhoneSlipOpen
from .slip_views import long_date, slip_head, slip_line

GONE = "Slip itu tidak ada di HP Anda."


def _me(request):
    from apps.attendance.views import NOT_AN_EMPLOYEE, _my_employee
    me = _my_employee(request.user)
    return me, (None if me is not None else Response({"success": False, "message": NOT_AN_EMPLOYEE},
                                                     status=status.HTTP_403_FORBIDDEN))


def _mine(me, rules):
    """The worker's lines of locked payrolls that are on the phone now, newest first."""
    now = timezone.now()
    lines = (PayRunLine.objects.filter(employee=me, run__organization=me.organization, run__status=PayRun.Status.LOCKED)
             .select_related("run", "run__organization", "employee").order_by("-run__period_end", "-run__created_at"))
    return [line for line in lines if PS.visible(line.run, rules, now)]


def _row(line, opened):
    run = line.run
    return {"run_id": str(run.id), "name": run.name,
            "period": f"{long_date(run.period_start)} - {long_date(run.period_end)}",
            "pay_date": long_date(run.pay_date), "new": run.id not in opened}


class WorkerSlipsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, refused = _me(request)
        if refused:
            return refused
        rules = PS.safe(PayrollSettings.for_org(me.organization).phone_slips)
        if not rules.enabled:
            return Response({"success": True, "enabled": False, "slips": [], "latest": None})
        lines = _mine(me, rules)
        opened = set(PhoneSlipOpen.objects.filter(employee=me, run__in=[l.run_id for l in lines])
                     .values_list("run_id", flat=True))
        rows = [_row(l, opened) for l in lines]
        if request.query_params.get("brief") == "1":
            return Response({"success": True, "enabled": True, "latest": rows[0] if rows else None,
                             "count": len(rows)})
        return Response({"success": True, "enabled": True, "slips": rows, "latest": rows[0] if rows else None})


class WorkerSlipView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        me, refused = _me(request)
        if refused:
            return refused
        cfg = PayrollSettings.for_org(me.organization)
        rules = PS.safe(cfg.phone_slips)
        line = (PayRunLine.objects.filter(employee=me, run_id=pk, run__organization=me.organization)
                .select_related("run", "run__organization", "employee").first())
        if line is None or not PS.visible(line.run, rules):
            return Response({"success": False, "message": GONE}, status=status.HTTP_404_NOT_FOUND)
        seen, made = PhoneSlipOpen.objects.get_or_create(run=line.run, employee=me)
        if not made:
            PhoneSlipOpen.objects.filter(pk=seen.pk).update(times=F("times") + 1, last_at=timezone.now())
        head = slip_head(line.run, cfg)
        head["company"].pop("logo", None)                    # the phone shows the name; the PDF view asks for it
        return Response({"success": True, **head, "slip": slip_line(line.run, line),
                         "explain": slip_explain.read(line)})                     # G49a: None = locked before G49a


class HrPhoneSlipsView(APIView):
    """For the payroll page: the slip of this payroll on the phone (money-free, but HR only like the payroll)."""
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        run = PayRun.objects.filter(organization=request.hr_org, pk=pk).first()
        if run is None:
            return Response({"success": False, "message": "Payroll tidak ditemukan."}, status=status.HTTP_404_NOT_FOUND)
        rules = PS.safe(PayrollSettings.for_org(request.hr_org).phone_slips)
        lines = list(run.lines.select_related("employee"))
        at = PS.opens_at(run, rules) if rules.enabled and PS.listed(run, rules) else None
        return Response({
            "success": True, "enabled": rules.enabled, "rules": PS.words(rules), "listed": PS.listed(run, rules),
            "locked": run.is_locked, "opens_at": timezone.localtime(at).isoformat() if at else None,
            "visible": PS.visible(run, rules), "people": len(lines),
            "with_login": sum(1 for l in lines if l.employee.user_id),
            "opened": PhoneSlipOpen.objects.filter(run=run).count(),
        })
