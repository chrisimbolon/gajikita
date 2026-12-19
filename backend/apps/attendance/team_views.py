# =============================================================================
# === backend/apps/attendance/team_views.py ===
# =============================================================================
"""
G25-1 (30 Nov 2026) — lembur from the phone. G25-1b (30 Nov evening, Anthony's call): the worker asks first.

  The flow (design note v0.3, section 5):
    1. the atasan (SPV) posts a RENCANA lembur (today or later)                       POST  plans/
    2. his crew tap "Ikut lembur" before the work (= the request and the consent)   POST  plans/<id>/join/
       ... or take it back while he hasn't decided                                  POST  plans/<id>/leave/
    3. he accepts or refuses each one (Lab / Pompa)                                  POST  plans/<id>/decide/
       and sends it to HR (joining closes)                                           POST  plans/<id>/send/
    Lembur nobody asked for: he records it from his manual log ("Catat dari log", work already done, at most
    7 days back); that record counts as the worker's consent                        POST  orders/

  GET   /api/worker/overtime/                       my SPLs, my atasan's open rencana; for an atasan also his crew,
                                                     the SPLs for his crew (his own and HR's), "lembur tanpa
                                                     pengajuan" of his crew in the last 7 days, sites, rounding
  GET   /api/worker/overtime/?brief=1               counts only, for the badge on the phone home
  POST  /api/worker/overtime/answer/<row id>/        {answer: "yes" | "no", reason}  (my row, when asked)
  PATCH /api/worker/overtime/orders/<id>/            change his own "Catat dari log"
  PATCH /api/worker/overtime/plans/<id>/             change his own rencana (dates, work, times, location)
  POST  /api/worker/overtime/orders/<id>/cancel/     cancel his own SPL or rencana {note}

Both are the same SPL as HR's (OvertimeOrder, numbered with HR's), source "phone", issued_by = the SPV; a rencana has
kind "plan". Only accepted people (approval "approved") are covered by an SPL (spl.spl_index); someone who asked and
was not decided yet, or was refused, never is. The rules are in supervisor.py. An SPV can change, decide or cancel only
his own phone SPL, only while it starts inside the 7 days, no accepted person's day is decided and its payroll is not
locked; HR can always do it from Lembur -> SPL. Changing a rencana's dates, work, times or location asks the people who
said yes again. Every write is audited, with the SPV's or the worker's login as the actor.
An SPL pays nothing by itself under "Keputusan per hari" (DKCB): the day is decided by the SPV's verification (G25-2)
or HR. Under "Mode SPL" it pays undecided days of accepted people, as HR's SPLs do (Pompa: no lembur hours).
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

RECENT_DAYS = 14                 # SPLs that ended up to two weeks ago stay on the phone
LOCKED = "Payroll periode itu sudah dikunci HR. Hubungi HR bila perlu diubah."
NOT_ATASAN = "Anda bukan atasan siapa pun. Atasan diatur HR di menu Karyawan."
PHONE = OvertimeOrder.Source.PHONE
ACTIVE = OvertimeOrder.Status.ACTIVE
PLAN = OvertimeOrder.Kind.PLAN
ORDER = OvertimeOrder.Kind.ORDER
VIA_PHONE, VIA_ATASAN = "phone", "atasan"          # consent_via: the worker on his phone / the SPV's manual log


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
            "issued_by": x.issued_by_name or "HR", "from_phone": x.source == PHONE, "note": x.note,
            "kind": x.kind, "sent_at": x.plan_sent_at.isoformat() if x.plan_sent_at else None}       # G25-1b


def _plan_facts(x):
    return {"is_plan": x.kind == PLAN, "active": x.status == ACTIVE, "sent": x.plan_sent_at is not None,
            "atasan_id": x.issued_by_id, "end": x.end_date}


def _row_facts(p):
    return None if p is None else {"approval": p.approval, "consent": p.consent}


def _decided(x):
    """Any day of the order's accepted people inside its dates already decided (by HR, or in G25-2 the atasan)."""
    ids = [p.employee_id for p in x.people.all() if p.approval == S.APPROVED]
    return AttendanceDay.objects.filter(organization_id=x.organization_id, employee_id__in=ids,
                                        date__gte=x.start_date, date__lte=x.end_date).exclude(decision="").exists()


