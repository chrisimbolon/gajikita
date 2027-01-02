# =============================================================================
# === backend/apps/attendance/dashboard.py ===
# =============================================================================
"""
GET /api/hr/summary/ — everything the Ringkasan dashboard shows in one call (G6, 28 Oct 2026):
today's counters, who needs attention, today's list (problems first), and this
month's approved overtime per site. Built from the same functions as the
Absensi, Perlu Tinjau and Lembur pages, so the numbers always agree.

G55 (2 Jan 2027): "attendance" says where the taps come from (period_summary.source). With a machine file the page shows
the pay period(s) instead of today; today's list and counters then hold only who taps on the phone ("mixed").
"""
from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.money import NoMoneyForStaff                                      # G38-3
from apps.organizations.permissions import IsCompanyHR, IsCompanyStaffRead, is_staff
from apps.payroll.views import overtime_month
from apps.sites.models import Site
from apps.leave.models import HalfDayRequest, LeaveRequest

from .hr_views import daily_counters, daily_rows, review_rows, review_summary
from .period_summary import overview                                                      # G55

TODAY_LIMIT = 8
# Problems first, then people still expected, then the fine ones.
_ORDER = {"no_clock_out": 0, "no_clock_in": 0, "absent": 1, "late": 2, "early_out": 3, "rejected": 4, "day_off_work": 5,
          "not_yet": 6, "working": 7, "on_time": 8, "present": 8, "leave": 9, "day_off": 9, "free": 9}


class SummaryView(NoMoneyForStaff, APIView):
    """G38-3: Staf HR reads Ringkasan too: the overtime panel by minutes, its rupiah stripped (money.py)."""
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        org = request.hr_org
        now = timezone.now()
        today = timezone.localtime(now).date()

        attendance, live = overview(org, today)                                            # G55
        rows = daily_rows(org, today, now)
        if attendance["mode"] == "mixed":                                                  # today = who taps live
            live = {str(i) for i in live}
            rows = [r for r in rows if r["employee"]["id"] in live]
        counts = {c["key"]: c["count"] for c in daily_counters(rows)}
        present = sum(1 for r in rows if r["first_in"])
        queue = review_rows(org, 7, now)
        rows.sort(key=lambda r: (not r["needs_review"], _ORDER.get(r["status"], 10), r["employee"]["full_name"]))

        from apps.payroll.models import PayrollSettings                              # G17-10: the pay period
        from apps.payroll.views import PERIOD, current_pay_month
        first = current_pay_month(today, PayrollSettings.for_org(org).period_start_day)
        if attendance["periods"]:                                    # G55: the period HR works on (the unlocked one)
            first = date.fromisoformat(attendance["periods"][0]["month"] + "-01")
        ot = overtime_month(org, first, PERIOD)
        size = (lambda s: Decimal(s["minutes"])) if is_staff(request) else (lambda s: Decimal(s["amount"]))   # G38-3
        top = sorted(ot["sites"], key=size, reverse=True)[:4]
        biggest = size(top[0]) if top else Decimal("0")
        for s in top:
            s["share"] = int(size(s) * 100 / biggest) if biggest else 0

        return Response({
            "success": True,
            "user_name": request.user.full_name,
            "date": today.isoformat(),
            # G54: the rule of the Karyawan page (hasLeft): past their Tanggal keluar they are not active any more
            "employees_active": (Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE)
                                 .filter(Q(end_date__isnull=True) | Q(end_date__gte=today)).count()),
            "sites_active": Site.objects.filter(organization=org, is_active=True).count(),
            "attendance": attendance,                                                         # G55
            "present": present,
            "counters": counts,
            "review": {"count": len(queue), "summary": review_summary(queue)},
            "today": rows[:TODAY_LIMIT],
            "today_total": len(rows),
            "overtime": {"month": ot["month"], "start": ot["start"], "end": ot["end"], **ot["totals"], "sites": top},
            "leave": {"pending": LeaveRequest.objects.filter(organization=org, status=LeaveRequest.Status.PENDING).count()
                                 + HalfDayRequest.objects.filter(organization=org, status=HalfDayRequest.Status.PENDING).count(),   # G33-3
                      "today": counts.get("leave", 0)},
        })
