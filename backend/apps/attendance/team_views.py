# =============================================================================
# === backend/apps/attendance/team_views.py ===
# =============================================================================
"""
G25-1 (30 Nov 2026) — lembur from the phone: the atasan (SPV) orders it for his crew, each worker answers.

  GET   /api/worker/overtime/                       my orders to answer; for an atasan also his crew, the orders for
                                                     his crew (his own and HR's), "lembur tanpa perintah" of his crew
                                                     in the last 7 days, the sites and the overtime rounding
  GET   /api/worker/overtime/?brief=1               counts only, for the badge on the phone home
  POST  /api/worker/overtime/answer/<row id>/        {answer: "yes" | "no", reason}  (my row on an order)
  POST  /api/worker/overtime/orders/                 a new order (atasan)
  PATCH /api/worker/overtime/orders/<id>/            change his own order
  POST  /api/worker/overtime/orders/<id>/cancel/     cancel his own order {note}

The order is the same SPL as HR's (OvertimeOrder, numbered with HR's), with source "phone", issued_by = the SPV and
every person's consent "pending" until he answers. The rules are in supervisor.py (crew only, never himself, 7 days
back at most, Lab / Pompa only for people marked so). An SPV can change or cancel only his own phone order, only
while it starts inside the 7 days, no day of it is decided and its payroll is not locked; HR can always do it from
Lembur -> SPL. Changing the dates, work, times or location asks everyone again (their consent goes back to "belum").
Every write is audited (the same actions as HR's SPL page), with the SPV's or the worker's login as the actor.
An order pays nothing by itself under "Keputusan per hari" (DKCB): the day is decided by the SPV's verification
(G25-2) or HR. Under "Mode SPL" it pays undecided days as HR's SPLs do (Pompa: no lembur hours).
"""
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.payroll.models import PayrollSettings
from apps.sites.models import Site

from . import spl as S
from . import supervisor as V
from .day_status import Status
from .models import AttendanceDay, OvertimeOrder, OvertimeOrderPerson
from .review import evaluate, leaves_between, night_context
from .spl_views import _create_numbered, _d, _locked, _snapshot, _t
from .views import NOT_AN_EMPLOYEE, _my_employee

RECENT_DAYS = 14                 # orders that ended up to two weeks ago stay on the phone
LOCKED = "Payroll periode itu sudah dikunci HR. Hubungi HR bila perlu diubah."
NOT_ATASAN = "Anda bukan atasan siapa pun. Atasan diatur HR di menu Karyawan."
PHONE = OvertimeOrder.Source.PHONE
ACTIVE = OvertimeOrder.Status.ACTIVE


def _forbidden(message=NOT_AN_EMPLOYEE):
    return Response({"success": False, "message": message}, status=status.HTTP_403_FORBIDDEN)


def _bad(message):
    return Response({"success": False, "message": message}, status=status.HTTP_400_BAD_REQUEST)


def crew_of(me, today=None):
    """The people whose atasan is `me` and who still work here, by name."""
    today = today or timezone.localdate()
    return list(Employee.objects.filter(organization_id=me.organization_id, mandor=me, status=Employee.Status.ACTIVE)
                .filter(Q(end_date__isnull=True) | Q(end_date__gte=today)).order_by("full_name"))


def _crew_map(crew):
    return {str(e.pk): {"name": e.full_name, "eligible": e.overtime_eligible, "dual": e.overtime_or_incentive}
            for e in crew}


def _rules(org):
    cfg = PayrollSettings.for_org(org)
    return {"overtime_mode": cfg.overtime_mode, "overtime_rounding": cfg.overtime_rounding,
            "rest_day_rate": str(cfg.flat_rest_day) if cfg.overtime_mode == "flat" else None}


def _site(x):
    return {"id": str(x.site_id), "name": x.site.name} if x.site_id else None


def _order_head(x):
    return {"id": str(x.pk), "number": x.number, "start_date": x.start_date.isoformat(),
            "end_date": x.end_date.isoformat(), "work": x.work, "site": _site(x),
            "planned_start": _t(x.planned_start), "planned_end": _t(x.planned_end),
            "issued_by": x.issued_by_name or "HR", "from_phone": x.source == PHONE, "note": x.note}


def _decided(x):
    """Any day of the order's people inside its dates already decided (by HR, or in G25-2 by the atasan)."""
    ids = [p.employee_id for p in x.people.all()]
    return AttendanceDay.objects.filter(organization_id=x.organization_id, employee_id__in=ids,
                                        date__gte=x.start_date, date__lte=x.end_date).exclude(decision="").exists()