def change_problem(x, me, today):
    """Why `me` can't change, decide, send or cancel this SPL from the phone (None = he can)."""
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
        return ("Lembur di perintah ini sudah diverifikasi atau diputuskan HR, jadi perintahnya tidak bisa diubah "
                "lagi. Koreksi jam lewat Ubah di Verifikasi lembur (atau HR).")                         # G25-3
    return None


def _asked(me, start, end):
    """{(employee_id, date): rencana number} of people who asked on MY rencana and wait for my decision."""
    out = {}
    rows = (OvertimeOrderPerson.objects
            .filter(order__issued_by=me, order__kind=PLAN, order__status=ACTIVE, approval=S.AWAITING,
                    order__start_date__lte=end, order__end_date__gte=start)
            .values("employee_id", "order__number", "order__start_date", "order__end_date"))
    for v in rows:
        d = max(v["order__start_date"], start)
        while d <= min(v["order__end_date"], end):
            out.setdefault((v["employee_id"], d), v["order__number"])
            d += timedelta(days=1)
    return out


def _unmatched(org, crew, start, end, me=None):
    """The crew's days start..end with lembur in the taps, no accepted SPL covering them, not decided, not locked.
    G25-1b: "asked" = the number of my rencana where that person asked and I haven't decided yet."""
    ids = [e.pk for e in crew]
    if not ids:
        return []
    index = S.spl_index(org.id, ids, start, end)
    asked = _asked(me, start, end) if me is not None else {}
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
                    "out": r.last_out.isoformat() if r.last_out else None,
                    "asked": asked.get((day.employee_id, day.date))})
    out.sort(key=lambda u: (u["date"], u["employee"]["full_name"]), reverse=True)
    return out


def _can_answer(p, locked):
    """The worker answers Setuju / Tidak on an SPL from HR or an old phone order; on a rencana only when it changed
    after he said yes ("Masih ikut?"). A record from the SPV's log is not a question (it counts as consent)."""
    if locked or p.consent_via == VIA_ATASAN:
        return False
    if p.order.kind == PLAN:
        return p.consent == S.CONSENT_PENDING
    return True


def _mine(p, locked):
    return {"id": str(p.pk), "consent": p.consent, "consent_via": p.consent_via, "pay_as": p.pay_as,
            "approval": p.approval, "approval_note": p.approval_note,
            "order": _order_head(p.order), "can_answer": _can_answer(p, locked)}


def _open_plans(me, today):
    """My atasan's rencana that I can still see to join: active, not sent to HR, not over."""
    if not me.mandor_id:
        return []
    return list(OvertimeOrder.objects.filter(organization_id=me.organization_id, kind=PLAN, status=ACTIVE,
                                             issued_by_id=me.mandor_id, plan_sent_at__isnull=True,
                                             end_date__gte=today)
                .select_related("site").order_by("start_date", "number"))


