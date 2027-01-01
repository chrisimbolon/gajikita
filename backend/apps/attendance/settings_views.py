# =============================================================================
# === backend/apps/attendance/settings_views.py ===
# =============================================================================
"""
G25-0 (29 Nov 2026) — the company's attendance settings that HR changes on screen (Lokasi page).

  GET   /api/hr/attendance/settings/   {phone_clock, employees, phone_logins, no_shift_overnight, without_shift}
  PATCH /api/hr/attendance/settings/   {phone_clock: true | false} and / or {no_shift_overnight: "join" | "split"}

phone_clock ("Absen lewat HP"): on (the default, today's behaviour) = workers tap Masuk / Pulang on the phone with
GPS and a selfie; off = the company clocks on the fingerprint machine only, the phone app has no Masuk / Pulang and
POST /api/attendance/clock/ is refused (DKCB). Cuti, izin and (G25) lembur on the phone work either way.
no_shift_overnight (G53, Shift page): models.AttendanceSettings. Used by the next machine import, never on saved days.
Every change is audited with before / after. (main_machine_site has its own screen: Mesin fingerprint, G17-12.)
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyHR

from .models import AttendanceSettings

LABEL = {True: "HP dan mesin finger", False: "mesin finger saja"}


def payload(org):
    cfg = AttendanceSettings.for_org(org)
    active = (Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE)
              .filter(Q(end_date__isnull=True) | Q(end_date__gte=timezone.localdate())))
    return {"phone_clock": cfg.phone_clock, "employees": active.count(),
            "no_shift_overnight": cfg.no_shift_overnight,                                                    # G53
            "without_shift": active.filter(default_shift__isnull=True).count(),
            "phone_logins": active.filter(user__isnull=False).exclude(login_phone__isnull=True).exclude(login_phone="").count()}


class AttendanceSettingsView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        return Response({"success": True, "settings": payload(request.hr_org)})

    def patch(self, request):
        org = request.hr_org
        overnight = request.data.get("no_shift_overnight")                                             # G53
        if "no_shift_overnight" in request.data and overnight not in AttendanceSettings.Overnight.values:
            return Response({"success": False, "message": "Pilih: gabungkan jadi satu hari, atau pisahkan jadi dua hari.",
                             "errors": {"no_shift_overnight": "Pilih salah satu."}}, status=status.HTTP_400_BAD_REQUEST)
        if "phone_clock" in request.data:
            value = request.data.get("phone_clock")
            if not isinstance(value, bool):
                return Response({"success": False, "message": "Pilih: HP dan mesin finger, atau mesin finger saja.",
                                 "errors": {"phone_clock": "Pilih ya atau tidak."}}, status=status.HTTP_400_BAD_REQUEST)
            with transaction.atomic():
                cfg = AttendanceSettings.objects.select_for_update().get(pk=AttendanceSettings.for_org(org).pk)
                if cfg.phone_clock != value:
                    before = cfg.phone_clock
                    cfg.phone_clock = value
                    cfg.save(update_fields=["phone_clock"])
                    record_audit(organization=org, actor=request.user, action="attendance.settings", target=cfg,
                                 summary=f"Absen: {LABEL[before]} -> {LABEL[value]}",
                                 before={"phone_clock": before}, after={"phone_clock": value})
        if "no_shift_overnight" in request.data:                                                       # G53
            with transaction.atomic():
                cfg = AttendanceSettings.objects.select_for_update().get(pk=AttendanceSettings.for_org(org).pk)
                if cfg.no_shift_overnight != overnight:
                    before, old = cfg.no_shift_overnight, cfg.get_no_shift_overnight_display()
                    cfg.no_shift_overnight = overnight
                    cfg.save(update_fields=["no_shift_overnight"])
                    record_audit(organization=org, actor=request.user, action="attendance.settings", target=cfg,
                                 summary=f"Tap malam lalu pagi, karyawan tanpa shift: {old} -> "
                                         f"{cfg.get_no_shift_overnight_display()}",
                                 before={"no_shift_overnight": before}, after={"no_shift_overnight": overnight})
        return Response({"success": True, "settings": payload(org)})
