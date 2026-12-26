# =============================================================================
# === backend/apps/employees/contract_views.py ===
# =============================================================================
"""
G43-3a (26 Des 2026) — kontrak & masa percobaan (contracts.py, contract_rules.py).

  GET   /api/hr/contracts/                 the list «perlu diputuskan» + the setting (for Ringkasan). HR, and staff
                                           roles whose «Detail karyawan» is Lihat / Ubah (access.py: read only).
  POST  /api/hr/contracts/<employee id>/   {action: extend | permanent | end | probation_pass | probation_fail | undo,
                                           start?, end?, last_day?, note?}. HR only: nobody but HR decides a contract.
  GET   /api/hr/contracts/settings/        «Pengingat kontrak» + who would receive the e-mails (masked). HR only.
  PUT   /api/hr/contracts/settings/        save it (audited).

No money anywhere here: names, positions, dates.
"""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.organizations.permissions import IsCompanyHR, IsCompanyStaffRead, is_staff

from . import contract_rules as R
from . import contracts as C
from .models import ContractReminderSettings, Employee


class ContractsDueView(APIView):
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        org, today = request.hr_org, timezone.localdate()
        rules = C.rules_of(org)
        return Response({"success": True, "today": today.isoformat(), "enabled": rules.enabled,
                         "contract_days": rules.contract_days, "probation_days": rules.probation_days,
                         "can_decide": not is_staff(request), "rows": C.due(org, today, rules)})


class ContractDecideView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        from .hr_views import EmployeeSerializer, _employees
        get_object_or_404(Employee, organization=request.hr_org, pk=pk)
        try:
            out = C.decide(request.hr_org, pk, request.user, request.data.get("action"), request.data)
        except C.ContractError as err:
            return Response({"success": False, "message": err.message, "field": err.field},
                            status=status.HTTP_400_BAD_REQUEST)
        emp = _employees(request.hr_org).get(pk=pk)                                     # steps prefetched there
        return Response({"success": True, "message": out["message"], "warnings": out["warnings"], "next": out["next"],
                         "employee": EmployeeSerializer(emp, context={"org": request.hr_org}).data})


class ContractSettingsView(APIView):
    permission_classes = [IsCompanyHR]

    def _answer(self, org, rules):
        from . import reminder_email as M
        return Response({"success": True, "rules": rules.as_json(), "days": R.DAYS,
                         "recipients": M.recipient_preview(org, rules), "email_ready": M.ready()})

    def get(self, request):
        return self._answer(request.hr_org, C.rules_of(request.hr_org))

    def put(self, request):
        org = request.hr_org
        try:
            rules = R.parse(request.data.get("rules", request.data))
        except R.RuleError as err:
            return Response({"success": False, "message": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        row, _ = ContractReminderSettings.objects.get_or_create(organization=org)
        before = R.safe(row.rules).as_json()
        row.rules, row.updated_by = rules.as_json(), request.user
        row.save()
        changed = {k: v for k, v in rules.as_json().items() if before.get(k) != v}
        if changed:
            record_audit(organization=org, actor=request.user, action="settings.contract_reminders", target=row,
                         summary=("Pengingat kontrak " + ("dinyalakan" if rules.enabled else "dimatikan")
                                  if "enabled" in changed else "Pengingat kontrak diubah"),
                         before={k: before.get(k) for k in changed}, after=changed)
        return self._answer(org, rules)