def home(me, brief=False):
    """Everything the phone's Lembur screen shows (or, brief, the counts for the home badge)."""
    org = me.organization
    today = timezone.localdate()
    since = today - timedelta(days=RECENT_DAYS)
    earliest, latest = V.window(today)
    rows = list(OvertimeOrderPerson.objects
                .filter(employee=me, order__status=ACTIVE, order__end_date__gte=since)
                .select_related("order", "order__site").order_by("order__start_date", "order__number"))
    by_order = {p.order_id: p for p in rows}
    plans = _open_plans(me, today)
    me_facts = {"atasan_id": me.mandor_id, "eligible": me.overtime_eligible}
    crew = crew_of(me, today)
    if brief:
        to_decide = 0
        if crew:
            to_decide = (OvertimeOrderPerson.objects
                         .filter(order__issued_by=me, order__kind=PLAN, order__status=ACTIVE,
                                 order__start_date__gte=earliest, approval=S.AWAITING).count())
        verifying = dl_waiting = 0
        if crew:                                                       # G25-2: days waiting for his verify
            from .team_verify import to_verify, verify_rows
            from .team_dl import waiting_count                       # G25-3b: DL requests waiting for him
            verifying = to_verify(verify_rows(me, org, crew, today))
            dl_waiting = waiting_count(org, crew)
        return {"success": True, "is_atasan": bool(crew), "to_verify": verifying, "to_dl": dl_waiting,
                "to_answer": sum(1 for p in rows if p.consent == S.CONSENT_PENDING and p.consent_via != VIA_ATASAN),
                "to_join": sum(1 for x in plans if x.pk not in by_order and me.overtime_eligible),
                "to_decide": to_decide}
    locked = {}

    def is_locked(x):
        if x.pk not in locked:
            locked[x.pk] = bool(_locked(org, [(x.start_date, x.end_date)]))
        return locked[x.pk]

    open_ids = set()
    plan_cards = []
    for x in plans:
        open_ids.add(x.pk)
        p = by_order.get(x.pk)
        why = V.join_problem(_plan_facts(x), me_facts, _row_facts(p), today) or \
            (LOCKED if is_locked(x) else None)
        plan_cards.append({
            **_order_head(x),
            "my": None if p is None else _mine(p, is_locked(x)),
            "can_join": why is None and (p is None or p.consent == S.CONSENT_NO),
            "can_leave": p is not None and V.leave_problem(_plan_facts(x), _row_facts(p)) is None
                         and not is_locked(x),
            "join_note": why or "",
        })

    from .ask_deadline import open_periods                                              # G35-1
    from .team_dl import my_dl_rows                                                     # G25-3b
    body = {"success": True, "employee": {"id": str(me.pk), "full_name": me.full_name},
            "atasan": me.mandor.full_name if me.mandor_id else None, "is_atasan": bool(crew),
            "plans": plan_cards,
            "my_dl": my_dl_rows(me, today),                                                   # G25-3b
            "ask_open": open_periods(org, today),                                             # G35-1: for tugas luar
            "mine": [_mine(p, is_locked(p.order)) for p in rows if p.order_id not in open_ids]}
    if crew:
        crew_ids = [e.pk for e in crew]
        orders = (OvertimeOrder.objects.filter(organization=org, status=ACTIVE, end_date__gte=since)
                  .filter(Q(issued_by=me) | Q(people__employee_id__in=crew_ids)).distinct()
                  .select_related("site", "organization").prefetch_related("people__employee")
                  .order_by("-start_date", "-number"))[:60]
        team_orders = []
        for x in orders:
            why = change_problem(x, me, today)
            people = sorted(x.people.all(), key=lambda p: p.employee.full_name)
            send_why = (V.send_problem(x.plan_sent_at is not None, [p.approval for p in people])
                        if x.kind == PLAN else "")
            team_orders.append({
                **_order_head(x), "is_mine": x.issued_by_id == me.pk, "can_change": why is None,
                "can_edit": why is None and (x.kind == ORDER or x.start_date >= today),
                "can_send": x.kind == PLAN and why is None and send_why is None,
                "send_note": send_why or "",
                "waiting": sum(1 for p in people if p.approval == S.AWAITING),
                "change_note": "" if why is None or x.issued_by_id != me.pk else why,
                "people": [{"id": str(p.employee_id), "full_name": p.employee.full_name,
                            "employee_no": p.employee.employee_no, "consent": p.consent,
                            "consent_via": p.consent_via, "pay_as": p.pay_as, "approval": p.approval,
                            "approval_note": p.approval_note,
                            "dual": p.employee.overtime_or_incentive, "eligible": p.employee.overtime_eligible}
                           for p in people]})
        from .team_verify import verify_rows                                # G25-2
        from .team_dl import team_dl                                        # G25-3b
        body["team"] = {
            "crew": [{"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no,
                      "overtime_eligible": e.overtime_eligible, "overtime_or_incentive": e.overtime_or_incentive}
                     for e in crew],
            "today": today.isoformat(), "earliest": earliest.isoformat(), "latest": latest.isoformat(),
            "max_days": V.MAX_DAYS, "susulan_days": V.SUSULAN_DAYS,
            "orders": team_orders,
            "unmatched": _unmatched(org, crew, earliest, today, me),
            "verify": verify_rows(me, org, crew, today), "verify_days": V.VERIFY_DAYS,          # G25-2
            "dl": team_dl(me, org, crew, today),                                              # G25-3b
            "sites": [{"id": str(s.pk), "name": s.name} for s in Site.objects.filter(organization=org, is_active=True)
                      .order_by("name")],
            "rules": _rules(org),
        }
    return body


