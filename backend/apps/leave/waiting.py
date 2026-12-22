# =============================================================================
# === backend/apps/leave/waiting.py ===
# =============================================================================
"""
G34-2 (17 Des 2026) — cuti & izin waiting for a decision, with what HR needs to decide on a phone.

  GET /api/hr/leave/waiting/     (read only) the pending requests, the earliest date first, each with "info":
    balance   only for cuti tahunan (also ½ hari): {"year", "left", "over"}. left = what remains if HR says yes:
              annual_balance already counts a waiting request as used. over = more than he has.
    others    who else is off (approved) or asked to be off (waiting) on those dates: {"total", "rows"}

Deciding stays POST /api/hr/leave/<id>/decide/, the same as on the laptop.
"""
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyStaff   # G38-1

from . import half_request, rules
from .models import HalfDayRequest, LeaveRequest, LeaveSettings
from .services import ACTIVE, annual_balance
from .views import _qs, leave_payload

LIMIT = 100
OTHERS_LIMIT = 4
PENDING = "pending"                                        # the same value in both request models


def _off_between(org, start, end):
    """Everyone on (or asking for) leave in [start, end]: [(employee_id, name, label, first, last, waiting)]."""
    active = {"organization": org, "status__in": ACTIVE, "employee__status": Employee.Status.ACTIVE}
    out = [(x.employee_id, x.employee.full_name, x.label, x.start_date, x.end_date, x.status == PENDING)
           for x in LeaveRequest.objects.filter(start_date__lte=end, end_date__gte=start, **active).select_related("employee")]
    out += [(x.employee_id, x.employee.full_name, half_request.label(x), x.date, x.date, x.status == PENDING)
            for x in HalfDayRequest.objects.filter(date__gte=start, date__lte=end, **active).select_related("employee")]
    return sorted(out, key=lambda r: (r[5], r[1], r[3]))                               # approved first, then by name


def _balance(employee, start, end):
    b = annual_balance(employee, start, end)                                                             # G36-1: end
    return {"year": b["year"], "left": b["left"], "over": b["over"] or b["needs_opening"]}


def waiting_rows(org):
    whole = list(_qs().filter(organization=org, status=PENDING).order_by("start_date", "created_at")[:LIMIT])
    half = list(half_request.query().filter(organization=org, status=PENDING).order_by("date", "created_at")[:LIMIT])
    source = {str(x.pk): (x.employee, x.start_date, x.end_date) for x in whole}
    source.update({str(x.pk): (x.employee, x.date, x.date) for x in half})
    rows = half_request.merged([leave_payload(x) for x in whole], half_request.payloads(half), oldest_first=True)[:LIMIT]
    if not rows:
        return []
    off = _off_between(org, min(s[1] for s in source.values()), max(s[2] for s in source.values()))
    for r in rows:
        emp, start, end = source[r["id"]]
        others, seen = [], set()
        for emp_id, name, label, first, last, is_waiting in off:
            if emp_id != emp.pk and emp_id not in seen and first <= end and last >= start:
                seen.add(emp_id)
                others.append({"name": name, "label": label, "waiting": is_waiting})
        r["info"] = {"balance": _balance(emp, start, end) if r["kind"] == rules.ANNUAL else None,
                     "others": {"total": len(others), "rows": others[:OTHERS_LIMIT]}}
    return rows


class HrLeaveWaitingView(APIView):
    permission_classes = [IsCompanyStaff]                                     # G38-1: Staf HR too

    def get(self, request):
        org = request.hr_org
        total = (LeaveRequest.objects.filter(organization=org, status=PENDING).count()
                 + HalfDayRequest.objects.filter(organization=org, status=PENDING).count())
        return Response({"success": True, "total": total, "sick_needs_hr": LeaveSettings.for_org(org).sick_needs_hr,
                         "requests": waiting_rows(org)})
