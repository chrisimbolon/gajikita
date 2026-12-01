# =============================================================================
# === backend/apps/attendance/team_dl.py ===
# =============================================================================
"""
G25-3 (1 Des 2026) — the atasan (SPV) records tugas luar (DL) for his crew on the phone (design note v0.3, section 6).

  GET  /api/worker/overtime/                    team.dl: the DL days he recorded in the last 35 days and ahead
  POST /api/worker/overtime/dl/                 {people: [ids], start_date, end_date, reason}
  POST /api/worker/overtime/dl/<id>/cancel/     his own DL day, while it starts inside the 7 days and is not locked

A DL is exactly HR's "Tandai tugas luar" (G17-3): a one-day "tidak wajib absen" period per person per date with the
reason "Tugas luar: <tugas>", created_by = his phone login. So it is paid as today: a full working day, no late /
early fine, no ½ day, no automatic lembur or uang makan from the taps (lembur that day only with a decision, e.g. his
verification of an SPL). Defaults agreed with Chris (WA questions 1-5 to Anthony, 1 Des): the SPV creates it, it is
final, full days only, up to 7 days back. HR sees it in Siap gajian? and on the employee (Tidak wajib absen), can
delete a day there, and "Urungkan" undoes a whole save. Days already covered by a period are skipped, never doubled.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import AuditEntry

from . import supervisor as V
from .models import AttendanceDay, AttendanceExemption
from .review_overtime import new_batch
from .team_verify import _locked_ranges
from .team_views import LOCKED, NOT_ATASAN, _bad, _forbidden, _me_or_403, crew_of, home


def _emp(e):
    return {"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}


def _dates(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def dl_rows(me, org, today):
    """The DL days he recorded himself, from VERIFY_DAYS back, newest first."""
    if not me.user_id:
        return []
    since = today - timedelta(days=V.VERIFY_DAYS)
    earliest, _ = V.window(today)
    xs = list(AttendanceExemption.objects.filter(organization=org, created_by_id=me.user_id, start__gte=since,
                                                 reason__startswith=V.DL_PREFIX)
              .select_related("employee").order_by("-start", "employee__full_name")[:300])
    if not xs:
        return []
    last = max(x.start for x in xs)
    ranges = _locked_ranges(org, since, last)
    locked_days = set(AttendanceDay.objects.filter(organization=org, employee_id__in={x.employee_id for x in xs},
                                                   date__gte=since, date__lte=last, is_locked=True)
                      .values_list("employee_id", "date"))
    rows = []
    for x in xs:
        locked = (x.employee_id, x.start) in locked_days or any(s <= x.start <= e for s, e in ranges)
        rows.append({"id": str(x.pk), "employee": _emp(x.employee), "date": x.start.isoformat(),
                     "reason": x.reason[len(V.DL_PREFIX):], "locked": locked,
                     "can_cancel": not locked and x.start == x.end and x.start >= earliest})
    return rows


class DLInput(serializers.Serializer):
    people = serializers.ListField(child=serializers.UUIDField(), allow_empty=True, max_length=V.MAX_PEOPLE + 1)
    start_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=300, allow_blank=True)


class DLCreateView(APIView):
    """The SPV records tugas luar for people of his crew: one "tidak wajib absen" day per person per date."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        crew = crew_of(me, today)
        if not crew:
            return _forbidden(NOT_ATASAN)
        ser = DLInput(data=request.data)
        if not ser.is_valid():
            return _bad("Periksa isian: nama, tanggal dan tugasnya.")
        d = ser.validated_data
        start = d["start_date"]
        end = d.get("end_date") or start
        people = [str(p) for p in d["people"]]
        by_id = {str(e.pk): e for e in crew}
        problem = V.dl_dates_problem(start, end, today) or V.dl_problem(str(me.pk), people, set(by_id), d["reason"])
        if problem:
            return _bad(problem)
        org = me.organization
        if _locked_ranges(org, start, end) or AttendanceDay.objects.filter(
                organization=org, employee_id__in=people, date__gte=start, date__lte=end, is_locked=True).exists():
            return _bad(LOCKED)
        text = d["reason"].strip()
        reason = f"{V.DL_PREFIX}{text}"
        batch, audits, done, skipped = new_batch(), [], 0, 0
        with transaction.atomic():
            for pid in people:
                emp = by_id[pid]
                periods = list(AttendanceExemption.objects.select_for_update().filter(employee=emp, start__lte=end)
                               .filter(Q(end__isnull=True) | Q(end__gte=start)).values_list("start", "end"))
                for day in _dates(start, end):
                    if any(s <= day and (e is None or day <= e) for s, e in periods):
                        skipped += 1
                        continue
                    x = AttendanceExemption.objects.create(organization=org, employee=emp, start=day, end=day,
                                                           reason=reason, created_by=request.user)
                    audits.append(AuditEntry(
                        organization=org, actor=request.user, action="attendance.exemption_create",
                        target_type=emp._meta.label_lower, target_id=str(emp.pk),
                        summary=f"{emp.full_name}: tugas luar {day:%d-%m-%Y} ({text}), dari atasan {me.full_name}"[:255],
                        data={"exemption": str(x.pk), "start": day.isoformat(), "end": day.isoformat(),
                              "reason": reason, "batch": batch, "atasan": me.full_name, "source": "atasan"}))
                    done += 1
            AuditEntry.objects.bulk_create(audits, batch_size=500)
        body = home(me)
        if done:
            body["message"] = f"Tugas luar dicatat: {done} hari ({len(people)} orang)." + \
                              (f" {skipped} hari dilewati (sudah tugas luar / tidak wajib absen)." if skipped else "")
        else:
            body["message"] = "Tidak ada yang dicatat: semua hari itu sudah tugas luar / tidak wajib absen."
        return Response(body, status=status.HTTP_201_CREATED if done else status.HTTP_200_OK)


class DLCancelView(APIView):
    """He removes one DL day he recorded himself (a mistake), while it is inside the 7 days and not locked."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        org = me.organization
        today = timezone.localdate()
        with transaction.atomic():
            x = get_object_or_404(AttendanceExemption.objects.select_for_update().select_related("employee"), pk=pk,
                                  organization=org, created_by_id=me.user_id, reason__startswith=V.DL_PREFIX)
            earliest, _ = V.window(today)
            if x.start != x.end or x.start < earliest:
                return _bad(f"Sudah lebih dari {V.SUSULAN_DAYS} hari. Hubungi HR untuk mengubahnya.")
            if _locked_ranges(org, x.start, x.start) or AttendanceDay.objects.filter(
                    organization=org, employee=x.employee, date=x.start, is_locked=True).exists():
                return _bad(LOCKED)
            emp, day, reason = x.employee, x.start, x.reason
            before = {"exemption": str(x.pk), "start": day.isoformat(), "end": day.isoformat(), "reason": reason}
            x.delete()
            AuditEntry.objects.create(
                organization=org, actor=request.user, action="attendance.exemption_delete",
                target_type=emp._meta.label_lower, target_id=str(emp.pk),
                summary=f"{emp.full_name}: tugas luar {day:%d-%m-%Y} dibatalkan atasan {me.full_name}"[:255],
                data={"before": before, "atasan": me.full_name, "source": "atasan"})
        body = home(me)
        body["message"] = f"Tugas luar {emp.full_name} {day:%d-%m-%Y} dibatalkan."
        return Response(body)