def change_problem(x, me, today):
    """Why `me` can't change or cancel this order from the phone (None = he can)."""
    if x.source != PHONE or x.issued_by_id != me.pk:
        return "Perintah ini dibuat HR atau atasan lain. Hubungi HR untuk mengubahnya."
    if x.status != ACTIVE:
        return "Perintah lembur ini sudah dibatalkan."
    earliest, _ = V.window(today)
    if x.start_date < earliest:
        return f"Sudah lebih dari {V.SUSULAN_DAYS} hari. Hubungi HR untuk mengubahnya."
    if _locked(x.organization, [(x.start_date, x.end_date)]):
        return LOCKED
    if _decided(x):
        return "Sudah ada hari yang diputuskan untuk perintah ini. Hubungi HR untuk mengubahnya."
    return None


def _unmatched(org, crew, start, end):
    """The crew's days start..end with lembur in the taps, no order covering them, not decided, not locked."""
    ids = [e.pk for e in crew]
    if not ids:
        return []
    index = S.spl_index(org.id, ids, start, end)
    ctx = night_context(org.id, ids, start, end)
    leaves = leaves_between(org.id, start, end)
    now = timezone.now()
    out = []
    days = (AttendanceDay.objects.filter(organization=org, employee_id__in=ids, date__gte=start, date__lte=end)
            .select_related("employee", "employee__default_shift", "shift").prefetch_related("events__site"))
    for day in days:
        if day.decision or day.overtime_approved_minutes is not None or day.is_locked:
            continue
        if (day.employee_id, day.date) in index:
            continue
        r = evaluate(day, now, leave=leaves.get((day.employee_id, day.date), ""), ctx=ctx)
        proposed = r.overtime_proposed_minutes or 0
        if not proposed:
            continue
        out.append({"employee": {"id": str(day.employee_id), "full_name": day.employee.full_name,
                                 "employee_no": day.employee.employee_no},
                    "date": day.date.isoformat(), "minutes": proposed,
                    "rest_day": bool(Status.DAY_OFF_WORK in r.tags or r.holiday),
                    "in": r.first_in.isoformat() if r.first_in else None,
                    "out": r.last_out.isoformat() if r.last_out else None})
    out.sort(key=lambda u: (u["date"], u["employee"]["full_name"]), reverse=True)
    return out


def home(me, brief=False):
    """Everything the phone's Lembur screen shows (or, brief, the two counts for the home badge)."""
    org = me.organization
    today = timezone.localdate()
    since = today - timedelta(days=RECENT_DAYS)
    rows = list(OvertimeOrderPerson.objects
                .filter(employee=me, order__status=ACTIVE, order__end_date__gte=since)
                .select_related("order", "order__site").order_by("order__start_date", "order__number"))
    crew = crew_of(me, today)
    if brief:
        return {"success": True, "is_atasan": bool(crew),
                "to_answer": sum(1 for p in rows if p.consent == S.CONSENT_PENDING)}
    locked = {}

    def is_locked(x):
        if x.pk not in locked:
            locked[x.pk] = bool(_locked(org, [(x.start_date, x.end_date)]))
        return locked[x.pk]

    body = {"success": True, "employee": {"id": str(me.pk), "full_name": me.full_name},
            "atasan": me.mandor.full_name if me.mandor_id else None, "is_atasan": bool(crew),
            "mine": [{"id": str(p.pk), "consent": p.consent, "pay_as": p.pay_as, "order": _order_head(p.order),
                      "can_answer": not is_locked(p.order)} for p in rows]}
    if crew:
        earliest, latest = V.window(today)
        crew_ids = [e.pk for e in crew]
        orders = (OvertimeOrder.objects.filter(organization=org, status=ACTIVE, end_date__gte=since)
                  .filter(Q(issued_by=me) | Q(people__employee_id__in=crew_ids)).distinct()
                  .select_related("site", "organization").prefetch_related("people__employee")
                  .order_by("-start_date", "-number"))[:60]
        team_orders = []
        for x in orders:
            why = change_problem(x, me, today)
            team_orders.append({**_order_head(x), "can_change": why is None,
                                "change_note": "" if why is None or x.issued_by_id != me.pk else why,
                                "people": [{"id": str(p.employee_id), "full_name": p.employee.full_name,
                                            "employee_no": p.employee.employee_no, "consent": p.consent,
                                            "pay_as": p.pay_as}
                                           for p in sorted(x.people.all(), key=lambda p: p.employee.full_name)]})
        body["team"] = {
            "crew": [{"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no,
                      "overtime_eligible": e.overtime_eligible, "overtime_or_incentive": e.overtime_or_incentive}
                     for e in crew],
            "earliest": earliest.isoformat(), "latest": latest.isoformat(), "max_days": V.MAX_DAYS,
            "orders": team_orders,
            "unmatched": _unmatched(org, crew, earliest, today),
            "sites": [{"id": str(s.pk), "name": s.name} for s in Site.objects.filter(organization=org, is_active=True)
                      .order_by("name")],
            "rules": _rules(org),
        }
    return body


