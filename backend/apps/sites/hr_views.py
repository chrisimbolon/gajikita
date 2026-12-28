# =============================================================================
# === backend/apps/sites/hr_views.py ===
# =============================================================================
"""
HR's Sites and Shifts screens (G2b, 27 Oct 2026).

  GET/POST   /api/hr/sites/              list / add (optionally with a first pin)
  GET/PATCH  /api/hr/sites/<id>/         one site with its pin history / edit name, kind, code, active
  POST       /api/hr/sites/<id>/pin/     move the pin (adds a row; old pins stay for history)
  GET/POST   /api/hr/shifts/             list / add
  PATCH      /api/hr/shifts/<id>/        edit

Everything is filtered by request.hr_org (see apps/organizations/permissions.py).
"""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit                                                  # G45-3a
from apps.core.changes import differences, labels_text, snapshot
from apps.organizations.permissions import IsCompanyHR, IsCompanyStaffRead   # G38-1

from .models import Shift, Site, SiteLocation


# G45-3a: what the change log says about a location and a shift (a moved pin or another start time moves the absensi)
SITE_LOGGED = {"name": "Nama", "kind": "Jenis", "project_code": "Kode proyek", "is_active": "Aktif"}
SHIFT_LOGGED = {"name": "Nama", "start_time": "Jam mulai", "end_time": "Jam selesai", "saturday_end_time": "Sabtu selesai jam",
                "grace_minutes": "Toleransi terlambat (menit)", "working_days": "Hari kerja", "is_active": "Aktif"}


def _log(request, what, action, target, **more):
    record_audit(organization=request.hr_org, actor=request.user, action=action, target=target, summary=what, **more)


def _save_logged(request, ser, fields, word, action):
    """Save an edit and write what changed, together."""
    with transaction.atomic():
        was = snapshot(ser.instance, fields)
        obj = ser.save()
        changes = differences(was, snapshot(obj, fields), fields)
        if changes:
            _log(request, f"{word} {obj.name}: {labels_text(changes)}", action, obj, changes=changes)
    return obj


def _pin_text(loc):
    return "(belum ada)" if loc is None else f"{loc.latitude:.6f}, {loc.longitude:.6f} · radius {loc.radius_m} m"


def _move_pin(request, site, d):
    with transaction.atomic():
        was = _pin_text(site.location_at())
        site.move_pin(_six(d["latitude"]), _six(d["longitude"]), radius_m=d.get("radius_m"))
        _log(request, f"Lokasi {site.name}: titik absen {'dipasang' if was.startswith('(') else 'dipindah'}", "site.pin", site,
             changes=[{"key": "pin", "label": "Titik & radius", "before": was, "after": _pin_text(site.location_at())}])


def _loc(loc):
    if loc is None:
        return None
    return {"id": str(loc.id), "latitude": float(loc.latitude), "longitude": float(loc.longitude),
            "radius_m": loc.radius_m, "valid_from": loc.valid_from.isoformat()}


def _six(value):
    return Decimal(str(round(float(value), 6)))