# ── reading what the SPV typed ──────────────────────────────────────────────────────────────────────────────────
class TermsInput(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    work = serializers.CharField(max_length=200, allow_blank=True)
    site = serializers.UUIDField(required=False, allow_null=True)
    planned_start = serializers.TimeField(required=False, allow_null=True)
    planned_end = serializers.TimeField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class OrderInput(TermsInput):
    people = serializers.ListField(child=serializers.DictField(), allow_empty=True, max_length=V.MAX_PEOPLE)


def _read_terms(me, data, today, dates_rule, serializer=TermsInput):
    """-> (fields, validated data) or a message. dates_rule: V.record_dates_problem or V.plan_dates_problem."""
    ser = serializer(data=data)
    if not ser.is_valid():
        return "Periksa isian: tanggal, pekerjaan dan nama."
    d = ser.validated_data
    start = d["start_date"]
    end = d.get("end_date") or start
    problem = dates_rule(start, end, today) or V.text_problem(d["work"], d.get("planned_start"), d.get("planned_end"))
    if problem:
        return problem
    site = None
    if d.get("site"):
        site = Site.objects.filter(organization_id=me.organization_id, pk=d["site"]).first()
        if site is None:
            return "Lokasi tidak ditemukan."
    return {"start_date": start, "end_date": end, "work": d["work"].strip(), "site": site,
            "planned_start": d.get("planned_start"), "planned_end": d.get("planned_end"),
            "note": (d.get("note") or "").strip()}, d


def _read(me, data, today):
    """"Catat dari log": -> (fields, [(employee, pay_as)]) or a message."""
    got = _read_terms(me, data, today, V.record_dates_problem, OrderInput)
    if isinstance(got, str):
        return got
    fields, d = got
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
    by_id = {str(e.pk): e for e in crew}
    return fields, [(by_id[e], pay_as) for e, pay_as in wanted]


def _terms(x_or_fields):
    g = (lambda k: x_or_fields[k]) if isinstance(x_or_fields, dict) else (lambda k: getattr(x_or_fields, k))
    site = g("site")
    return {"start": g("start_date"), "end": g("end_date"), "work": g("work"), "planned_start": g("planned_start"),
            "planned_end": g("planned_end"), "site": site.pk if site is not None else None}


def _dates(x):
    return _d(x.start_date) + (f" s/d {_d(x.end_date)}" if x.end_date != x.start_date else "")


def _recorded(org, x, e, pay_as, now):
    """A person on the SPV's "Catat dari log": accepted, and the record counts as his consent (D17)."""
    return OvertimeOrderPerson.objects.create(organization=org, order=x, employee=e, pay_as=pay_as,
                                              consent=S.CONSENT_YES, consent_via=VIA_ATASAN, consent_at=now,
                                              approval=S.APPROVED, approval_at=now)


def _me_or_403(request):
    me = _my_employee(request.user)
    return me, (None if me is not None else _forbidden())


def _plan_for_update(me, pk):
    return get_object_or_404(OvertimeOrder.objects.select_for_update(), pk=pk, organization_id=me.organization_id)


# ── views ───────────────────────────────────────────────────────────────────────────────────────────────────────
class OvertimeHomeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        return Response(home(me, brief=request.query_params.get("brief") == "1"))


class AnswerView(APIView):
    """The worker says yes or no on an SPL he is on (UU 27/2026 Pasal 116 ayat 1 huruf a)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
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
            if p.consent_via == VIA_ATASAN:
                return _bad("Lembur ini dicatat atasan Anda dari log lembur. Kalau tidak benar, hubungi atasan "
                            "Anda atau HR.")
            if x.kind == PLAN and p.consent != S.CONSENT_PENDING:
                return _bad("Untuk rencana lembur pakai tombol \"Ikut lembur\" / \"Batal ikut\". Kalau sudah "
                            "disetujui atasan dan ingin batal, beri tahu atasan Anda.")
            if p.consent != answer or p.consent_via != VIA_PHONE:
                before = p.consent
                p.consent, p.consent_via, p.consent_at = answer, VIA_PHONE, timezone.now()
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
    """"Catat dari log": lembur already worked that nobody asked for (D17)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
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
        now = timezone.now()
        with transaction.atomic():
            x = _create_numbered(org, request.user, {**fields, "issued_by": me, "issued_by_name": me.full_name,
                                                     "kind": ORDER}, source=PHONE)
            for e, pay_as in pairs:
                _recorded(org, x, e, pay_as, now)
            record_audit(organization=org, actor=request.user, action="attendance.spl_create", target=x,
                         summary=f"SPL {x.number} dicatat dari log {me.full_name}: {x.work}, {_dates(x)}, "
                                 f"{len(pairs)} orang", after=_snapshot(x))
        body = home(me)
        body["message"] = f"Lembur dicatat (SPL {x.number}, {len(pairs)} orang)."
        return Response(body, status=status.HTTP_201_CREATED)


class OrderDetailView(APIView):
    """Change his own "Catat dari log" (people, Lab / Pompa, dates up to today). Nobody is asked again: it is a
    record of work already done."""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        org = me.organization
        x = get_object_or_404(OvertimeOrder.objects.select_related("organization").prefetch_related("people__employee"),
                              pk=pk, organization=org)
        why = change_problem(x, me, today)
        if why:
            return _bad(why)
        if x.kind == PLAN:
            return _bad("Ini rencana lembur: ubah lewat tombol Ubah di rencananya.")
        got = _read(me, request.data, today)
        if isinstance(got, str):
            return _bad(got)
        fields, pairs = got
        if _locked(org, [(fields["start_date"], fields["end_date"])]):
            return _bad(LOCKED)
        now = timezone.now()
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
                    _recorded(org, x, e, pay_as, now)
                elif p.pay_as != pay_as:
                    p.pay_as = pay_as
                    p.save(update_fields=["pay_as"])
            x = OvertimeOrder.objects.prefetch_related("people__employee").get(pk=x.pk)
            record_audit(organization=org, actor=request.user, action="attendance.spl_update", target=x,
                         summary=f"SPL {x.number} diubah dari HP {me.full_name}", before=before, after=_snapshot(x))
        body = home(me)
        body["message"] = f"Catatan lembur SPL {x.number} disimpan."
        return Response(body)


class OrderCancelView(APIView):
    """Cancel his own "Catat dari log" or rencana (nothing is deleted; the audit log keeps it)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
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
        body["message"] = (f"Rencana lembur {x.number} dibatalkan." if x.kind == PLAN
                           else f"Catatan lembur SPL {x.number} dibatalkan.")
        return Response(body)


# ── G25-1b: the rencana lembur ──────────────────────────────────────────────────────────────────────────────────
class PlanCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        crew = crew_of(me, today)
        if not crew:
            return _forbidden(NOT_ATASAN)
        got = _read_terms(me, request.data, today, V.plan_dates_problem)
        if isinstance(got, str):
            return _bad(got)
        fields, _ = got
        org = me.organization
        if _locked(org, [(fields["start_date"], fields["end_date"])]):
            return _bad(LOCKED)
        with transaction.atomic():
            x = _create_numbered(org, request.user, {**fields, "issued_by": me, "issued_by_name": me.full_name,
                                                     "kind": PLAN}, source=PHONE)
            record_audit(organization=org, actor=request.user, action="attendance.spl_plan", target=x,
                         summary=f"Rencana lembur {x.number} dari HP {me.full_name}: {x.work}, {_dates(x)}",
                         after=_snapshot(x))
        eligible = sum(1 for e in crew if e.overtime_eligible)
        who = (f"{eligible} orang" if eligible == len(crew)
               else f"{eligible} dari {len(crew)} orang berhak lembur")                        # G25-2
        body = home(me)
        body["message"] = (f"Rencana lembur {x.number} terkirim ke tim Anda ({who}). Yang mau lembur "
                           f"klik \"Ikut lembur\" di HP-nya; Anda lalu memilih siapa yang disetujui.")
        return Response(body, status=status.HTTP_201_CREATED)


class PlanDetailView(APIView):
    """Change his own rencana before it starts. New dates, work, times or location ask the people who said yes
    again ("Masih ikut?"); a "Tidak" stays theirs."""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        org = me.organization
        x = get_object_or_404(OvertimeOrder.objects.select_related("organization").prefetch_related("people__employee"),
                              pk=pk, organization=org)
        why = change_problem(x, me, today)
        if why:
            return _bad(why)
        if x.kind != PLAN:
            return _bad("Ini catatan lembur, bukan rencana.")
        if x.start_date < today:
            return _bad("Rencana ini sudah berjalan. Hubungi HR untuk mengubahnya.")
        got = _read_terms(me, request.data, today, V.plan_dates_problem)
        if isinstance(got, str):
            return _bad(got)
        fields, _ = got
        if _locked(org, [(fields["start_date"], fields["end_date"])]):
            return _bad(LOCKED)
        ask_again = V.changes_need_new_consent(_terms(x), _terms(fields))
        with transaction.atomic():
            before = _snapshot(x)
            for k, v in fields.items():
                setattr(x, k, v)
            x.save()
            asked = 0
            if ask_again:
                asked = (OvertimeOrderPerson.objects.filter(order=x, consent=S.CONSENT_YES)
                         .update(consent=S.CONSENT_PENDING, consent_via="", consent_at=None))
            x = OvertimeOrder.objects.prefetch_related("people__employee").get(pk=x.pk)
            record_audit(organization=org, actor=request.user, action="attendance.spl_update", target=x,
                         summary=f"Rencana lembur {x.number} diubah dari HP {me.full_name}" +
                                 (f" ({asked} orang diminta menjawab lagi)" if asked else ""),
                         before=before, after=_snapshot(x))
        body = home(me)
        body["message"] = f"Rencana lembur {x.number} disimpan." + \
                          (f" {asked} orang diminta menjawab lagi (masih ikut?)." if asked else "")
        return Response(body)


class PlanJoinView(APIView):
    """The worker taps "Ikut lembur": his request and his consent (Pasal 116 ayat 1a), waiting for the SPV."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        with transaction.atomic():
            x = _plan_for_update(me, pk)
            p = OvertimeOrderPerson.objects.select_for_update().filter(order=x, employee=me).first()
            problem = V.join_problem(_plan_facts(x), {"atasan_id": me.mandor_id, "eligible": me.overtime_eligible},
                                     _row_facts(p), today)
            if problem:
                return _bad(problem)
            if _locked(x.organization, [(x.start_date, x.end_date)]):
                return _bad(LOCKED)
            now = timezone.now()
            if p is None:
                OvertimeOrderPerson.objects.create(organization=x.organization, order=x, employee=me,
                                                   consent=S.CONSENT_YES, consent_via=VIA_PHONE, consent_at=now,
                                                   approval=S.AWAITING)
            elif p.consent != S.CONSENT_YES:
                p.consent, p.consent_via, p.consent_at = S.CONSENT_YES, VIA_PHONE, now
                p.save(update_fields=["consent", "consent_via", "consent_at"])
            else:
                body = home(me)
                body["message"] = "Anda sudah ikut rencana ini."
                return Response(body)
            record_audit(organization=x.organization, actor=request.user, action="attendance.spl_join", target=x,
                         summary=f"Rencana lembur {x.number}: {me.full_name} ikut lembur (HP)",
                         after={"employee": me.full_name})
        body = home(me)
        body["message"] = "Tercatat: Anda ikut lembur. Tunggu keputusan atasan Anda."
        return Response(body)


class PlanLeaveView(APIView):
    """The worker takes back his "Ikut lembur" while the SPV hasn't decided."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        with transaction.atomic():
            x = _plan_for_update(me, pk)
            p = OvertimeOrderPerson.objects.select_for_update().filter(order=x, employee=me).first()
            if x.kind != PLAN:
                return _bad("Ini bukan rencana lembur.")
            problem = V.leave_problem(_plan_facts(x), _row_facts(p))
            if problem:
                return _bad(problem)
            if _locked(x.organization, [(x.start_date, x.end_date)]):
                return _bad(LOCKED)
            p.delete()
            record_audit(organization=x.organization, actor=request.user, action="attendance.spl_leave", target=x,
                         summary=f"Rencana lembur {x.number}: {me.full_name} batal ikut (HP)",
                         before={"employee": me.full_name})
        body = home(me)
        body["message"] = "Tercatat: Anda batal ikut lembur ini."
        return Response(body)


class PlanDecideView(APIView):
    """The SPV accepts (Lab / Pompa) or refuses the people who asked:
    {decisions: [{employee, decision: "approved" | "rejected", pay_as, note}]}."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        raw = request.data.get("decisions")
        if not isinstance(raw, list):
            return _bad("Pilih Setujui atau Tolak.")
        wanted, notes = [], {}
        for item in raw[:V.MAX_PEOPLE + 1]:
            if not isinstance(item, dict):
                return _bad("Pilih Setujui atau Tolak.")
            try:
                employee_id = str(uuid.UUID(str(item.get("employee"))))
            except (ValueError, TypeError, AttributeError):
                return _bad("Ada nama yang tidak dikenal. Muat ulang halaman.")
            wanted.append((employee_id, str(item.get("decision") or ""), str(item.get("pay_as") or S.OVERTIME)))
            notes[employee_id] = str(item.get("note") or "").strip()[:200]
        with transaction.atomic():
            x = _plan_for_update(me, pk)
            if x.kind != PLAN:
                return _bad("Ini bukan rencana lembur.")
            why = change_problem(x, me, today)
            if why:
                return _bad(why)
            rows = {str(p.employee_id): p for p in OvertimeOrderPerson.objects.select_for_update()
                    .filter(order=x).select_related("employee")}
            facts = {k: {"name": p.employee.full_name, "eligible": p.employee.overtime_eligible,
                         "dual": p.employee.overtime_or_incentive} for k, p in rows.items()}
            problem = V.decide_problem(wanted, facts)
            if problem:
                return _bad(problem)
            now = timezone.now()
            yes, no = [], []
            for employee_id, decision, pay_as in wanted:
                p = rows[employee_id]
                note = "" if decision == S.APPROVED else notes[employee_id]
                new_pay_as = pay_as if decision == S.APPROVED else p.pay_as
                if (p.approval, p.approval_note, p.pay_as) == (decision, note, new_pay_as):
                    continue
                p.approval, p.approval_note, p.approval_at, p.pay_as = decision, note, now, new_pay_as
                p.save(update_fields=["approval", "approval_note", "approval_at", "pay_as"])
                name = p.employee.full_name + (" (Pompa)" if new_pay_as == S.INCENTIVE and decision == S.APPROVED
                                               else "")
                (yes if decision == S.APPROVED else no).append(name + (f": {note}" if note else ""))
            if yes or no:
                parts = ([f"disetujui {', '.join(yes)}"] if yes else []) + ([f"ditolak {', '.join(no)}"] if no else [])
                record_audit(organization=x.organization, actor=request.user, action="attendance.spl_decide",
                             target=x, summary=f"Rencana lembur {x.number}: " + "; ".join(parts),
                             after={"approved": yes, "rejected": no})
        body = home(me)
        body["message"] = "Keputusan disimpan." if (yes or no) else "Tidak ada yang berubah."
        return Response(body)


class PlanSendView(APIView):
    """"Kirim ke HR": nobody waits for a decision, at least one accepted; joining closes. HR just receives (D19)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        with transaction.atomic():
            x = _plan_for_update(me, pk)
            if x.kind != PLAN:
                return _bad("Ini bukan rencana lembur.")
            why = change_problem(x, me, today)
            if why:
                return _bad(why)
            people = list(OvertimeOrderPerson.objects.filter(order=x).select_related("employee"))
            problem = V.send_problem(x.plan_sent_at is not None, [p.approval for p in people])
            if problem:
                return _bad(problem)
            x.plan_sent_at = timezone.now()
            x.save(update_fields=["plan_sent_at", "updated_at"])
            accepted = sorted(p.employee.full_name for p in people if p.approval == S.APPROVED)
            record_audit(organization=x.organization, actor=request.user, action="attendance.spl_send", target=x,
                         summary=f"Rencana lembur {x.number} dikirim ke HR oleh {me.full_name}: "
                                 f"{len(accepted)} orang", after={"approved": accepted})
        body = home(me)
        body["message"] = f"Rencana lembur {x.number} dikirim ke HR ({len(accepted)} orang). Pendaftaran ditutup."
        return Response(body)
