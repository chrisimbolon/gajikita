# =============================================================================
# === backend/apps/attendance/phone_home.py ===
# =============================================================================
"""
G34-1 (17 Des 2026) — HR's home screen on a phone (Anthony: "what matters most when I open SeeGaji on my phone?").
On the laptop HR works, on the phone HR decides, so this answers one question: is anyone waiting for me?

  GET /api/hr/phone-home/     (read only)
    waiting      what HR decides: cuti & izin, kasbon (to decide / to hand over), lembur of this pay period
    with_atasan  what waits for an atasan, not for HR: lupa finger, izin terlambat, tugas luar (for information)
    payroll      the pay period holding today: days left, days still to review, how far the machine data goes, and
                 an earlier payroll that is still a draft
    off_today    approved cuti / izin (and ½ hari from the phone) today
    soon         masa magang or the last working day ending within 30 days

  * The counts use the same functions as the pages they open (review_bulk.pending_days, the Cuti & Izin statuses, the
    kasbon badge), so a number on the phone is the number on the page.
  * NO "hadir hari ini": with a finger machine the taps come by file, days or weeks later; today would read as absent.
  * NO RUPIAH: a phone is read over the shoulder.
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.leave import half_request
from apps.leave.models import HalfDayRequest, LeaveRequest
from apps.organizations.permissions import IsCompanyHR
from apps.payroll.models import KasbonRequest, PayRun
from apps.payroll.payrun import MONTHS

from .models import ClockEvent, DutyRequest, ForgotTapRequest, LatePermitRequest
from .my_days import period_label
from .rekap import period_of
from .review_bulk import pending_days

SOON_DAYS = 30
OFF_LIMIT = 8
PENDING = "pending"                                   # the same value in every request model


def waiting(org, today, review):
    leave = LeaveRequest.objects.filter(organization=org, status=PENDING)
    half = HalfDayRequest.objects.filter(organization=org, status=PENDING)
    tomorrow = today + timedelta(days=1)
    kasbon = KasbonRequest.objects.filter(organization=org)
    return {
        "leave": {"count": leave.count() + half.count(),
                  "urgent": leave.filter(start_date__lte=tomorrow).count() + half.filter(date__lte=tomorrow).count()},
        "kasbon": {"decide": kasbon.filter(status=KasbonRequest.Status.HR).count(),
                   "pay": kasbon.filter(status=KasbonRequest.Status.APPROVED).count()},
        "overtime": {"count": sum(1 for _, _, kinds in review if "overtime" in kinds)},
    }


def with_atasan(org):
    return {key: model.objects.filter(organization=org, status=PENDING).count()
            for key, model in (("forgot", ForgotTapRequest), ("late_permit", LatePermitRequest), ("duty", DutyRequest))}


def payroll(org, today, period, review):
    y, mo, start, end = period
    taps = (ClockEvent.objects.filter(organization=org, source=ClockEvent.Source.FINGERPRINT)
            .order_by("-day__date").values_list("day__date", flat=True).first())
    earlier = (PayRun.objects.filter(organization=org, status=PayRun.Status.DRAFT, period_end__lt=start)
               .order_by("-period_end").first())
    return {
        "name": f"{MONTHS[mo - 1]} {y}", "label": period_label(start, end),
        "start": start.isoformat(), "end": end.isoformat(),
        "day_no": (today - start).days + 1, "days": (end - start).days + 1, "days_left": (end - today).days,
        "to_review": len(review),
        "machine_until": taps.isoformat() if taps else None,
        "machine_behind": (today - taps).days if taps else None,
        "earlier_draft": earlier.name if earlier else None,
    }


def off_today(org, today):
    rows = [(x.employee.full_name, x.label) for x in
            LeaveRequest.objects.filter(organization=org, status="approved", start_date__lte=today, end_date__gte=today,
                                        employee__status=Employee.Status.ACTIVE).select_related("employee")]
    rows += [(x.employee.full_name, half_request.label(x)) for x in
             HalfDayRequest.objects.filter(organization=org, status="approved", date=today,
                                           employee__status=Employee.Status.ACTIVE).select_related("employee")]
    rows.sort()
    return {"total": len(rows), "rows": [{"name": n, "label": label} for n, label in rows[:OFF_LIMIT]]}


def soon(org, today):
    last = today + timedelta(days=SOON_DAYS)
    people = Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE)
    rows = [{"kind": "probation", "name": e.full_name, "date": e.probation_end_date.isoformat()}
            for e in people.filter(probation_end_date__gte=today, probation_end_date__lte=last,
                                   probation_result="")]                      # G43-3a: not once decided
    from apps.employees.contracts import rules_of                            # G43-3a: kontrak habis, when switched on
    if rules_of(org).enabled:
        rows += [{"kind": "contract", "name": e.full_name, "date": e.contract_end_date.isoformat()}
                 for e in people.filter(employment_type=Employee.EmploymentType.PKWT, end_date__isnull=True,
                                        contract_end_date__gte=today, contract_end_date__lte=last)]
    rows += [{"kind": "leaving", "name": e.full_name, "date": e.end_date.isoformat()}
             for e in people.filter(end_date__gte=today, end_date__lte=last)]
    return sorted(rows, key=lambda r: (r["date"], r["name"]))


class PhoneHomeView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        org, now = request.hr_org, timezone.now()
        today = timezone.localtime(now).date()
        period = period_of(org)
        review = pending_days(org, period[2], period[3], now)
        return Response({
            "success": True, "user_name": request.user.full_name, "date": today.isoformat(),
            "waiting": waiting(org, today, review),
            "with_atasan": with_atasan(org),
            "payroll": payroll(org, today, period, review),
            "off_today": off_today(org, today),
            "soon": soon(org, today),
        })