# ── sites ──
class SiteSerializer(serializers.ModelSerializer):
    location = serializers.SerializerMethodField()
    employee_count = serializers.SerializerMethodField()

    class Meta:
        model = Site
        fields = ["id", "name", "kind", "project_code", "is_active", "location", "employee_count", "created_at"]
        read_only_fields = ["id", "created_at"]

    def get_location(self, obj):
        return _loc(obj.location_at())

    def get_employee_count(self, obj):
        return getattr(obj, "n_employees", None)

    def validate_name(self, value):
        value = value.strip()
        qs = Site.objects.filter(organization=self.context["org"], name__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Nama lokasi sudah dipakai.")
        return value


class PinSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    radius_m = serializers.IntegerField(min_value=20, max_value=5000, required=False)


class SiteListView(APIView):
    permission_classes = [IsCompanyStaffRead]                                     # G38-1: Staf HR too

    def get(self, request):
        sites = (Site.objects.filter(organization=request.hr_org)
                 .annotate(n_employees=Count("employees", distinct=True)).order_by("-is_active", "name"))
        return Response({"success": True, "sites": SiteSerializer(sites, many=True, context={"org": request.hr_org}).data})

    def post(self, request):
        ser = SiteSerializer(data=request.data, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        pin = None
        if request.data.get("latitude") not in (None, "") and request.data.get("longitude") not in (None, ""):
            pin = PinSerializer(data=request.data)
            pin.is_valid(raise_exception=True)
        with transaction.atomic():                                                          # G45-3a
            site = ser.save(organization=request.hr_org)
            _log(request, f"Lokasi {site.name} ditambah", "site.add", site)
            if pin is not None:
                _move_pin(request, site, pin.validated_data)
        return Response({"success": True, "site": SiteSerializer(site, context={"org": request.hr_org}).data},
                        status=status.HTTP_201_CREATED)


class SiteDetailView(APIView):
    permission_classes = [IsCompanyStaffRead]                                    # G38-3: Staf HR reads, HR changes

    def _site(self, request, pk):
        return get_object_or_404(Site, pk=pk, organization=request.hr_org)

    def _payload(self, request, site):
        data = SiteSerializer(site, context={"org": request.hr_org}).data
        data["history"] = [_loc(l) for l in site.locations.order_by("-valid_from")]
        return data

    def get(self, request, pk):
        return Response({"success": True, "site": self._payload(request, self._site(request, pk))})

    def patch(self, request, pk):
        site = self._site(request, pk)
        ser = SiteSerializer(site, data=request.data, partial=True, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        _save_logged(request, ser, SITE_LOGGED, "Lokasi", "site.edit")
        return Response({"success": True, "site": self._payload(request, site)})


class SitePinView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        site = get_object_or_404(Site, pk=pk, organization=request.hr_org)
        ser = PinSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            _move_pin(request, site, d)
        except DjangoValidationError as err:
            return Response({"success": False, "errors": err.message_dict}, status=status.HTTP_400_BAD_REQUEST)
        data = SiteSerializer(site, context={"org": request.hr_org}).data
        data["history"] = [_loc(l) for l in site.locations.order_by("-valid_from")]
        return Response({"success": True, "site": data}, status=status.HTTP_201_CREATED)


# ── shifts ──
class ShiftSerializer(serializers.ModelSerializer):
    crosses_midnight = serializers.BooleanField(read_only=True)

    class Meta:
        model = Shift
        fields = ["id", "name", "start_time", "end_time", "grace_minutes", "working_days", "is_active",
                  "crosses_midnight", "saturday_end_time"]                             # G17-5
        read_only_fields = ["id"]

    def validate_name(self, value):
        value = value.strip()
        qs = Shift.objects.filter(organization=self.context["org"], name__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Nama shift sudah dipakai.")
        return value

    def validate(self, attrs):
        probe = Shift(organization=self.context["org"])
        for field in ("name", "start_time", "end_time", "grace_minutes", "working_days", "is_active"):
            value = attrs.get(field, getattr(self.instance, field, None) if self.instance else None)
            if value is not None:
                setattr(probe, field, value)
        try:
            probe.clean()
        except DjangoValidationError as err:
            raise serializers.ValidationError(err.message_dict)
        return attrs


class ShiftListView(APIView):
    permission_classes = [IsCompanyStaffRead]                                     # G38-1: Staf HR too

    def get(self, request):
        shifts = Shift.objects.filter(organization=request.hr_org).order_by("-is_active", "start_time", "name")
        return Response({"success": True, "shifts": ShiftSerializer(shifts, many=True, context={"org": request.hr_org}).data})

    def post(self, request):
        ser = ShiftSerializer(data=request.data, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        with transaction.atomic():                                                          # G45-3a
            shift = ser.save(organization=request.hr_org)
            _log(request, f"Shift {shift.name} ditambah ({shift.start_time:%H:%M}-{shift.end_time:%H:%M})", "shift.add", shift)
        return Response({"success": True, "shift": ShiftSerializer(shift, context={"org": request.hr_org}).data},
                        status=status.HTTP_201_CREATED)


class ShiftDetailView(APIView):
    permission_classes = [IsCompanyHR]

    def patch(self, request, pk):
        shift = get_object_or_404(Shift, pk=pk, organization=request.hr_org)
        ser = ShiftSerializer(shift, data=request.data, partial=True, context={"org": request.hr_org})
        ser.is_valid(raise_exception=True)
        _save_logged(request, ser, SHIFT_LOGGED, "Shift", "shift.edit")
        return Response({"success": True, "shift": ShiftSerializer(shift, context={"org": request.hr_org}).data})