class OrderInput(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    work = serializers.CharField(max_length=200, allow_blank=True)
    site = serializers.UUIDField(required=False, allow_null=True)
    planned_start = serializers.TimeField(required=False, allow_null=True)
    planned_end = serializers.TimeField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    people = serializers.ListField(child=serializers.DictField(), allow_empty=True, max_length=V.MAX_PEOPLE)


def _read(me, data, today):
    """-> (fields, [(employee, pay_as)]) or a message."""
    ser = OrderInput(data=data)
    if not ser.is_valid():
        return "Periksa isian: tanggal, pekerjaan dan nama."
    d = ser.validated_data
    start = d["start_date"]
    end = d.get("end_date") or start
    problem = V.dates_problem(start, end, today) or V.text_problem(d["work"], d.get("planned_start"),
                                                                     d.get("planned_end"))
    if problem:
        return problem
    wanted = []
    for item in d["people"]:
        try:
            employee_id = str(uuid.UUID(str(item.get("employee"))))
        except (ValueError, TypeError, AttributeError):
            return "Ada nama yang tidak dikenal. Muat ulang halaman, lalu pilih lagi."
        wanted.append((employee_id, str(item.get("pay_as") or S.OVERTIME)))
    crew = crew_of(me, today)
    problem = V.people_problem(str(me.pk), wanted, _crew_map(crew))
    if problem:
        return problem
    site = None
    if d.get("site"):
        site = Site.objects.filter(organization_id=me.organization_id, pk=d["site"]).first()
        if site is None:
            return "Lokasi tidak ditemukan."
    by_id = {str(e.pk): e for e in crew}
    fields = {"start_date": start, "end_date": end, "work": d["work"].strip(), "site": site,
              "planned_start": d.get("planned_start"), "planned_end": d.get("planned_end"),
              "note": (d.get("note") or "").strip()}
    return fields, [(by_id[e], pay_as) for e, pay_as in wanted]


def _dates(x):
    return _d(x.start_date) + (f" s/d {_d(x.end_date)}" if x.end_date != x.start_date else "")


class OvertimeHomeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = _my_employee(request.user)
        if me is None:
            return _forbidden()
        return Response(home(me, brief=request.query_params.get("brief") == "1"))


class AnswerView(APIView):
    """The worker says yes or no to an order he is on (UU 27/2026 Pasal 116 ayat 1 huruf a)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me = _my_employee(request.user)
        if me is None:
            return _forbidden()
        answer = request.data.get("answer")
        if answer not in (S.CONSENT_YES, S.CONSENT_NO):
            return _bad("Pilih Setuju atau Tidak setuju.")
        reason = str(request.data.get("reason") or "").strip()[:200]
        with transaction.atomic():
            p = get_object_or_404(OvertimeOrderPerson.objects.select_for_update().select_related("order"),
                                  pk=pk, employee=me)
            x = p.order
            if x.status != ACTIVE:
                return _bad("Perintah lembur ini sudah dibatalkan.")
            if _locked(x.organization, [(x.start_date, x.end_date)]):
                return _bad(LOCKED)
            if p.consent != answer or p.consent_via != "phone":
                before = p.consent
                p.consent, p.consent_via, p.consent_at = answer, "phone", timezone.now()
                p.save(update_fields=["consent", "consent_via", "consent_at"])
                word = "setuju" if answer == S.CONSENT_YES else "tidak setuju"
                record_audit(organization=x.organization, actor=request.user, action="attendance.spl_consent",
                             target=x, summary=f"SPL {x.number}: {me.full_name} {word} (HP)" +
                                               (f": {reason}" if reason else ""),
                             before={"consent": before}, after={"consent": answer, "reason": reason})
        body = home(me)
        body["message"] = ("Terima kasih, persetujuan tercatat." if answer == S.CONSENT_YES
                           else "Tercatat: Anda tidak setuju. Atasan Anda melihatnya di HP-nya.")
        return Response(body)


class OrderCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me = _my_employee(request.user)
        if me is None:
            return _forbidden()
        today = timezone.localdate()
        if not crew_of(me, today):
            return _forbidden(NOT_ATASAN)
        got = _read(me, request.data, today)
        if isinstance(got, str):
            return _bad(got)
        fields, pairs = got
        org = me.organization
        if _locked(org, [(fields["start_date"], fields["end_date"])]):
            return _bad(LOCKED)
        with transaction.atomic():
            x = _create_numbered(org, request.user, {**fields, "issued_by": me, "issued_by_name": me.full_name},
                                 source=PHONE)
            for e, pay_as in pairs:
                OvertimeOrderPerson.objects.create(organization=org, order=x, employee=e, pay_as=pay_as,
                                                   consent=S.CONSENT_PENDING, consent_via="", consent_at=None)
            record_audit(organization=org, actor=request.user, action="attendance.spl_create", target=x,
                         summary=f"SPL {x.number} dari HP {me.full_name}: {x.work}, {_dates(x)}, {len(pairs)} orang",
                         after=_snapshot(x))
        body = home(me)
        body["message"] = f"Perintah lembur {x.number} terkirim ke {len(pairs)} orang. Mereka menjawab di HP masing-masing."
        return Response(body, status=status.HTTP_201_CREATED)


class OrderDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        me = _my_employee(request.user)
        if me is None:
            return _forbidden()
        today = timezone.localdate()
        org = me.organization
        x = get_object_or_404(OvertimeOrder.objects.select_related("organization").prefetch_related("people__employee"),
                              pk=pk, organization=org)
        why = change_problem(x, me, today)
        if why:
            return _bad(why)
        got = _read(me, request.data, today)
        if isinstance(got, str):
            return _bad(got)
        fields, pairs = got
        if _locked(org, [(fields["start_date"], fields["end_date"])]):
            return _bad(LOCKED)
        before_terms = {"start": x.start_date, "end": x.end_date, "work": x.work, "planned_start": x.planned_start,
                        "planned_end": x.planned_end, "site": x.site_id}
        after_terms = {"start": fields["start_date"], "end": fields["end_date"], "work": fields["work"],
                       "planned_start": fields["planned_start"], "planned_end": fields["planned_end"],
                       "site": fields["site"].pk if fields["site"] else None}
        ask_again = V.changes_need_new_consent(before_terms, after_terms)
        with transaction.atomic():
            before = _snapshot(x)
            for k, v in fields.items():
                setattr(x, k, v)
            x.save()
            keep = {p.employee_id: p for p in OvertimeOrderPerson.objects.select_for_update().filter(order=x)}
            wanted = {e.pk for e, _ in pairs}
            OvertimeOrderPerson.objects.filter(order=x).exclude(employee_id__in=wanted).delete()
            for e, pay_as in pairs:
                p = keep.get(e.pk)
                if p is None:
                    OvertimeOrderPerson.objects.create(organization=org, order=x, employee=e, pay_as=pay_as,
                                                       consent=S.CONSENT_PENDING, consent_via="", consent_at=None)
                    continue
                changed = []
                if p.pay_as != pay_as:
                    p.pay_as = pay_as
                    changed.append("pay_as")
                if ask_again and (p.consent != S.CONSENT_PENDING or p.consent_via):
                    p.consent, p.consent_via, p.consent_at = S.CONSENT_PENDING, "", None
                    changed += ["consent", "consent_via", "consent_at"]
                if changed:
                    p.save(update_fields=changed)
            x = OvertimeOrder.objects.prefetch_related("people__employee").get(pk=x.pk)
            record_audit(organization=org, actor=request.user, action="attendance.spl_update", target=x,
                         summary=f"SPL {x.number} diubah dari HP {me.full_name}" +
                                 (" (persetujuan diminta ulang)" if ask_again else ""),
                         before=before, after=_snapshot(x))
        body = home(me)
        body["message"] = f"Perintah lembur {x.number} disimpan." + \
                          (" Semua orang diminta menjawab lagi." if ask_again else "")
        return Response(body)


class OrderCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me = _my_employee(request.user)
        if me is None:
            return _forbidden()
        org = me.organization
        x = get_object_or_404(OvertimeOrder.objects.select_related("organization").prefetch_related("people__employee"),
                              pk=pk, organization=org)
        why = change_problem(x, me, timezone.localdate())
        if why:
            return _bad(why)
        note = str(request.data.get("note") or "").strip()[:200]
        with transaction.atomic():
            before = _snapshot(x)
            x.status, x.cancel_note = OvertimeOrder.Status.CANCELLED, note
            x.save(update_fields=["status", "cancel_note", "updated_at"])
            record_audit(organization=org, actor=request.user, action="attendance.spl_cancel", target=x,
                         summary=f"SPL {x.number} dibatalkan dari HP {me.full_name}" + (f": {note}" if note else ""),
                         before=before, after=_snapshot(x))
        body = home(me)
        body["message"] = f"Perintah lembur {x.number} dibatalkan."
        return Response(body)
