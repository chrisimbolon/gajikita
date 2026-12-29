# =============================================================================
# === backend/apps/attendance/meal_views.py ===
# =============================================================================
"""
G46a (29 Des 2026) — uang makan per day (meal_choice.py). HR, and Staf HR with «Perlu Tinjau: Ubah»: counts only, never
rupiah (NoMoneyForStaff), and never their own day.

GET  /api/hr/attendance/meals/?employee=<id>&date=YYYY-MM-DD
     {person, team, modes, payers, max}. person and every row of team: {employee, employee_no, name, out, ruled, count,
     choice, blocked, own}. team = who was present that day, for «Terapkan juga ke…», the asked person left out.
POST /api/hr/attendance/meals/
     {"date", "employees": [ids], "mode": "rule" | "none" | "set", "count"?, "paid_by"?, "note"?, "dry_run"?}
     All or nothing; 400 with "problems" [{employee, name, message}]. The answer: {changed, people, message}.
"""
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.money import NoMoneyForStaff
from apps.organizations.permissions import IsCompanyStaff, own_problem

from . import meal_choice as M
from .attendance_log import hhmm


class _Ask(serializers.Serializer):
    employee = serializers.UUIDField()
    date = serializers.DateField()


class _Save(serializers.Serializer):
    date = serializers.DateField()
    employees = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=300)
    mode = serializers.ChoiceField(choices=list(M.MODES))
    count = serializers.IntegerField(required=False, allow_null=True, default=None)
    paid_by = serializers.CharField(required=False, allow_blank=True, default="", max_length=12)
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=400)
    dry_run = serializers.BooleanField(required=False, default=False)


class MealDecisionView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyStaff]

    def get(self, request):
        ask = _Ask(data=request.query_params)
        ask.is_valid(raise_exception=True)
        org, date = request.hr_org, ask.validated_data["date"]
        one = get_object_or_404(Employee, organization=org, pk=ask.validated_data["employee"])
        from apps.payroll.payrun import employees_in_period
        people = list(employees_in_period(org, date, date))
        if one.pk not in {e.pk for e in people}:
            people.append(one)
        traces = M.day_traces(org, date, people)
        run_locked, day_locked = M.locked_ids(org, date, [e.pk for e in people])

        def row(e):
            t, own = traces.get(e.pk), own_problem(request, e.pk) or ""
            choice = t["meal_hr"] if t else None
            return {"employee": str(e.pk), "employee_no": e.employee_no, "name": e.full_name,
                    "out": hhmm(t["last_out"]) if t else None, "present": bool(t and t["present"]),
                    "ruled": t["meal_ruled"] if t else 0, "count": t["meal"] if t else 0,
                    "waiting": bool(t and t["meal_wait"]),                       # the rule waits for the lembur decision
                    "choice": choice.payload() if choice else None, "own": bool(own),
                    "blocked": M.blocker(e, t, date, run_locked or ("Hari ini" if e.pk in day_locked else ""), own)}
        rows = {e.pk: row(e) for e in people}
        return Response({
            "date": date.isoformat(), "person": rows.pop(one.pk),
            "team": [r for r in rows.values() if r["present"] or r["choice"]],
            "modes": [{"key": k, "label": v} for k, v in M.MODES.items()],
            "payers": [{"key": k, "label": v} for k, v in M.PAID_BY.items()], "max": M.MAX})

    def post(self, request):
        ser = _Save(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            done = M.decide(request.hr_org, request.user, d["date"], d["employees"], d["mode"], d["count"], d["paid_by"], d["note"],
                            own_problem=lambda pk: own_problem(request, pk) or "", dry_run=d["dry_run"])
        except M.Refused as err:
            return Response({"success": False, "message": str(err), "problems": err.problems}, status=status.HTTP_400_BAD_REQUEST)
        n = done["changed"]
        return Response({"success": True, "dry_run": d["dry_run"], **done,
                         "message": "Tidak ada yang berubah." if not n else f"Uang makan {d['date']:%d-%m-%Y} disimpan"
                                    + (f" untuk {n} orang." if n > 1 else ".")})
