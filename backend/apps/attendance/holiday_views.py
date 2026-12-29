# =============================================================================
# === backend/apps/attendance/holiday_views.py ===
# =============================================================================
"""
G45-5a (29 Des 2026) — Pengaturan → Hari libur (holidays.py), HR only.

GET  /api/hr/holidays/?year=2027       {year, years, source, rows: [{key, date, day, name, kind, kind_label, choice, suggested,
                                        event, moved, locked}], own: [other Libur of that year]}
POST /api/hr/holidays/                 {"year": 2027, "answers": {"2027-01-01": {"choice": "libur"},
                                        "2027-02-05": {"choice": "masuk"},
                                        "2027-03-09": {"choice": "libur", "who": {"everyone": false, "site_ids": [...]}}}}
                                       -> the year again + message; 400 with "problems" and nothing saved
GET  /api/hr/holidays/missing/?month=YYYY-MM   national holidays of that pay period nobody decided about
                                       {month, start, end, missing: [{key, date, day, name, absent, worked}]}
     without month: every period still open (draft payrolls, the last period even before its payroll is made, the
     current one and the next 14 days)
"""
from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.permissions import IsCompanyHR

from . import holidays as H
from . import public_holidays as P

AHEAD = 14


class WhoInput(serializers.Serializer):
    everyone = serializers.BooleanField(default=True)
    site_ids = serializers.ListField(child=serializers.UUIDField(), required=False)
    employee_ids = serializers.ListField(child=serializers.UUIDField(), required=False)


class AnswerInput(serializers.Serializer):
    choice = serializers.ChoiceField(choices=[H.LIBUR, H.MASUK])
    who = WhoInput(required=False, allow_null=True)


class HolidaysInput(serializers.Serializer):
    year = serializers.IntegerField(required=False)
    answers = serializers.DictField(child=AnswerInput(), allow_empty=False)

    def validate_answers(self, v):
        if len(v) > 100:
            raise serializers.ValidationError("Terlalu banyak hari sekaligus.")
        return v


def _year(raw):
    try:
        year = int(raw)
    except (TypeError, ValueError):
        year = timezone.localdate().year
    return year if year in P.YEARS else min(P.YEARS, key=lambda y: abs(y - year))


class HolidaysView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        return Response({"success": True, **H.year_payload(request.hr_org, _year(request.query_params.get("year")))})

    def post(self, request):
        ser = HolidaysInput(data=request.data)
        ser.is_valid(raise_exception=True)
        answers = ser.validated_data["answers"]
        try:
            done = H.decide(request.hr_org, request.user, answers)
        except H.HolidayError as err:
            return Response({"success": False, "message": str(err), "problems": err.problems}, status=status.HTTP_400_BAD_REQUEST)
        said = f"{done['changed']} hari libur disimpan." if done["changed"] else "Tidak ada yang berubah."
        if done["recalculated"]:
            said += f" {', '.join(done['recalculated'])} dihitung ulang."
        year = _year(ser.validated_data.get("year") or min(answers)[:4])
        return Response({"success": True, "message": said, **done, **H.year_payload(request.hr_org, year)})


class HolidaysMissingView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        from apps.payroll.models import PayRun
        from .rekap import period_of
        org, month = request.hr_org, request.query_params.get("month")
        y, m, start, end = period_of(org, month)
        if month:
            return Response({"success": True, "month": f"{y}-{m:02d}", "start": start.isoformat(), "end": end.isoformat(),
                             "missing": H.missing_payload(org, start, end)})
        ranges = [(start, max(end, timezone.localdate() + timedelta(days=AHEAD)))]
        last = start - timedelta(days=1)                                           # G45-5c: ended, payroll not made yet
        if timezone.localdate(org.created_at) <= last:                             # (not from before they used SeeGaji)
            ranges.append(period_of(org, f"{last:%Y-%m}")[2:])
        ranges += list(PayRun.objects.filter(organization=org).exclude(status=PayRun.Status.LOCKED)
                       .order_by("-period_start").values_list("period_start", "period_end")[:3])
        found = {x["key"]: x for s, e in ranges for x in H.missing_payload(org, s, e)}
        return Response({"success": True, "missing": [found[k] for k in sorted(found)]})
