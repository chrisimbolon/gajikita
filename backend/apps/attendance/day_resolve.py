# =============================================================================
# === backend/apps/attendance/day_resolve.py ===
# =============================================================================
"""
G28-1 (8 Des 2026) — "Apa yang terjadi hari ini?": one question per day, in HR's words, with the rupiah shown
before saving.

Why: on 7 Des reconciling DKCB's November took Setujui, Tolak, Ubah jam, Batalkan keputusan, Maafkan, Tugas luar,
Tidak wajib absen and Catat formulir + Tolak (Mentari's sick day: four clicks on three pages), and the side effects
showed only on the slip. HR thinks "he was out buying parts", not "which tool". So HR picks what happened:

  rule       Biarkan sesuai aturan            taps decide; the day is settled (no taps: tidak hadir, as the rule says)
  times      Kerja biasa, jam salah / tidak   HR's clock-in / clock-out (a pulang before the masuk = the next
             tercatat                         morning), the lembur from the new times
  forgive    Ada alasan, jangan dipotong      late / early leave / one-tap ½ day not fined; lembur and meals kept
  away       Tugas luar                       a one-day "tidak wajib absen" ("Tugas luar: …"): counted as worked,
                                              no late, no automatic lembur or meals
  leave      Tidak masuk / pulang             cuti tahunan / izin tanpa upah (1 hari or ½ hari) or sakit (1 hari;
                                              surat dokter: ada = dibayar, tidak ada = tidak dibayar). A full day
                                              with taps sets the taps aside (the day counts as the leave)
  wrong_tap  Salah tap / bukan dia            the taps are set aside: tidak hadir (Tolak)

Nothing new is stored: every choice writes what the old buttons write (AttendanceDay decision / waive_late /
overtime_approved_minutes / half_day_leave / hr_in / hr_out, AttendanceExemption, LeaveRequest via
leave.services), so payroll, Rekap, Cuti & Izin and Karyawan show it where they always did.

A choice REPLACES the day's previous choice: a one-day tugas luar, a one-day cuti / izin / sakit and a ½ day on
that date are removed first (all audited), HR's clock times stay (they are facts). A day inside a longer period
(tidak wajib absen for weeks, a cuti of several days) or with a leave request still waiting is refused, with where
to change it. A locked payroll is refused.

Lembur on rule / times / forgive: "overtime" null = what the taps propose (the company limit per working day from
Pengaturan payroll applies, as in Siap gajian?), 0 = none, a number = those minutes. Someone without "Berhak Upah
Lembur" never gets lembur here (decided 8 Des: no per-day override; change it on the person) and the answer says so.

  GET  /api/hr/attendance/day-resolve/?employee=&date=     the day: facts, the current choice, which choices are
                                                           possible (and why not), the day's rupiah now
  POST /api/hr/attendance/day-resolve/                     {employee, date, choice, reason, clock_in, clock_out,
                                                            overtime, leave_kind, leave_length, mc, dry_run}
       dry_run true: nothing is saved; the answer is the day before / after ("Akibatnya")
       dry_run false: saved, audited ("attendance.resolve"), same answer
The before / after come from payrun.collect_numbers (the payroll's own count, via Ringkasan's day rows), and the
dry run applies the change inside a transaction that is rolled back, so the preview is what saving does.
"""
from datetime import datetime, timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyStaff, own_problem
from apps.organizations.money import NoMoneyForStaff                                   # G38-2

RULE, TIMES, FORGIVE, AWAY, LEAVE, WRONG = "rule", "times", "forgive", "away", "leave", "wrong_tap"
CHOICES = {
    RULE: "Biarkan sesuai aturan",
    TIMES: "Kerja biasa, tapi jam di mesin salah / tidak tercatat",
    FORGIVE: "Terlambat / pulang cepat ada alasan — jangan dipotong",
    AWAY: "Tugas luar (belanja, antar dokumen…)",
    LEAVE: "Tidak masuk / pulang: sakit, izin, cuti",
    WRONG: "Salah tap / bukan dia",
}
ANNUAL, UNPAID, SICK = "annual", "unpaid", "sick"            # = leave.rules.ANNUAL / UNPAID / SICK
LEAVE_KINDS = {ANNUAL: "Cuti tahunan", UNPAID: "Izin tanpa upah (UL)", SICK: "Sakit"}      # G33-2: UL
FULL, HALF = "full", "half"
MC_OK, MC_NONE = "ok", "none"                                 # = leave.rules.MC_OK / MC_NONE
HALF_OF = {ANNUAL: "paid", UNPAID: "unpaid"}                  # leave kind -> AttendanceDay.half_day_leave
KIND_OF_HALF = {v: k for k, v in HALF_OF.items()}
DL_PREFIX = "Tugas luar: "                                    # = day_status.DL_PREFIX
NOTE_FROM_PANEL = "Dari panel hari"


class Refused(Exception):
    """The choice can't be saved; .message says why in HR's words."""
    def __init__(self, message):
        super().__init__(message)
        self.message = message


# ── pure: no database, tested without one ───────────────────────────────────────────────────────────────────────

def hm(minutes):
    """150 -> '2 j 30 mnt', 120 -> '2 j', 0 -> '0 j'."""
    minutes = int(minutes or 0)
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} j {m} mnt"
    if m:
        return f"{m} mnt"
    return f"{h} j"


def days_text(value):
    """9.5 -> '9,5', 12.0 -> '12'."""
    v = float(value or 0)
    return (str(int(v)) if v == int(v) else f"{v:g}").replace(".", ",")


def current(state):
    """The choice the day stands on now: {"choice", "leave_kind", "leave_length", "mc"}. choice "" = not decided;
    "period" / "pending" = it belongs to something the box doesn't change (see blocker())."""
    out = {"choice": "", "leave_kind": "", "leave_length": "", "mc": ""}
    ex, lv = state.get("exemption"), state.get("leave")
    if ex:
        out["choice"] = AWAY if ex["one_day"] else "period"
    elif lv:
        if lv["status"] != "approved":
            out["choice"] = "pending"
        elif not lv["single"] or lv["kind"] not in LEAVE_KINDS:
            out["choice"] = "period"
        else:
            out.update(choice=LEAVE, leave_kind=lv["kind"], leave_length=FULL, mc=lv.get("mc") or "")
    elif state.get("half") in KIND_OF_HALF:
        out.update(choice=LEAVE, leave_kind=KIND_OF_HALF[state["half"]], leave_length=HALF)
    elif state.get("decision") == "rejected":
        out["choice"] = WRONG
    elif state.get("decision") == "approved":
        out["choice"] = TIMES if state.get("hr_fixed") else FORGIVE if state.get("waive_late") else RULE
    return out


def blocker(state):
    """Why the box can't change this day at all, or None."""
    if state.get("locked"):
        return "Hari ini sudah masuk payroll yang dikunci."
    if state.get("outside"):
        return "Tanggal itu di luar masa kerja karyawan ini."
    ex = state.get("exemption")
    if ex and not ex["one_day"]:
        return (f"Hari ini masuk periode tidak wajib absen «{ex['reason']}» ({ex['range']}). "
                f"Ubah di Karyawan → Tidak wajib absen.")
    lv = state.get("leave")
    if lv and lv["status"] != "approved":
        return f"Ada pengajuan {lv['label'].lower()} ({lv['range']}) yang menunggu persetujuan. Putuskan dulu di Cuti & Izin."
    if state.get("half_waiting"):                                                     # G33-3
        return "Ada pengajuan ½ hari dari HP yang menunggu persetujuan. Putuskan dulu di Cuti & Izin."
    if lv and (not lv["single"] or lv["kind"] not in LEAVE_KINDS):
        return f"Hari ini bagian dari {lv['label'].lower()} {lv['range']}. Ubah di Cuti & Izin."
    return None


def available(state):
    """{choice: None (possible) or why not}."""
    taps = state.get("has_taps")
    working = state.get("working")
    no_taps = "Tidak ada tap hari ini."
    return {
        RULE: None,
        TIMES: None,
        FORGIVE: None if taps else no_taps + " Pilih «Kerja biasa» dan isi jamnya, atau «Tugas luar».",
        AWAY: None if working else "Bukan hari kerja karyawan ini (libur / hari off).",
        LEAVE: None if working else "Bukan hari kerja karyawan ini (libur / hari off).",
        WRONG: None if taps else no_taps,
    }


def problem(state, v):
    """Why this choice (v: the validated input) can't be saved, or None. Pure."""
    why = blocker(state)
    if why:
        return why
    choice = v.get("choice")
    if choice not in CHOICES:
        return "Pilih apa yang terjadi hari ini."
    why = available(state)[choice]
    if why:
        return why
    if choice != RULE and len((v.get("reason") or "").strip()) < 2:       # G28-4b: "UL" is a reason
        return "Tulis alasannya (minimal 2 huruf, mis. UL)."
    if choice == TIMES and not v.get("clock_in") and not v.get("clock_out"):
        return "Isi jam masuk, jam pulang, atau keduanya."
    if choice == LEAVE:
        kind, length = v.get("leave_kind"), v.get("leave_length") or FULL
        if kind not in LEAVE_KINDS:
            return "Pilih jenisnya: cuti tahunan, izin tanpa upah, atau sakit."
        if length not in (FULL, HALF):
            return "Pilih lamanya: 1 hari atau ½ hari."
        if length == HALF and kind == SICK:
            return "Sakit dicatat 1 hari. Untuk ½ hari pilih cuti tahunan atau izin tanpa upah (UL)."
        if kind == SICK and v.get("mc") not in (MC_OK, MC_NONE):
            return "Ada surat dokter? Pilih ada (dibayar) atau tidak ada (tidak dibayar)."
    pays_lembur = choice in (RULE, TIMES, FORGIVE) or (choice == LEAVE and v.get("leave_length") == HALF)   # G28-4c
    if pays_lembur and (v.get("overtime") or 0) > 0 and not state.get("eligible"):
        return (f"{state.get('name', 'Karyawan ini')} tidak berhak upah lembur. "
                f"Ubah di Karyawan → Berhak Upah Lembur kalau memang berhak.")
    return None


def consequences(before, after):
    """Plain lines of what changes for the day, from the day before / after (effect() dicts). Pure."""
    lines = []
    same_away = before["status_label"].startswith("Tugas luar") and after["status_label"].startswith("Tugas luar")
    if before["status_label"] != after["status_label"] and not same_away:   # G28-4c: a new tugas luar text is no news
        lines.append(f"{before['status_label']} → {after['status_label']}.")
    b, a = before["overtime_paid"], after["overtime_paid"]
    if b != a:
        lines.append(f"Lembur dibayar {hm(b)} → {hm(a)}." if b and a else
                     f"Lembur {hm(a)} dibayar." if a else f"Lembur {hm(b)} tidak dibayar lagi.")
    if after["overtime_open"]:
        lines.append(f"Lembur {hm(after['overtime_open'])} belum diputuskan: belum dibayar.")
    if before["meals"] != after["meals"]:
        lines.append(f"Uang makan {before['meals']}x → {after['meals']}x.")
    if before.get("annual_left") != after.get("annual_left"):
        lines.append(f"Sisa cuti tahunan {days_text(before['annual_left'])} → {days_text(after['annual_left'])} hari.")
    return lines


def suggested_overtime(proposed, rest_day, cap, eligible):
    """Minutes the box pays when HR leaves "overtime" empty: the taps' proposal, the company limit on a working
    day (on a rest day every hour counts), none for someone without Berhak Upah Lembur."""
    if not eligible or not proposed:
        return 0
    return min(proposed, cap) if (cap is not None and not rest_day) else proposed


# ── the database part ───────────────────────────────────────────────────────────────────────────────────────────

def taps_overtime(day):
    """G28-1b: the day's DayResult as HR has not decided it, with the lembur the taps show even for someone without
    Berhak Upah Lembur (day_status proposes none for them), so the box can say what is NOT paid. The copy is never
    saved (Django copies the instance state, the day itself is untouched)."""
    import copy
    from .review import evaluate
    from .review_overtime import as_pending
    p = as_pending(day)
    if not p.employee.overtime_eligible:
        emp = copy.copy(p.employee)
        emp.overtime_eligible = True
        p.employee = emp
    return evaluate(p)


def _range(start, end):
    if end is None:
        return f"{start:%d-%m-%Y} – seterusnya"
    return f"{start:%d-%m-%Y}" if start == end else f"{start:%d-%m-%Y} – {end:%d-%m-%Y}"


def _period(org, d):
    from apps.payroll.models import PayrollSettings
    from apps.payroll.production import period_containing
    cfg = PayrollSettings.for_org(org)
    start, end = period_containing(d, cfg.period_start_day)
    return cfg, start, end


def load_state(org, emp, d, day):
    """Everything problem() and current() need, from the database."""
    from apps.leave.models import LeaveRequest
    from apps.leave.half_request import waiting
    from apps.leave.services import ACTIVE, count_days
    from apps.payroll.models import PayRun
    from .models import AttendanceExemption

    _, start, _ = _period(org, d)
    run = PayRun.objects.filter(organization=org, period_start=start).first()
    covering = list(AttendanceExemption.objects.filter(organization=org, employee=emp, start__lte=d)
                    .exclude(end__lt=d).order_by("-start"))
    # a longer period wins (the box refuses it); otherwise the day's own one-day tugas luar
    ex = next((x for x in covering if x.end != x.start), None) or (covering[0] if covering else None)
    lv = (LeaveRequest.objects.filter(organization=org, employee=emp, status__in=ACTIVE, start_date__lte=d,
                                      end_date__gte=d).order_by("start_date").first())
    end_date = getattr(emp, "end_date", None)
    return {
        "name": emp.full_name, "eligible": emp.overtime_eligible,
        "locked": bool((day is not None and day.is_locked) or (run is not None and run.is_locked)),
        "outside": d < emp.join_date or (end_date is not None and d > end_date),
        "working": count_days(emp, d, d) == 1,
        "has_taps": bool(day is not None and (day.hr_in or day.hr_out or day.events.exists())),
        "exemption": ({"id": str(ex.pk), "reason": ex.reason, "one_day": ex.end == ex.start,
                       "range": _range(ex.start, ex.end)} if ex else None),
        "leave": ({"id": str(lv.pk), "kind": lv.kind, "mc": lv.mc, "label": lv.label, "status": lv.status,
                   "single": lv.start_date == lv.end_date, "range": _range(lv.start_date, lv.end_date)}
                  if lv else None),
        "half": day.half_day_leave if day is not None else "",
        "half_waiting": waiting(emp, d, d) is not None,                                       # G33-3
        "decision": day.decision if day is not None else "",
        "waive_late": bool(day is not None and day.waive_late),
        "hr_fixed": bool(day is not None and (day.hr_in or day.hr_out)),
    }


EMPTY_EFFECT = {"status_label": "", "chips": [], "money": [], "rupiah": "0", "overtime_paid": 0, "overtime_open": 0,
                "meals": 0}


def period_effects(org, emp, start, end, now=None):
    """G28-4: {iso date: the day as payroll counts it} for one person's whole period, from ONE payrun.collect_numbers
    (Ringkasan's day rows). effect() reads one day from it; the Catatan HR import reads many."""
    from apps.payroll.engine import round_overtime
    from apps.payroll.models import PayrollSettings
    from apps.payroll.payrun import _days_by_employee, _leaves_by_employee, collect_numbers
    from apps.payroll.services import price_overtime
    from . import attendance_log as log
    from .day_notes_import import notes_for
    from .review import night_context
    from .ringkasan import build_days

    cfg = PayrollSettings.for_org(org)
    now = now or timezone.now()
    days = _days_by_employee(org, start, end, [emp.id]).get(emp.id, {})
    leaves = _leaves_by_employee(org, start, end, [emp.id]).get(emp.id, {})
    ctx = night_context(org.id, [emp.id], start, end)
    trace, cells = [], []
    collect_numbers(emp, start, end, cfg, days, leaves, now, cells=cells, ctx=ctx, trace=trace)
    rates = log.rates_for(emp, cfg)
    shift = emp.default_shift

    def price_for(t):                                                   # as ringkasan.load prices it
        minutes = round_overtime(t["overtime"], cfg.overtime_rounding)
        day = days.get(t["date"])
        day_shift = (day.shift if day is not None and day.shift_id else None) or shift
        return price_overtime(emp, day_shift, minutes, not t["working"], cfg)

    rows = build_days(emp, trace, cells, rates, cfg, notes_for(org, [emp.id], start, end), price_for)
    return {row["date"]: {"status_label": row["status_label"], "chips": [c["label"] for c in row["chips"]],
                          "money": row["money"], "rupiah": row["rupiah"],
                          "overtime_paid": row["overtime_counted_minutes"],
                          "overtime_open": row["overtime_open_counted_minutes"], "meals": row["meals"]}
            for row in rows}


def effect(org, emp, d, now=None):
    """The day as payroll counts it now: Ringkasan's day row (payrun.collect_numbers) + the cuti balance."""
    from apps.leave.services import annual_balance

    _, start, end = _period(org, d)
    out = dict(period_effects(org, emp, start, end, now).get(d.isoformat()) or EMPTY_EFFECT)
    out["annual_left"] = float(annual_balance(emp, d)["left"])
    return out


def _facts(org, emp, d, day):
    from apps.payroll.models import PayrollSettings
    from .day_status import Status
    from .review import evaluate, evaluate_missing
    from .review_overtime import as_pending

    shift = (day.shift if day is not None and day.shift_id else None) or emp.default_shift
    r = evaluate(day) if day is not None else evaluate_missing(emp, d)
    p = taps_overtime(day) if day is not None else r                    # G28-1b: also when not eligible
    proposed = p.overtime_proposed_minutes or 0
    rest_day = Status.DAY_OFF_WORK in p.tags
    cap = PayrollSettings.for_org(org).overtime_daily_cap_minutes

    def t(dt):
        return timezone.localtime(dt).strftime("%H:%M") if dt else None

    taps = []
    if day is not None:
        taps = [{"kind": e.kind, "time": t(e.occurred_at), "source": e.get_source_display()}
                for e in day.events.order_by("occurred_at")]
    return {
        "shift": ({"name": shift.name, "start": shift.start_time.strftime("%H:%M"),
                   "end": shift.end_time.strftime("%H:%M")} if shift else None),
        "status_label": r.label, "in": t(r.first_in), "out": t(r.last_out),
        "hr_in": t(day.hr_in) if day is not None else None, "hr_out": t(day.hr_out) if day is not None else None,
        "taps": taps, "late_minutes": r.late_minutes, "early_minutes": r.early_minutes,
        "overtime_proposed": proposed, "rest_day": rest_day,
        "overtime_suggested": suggested_overtime(proposed, rest_day, cap, emp.overtime_eligible),
        "overtime_cap": cap,
        "reason": day.decision_note if day is not None else "",
    }


def _payload(org, emp, d, day, state):
    cur = current(state)
    why = blocker(state)
    can = available(state)
    return {
        "employee": {"id": str(emp.id), "full_name": emp.full_name, "employee_no": emp.employee_no,
                     "overtime_eligible": emp.overtime_eligible},
        "date": d.isoformat(), "working": state["working"], "locked": state["locked"], "has_taps": state["has_taps"],
        "day_id": str(day.pk) if day is not None else None,                                     # G28-2
        "facts": _facts(org, emp, d, day), "current": cur, "blocked": why,
        "choices": [{"key": k, "label": label, "ok": why is None and can[k] is None, "why": why or can[k]}
                    for k, label in CHOICES.items()],
        "leave_kinds": [{"key": k, "label": label} for k, label in LEAVE_KINDS.items()],
    }


def _clear(day):
    day.decision, day.decision_note, day.waive_late = "", "", False
    day.late_confirmed = False                                                           # G28-3
    day.overtime_approved_minutes, day.half_day_leave = None, ""
    day.decided_by = day.decided_at = None


def _set_times(day, v):
    tz = timezone.get_current_timezone()
    if v.get("clock_in"):
        day.hr_in = datetime.combine(day.date, v["clock_in"], tzinfo=tz)
    if v.get("clock_out"):
        out = datetime.combine(day.date, v["clock_out"], tzinfo=tz)
        start = day.hr_in or min((e.occurred_at for e in day.events.all()), default=None)
        if start is not None and out <= start:
            out += timedelta(days=1)                       # as Ubah jam: a pulang before the masuk = next morning
        day.hr_out = out


def apply(org, user, emp, d, v):
    """Save the choice (inside the caller's transaction). -> notes (lines the answer adds). Raises Refused."""
    from apps.leave import half_day as H, half_request
    from apps.leave.models import LeaveRequest
    from apps.leave.services import ACTIVE, LeaveError, annual_balance, create_leave, decide_leave
    from apps.payroll.models import PayrollSettings
    from .day_status import Status
    from .hr_views import _days_qs, _snapshot
    from .models import AttendanceDay, AttendanceExemption
    from .review import evaluate
    from .review_overtime import as_pending

    day = AttendanceDay.objects.select_for_update().filter(employee=emp, date=d).first()
    state = load_state(org, emp, d, day)
    why = problem(state, v)
    if why:
        raise Refused(why)
    if day is None:
        day = AttendanceDay.objects.create(organization=org, employee=emp, date=d, shift=emp.default_shift)
    before = _snapshot(day)
    choice, reason = v["choice"], (v.get("reason") or "").strip()
    kind, length, mc = v.get("leave_kind") or "", v.get("leave_length") or FULL, v.get("mc") or ""
    notes = []

    # 1. take back the day's previous choice (a one-day tugas luar / cuti / izin / sakit, a ½ day, the decision)
    ex = (AttendanceExemption.objects.filter(organization=org, employee=emp, start=d, end=d).first())
    if ex is not None and choice != AWAY:
        record_audit(organization=org, actor=user, action="attendance.exemption_delete", target=emp,
                     summary=f"{emp.full_name}: tugas luar {d:%d-%m-%Y} dihapus (panel hari)",
                     before={"start": d.isoformat(), "end": d.isoformat(), "reason": ex.reason})
        ex.delete()
    keep_leave = None
    old = (LeaveRequest.objects.filter(organization=org, employee=emp, status__in=ACTIVE, start_date=d, end_date=d)
           .first())
    if old is not None:
        if choice == LEAVE and length == FULL and old.kind == kind:
            keep_leave = old
        else:
            decide_leave(old, action="cancel", actor=user, note=f"Diganti dari panel hari: {CHOICES[choice]}")
    if not (choice == LEAVE and length == HALF and half_request.approved_kind(day) == HALF_OF.get(kind)):      # G33-3
        half_request.release(emp, d, user, f"Diganti dari panel hari: {CHOICES[choice]}")
    _clear(day)
    day.save()                                             # so the cuti balance below no longer counts the old ½ day

    # 2. the new choice
    now = timezone.now()
    if choice in (RULE, TIMES, FORGIVE, WRONG, LEAVE):
        day.decision_note = reason[:1000]
    if choice == TIMES:
        _set_times(day, v)
    if choice in (RULE, TIMES, FORGIVE):
        if choice == RULE and not state["has_taps"] and not (day.hr_in or day.hr_out):
            day.decision_note = ""                         # nothing to approve: the rule (tidak hadir) decides
        else:
            day.decision, day.decided_by, day.decided_at = "approved", user, now
            day.waive_late = choice == FORGIVE
            day.late_confirmed = choice != FORGIVE         # G28-3: "sesuai aturan" / jam diisi = checked, fined by the rule
    elif choice == WRONG:
        day.decision, day.decided_by, day.decided_at = "rejected", user, now
    elif choice == AWAY:
        text = (DL_PREFIX + reason)[:200]
        if ex is None:
            AttendanceExemption.objects.create(organization=org, employee=emp, start=d, end=d, reason=text,
                                               created_by=user)
        else:
            ex.reason = text
            ex.save(update_fields=["reason", "updated_at"])
        record_audit(organization=org, actor=user, action="attendance.exemption_create", target=emp,
                     summary=f"{emp.full_name}: tugas luar {d:%d-%m-%Y} ({reason})", after={"reason": text})
    elif choice == LEAVE and length == HALF:
        bal = annual_balance(emp, d)
        why = H.problem(kind=HALF_OF[kind], d=d, today=timezone.localdate(), joined=emp.join_date,
                        left_on=getattr(emp, "end_date", None), working=True, full_leave="", half_already=False,
                        locked=False, overtime_open=False, annual_left=bal["left"], entitled=bal["entitled"],
                        reason=reason, needs_opening=bal["needs_opening"])                             # G36-1
        if why:
            raise Refused(why)
        day.half_day_leave, day.waive_late = HALF_OF[kind], True
        day.decision, day.decided_by, day.decided_at = "approved", user, now
        day.decision_note = (H.PREFIX + reason)[:1000]
    elif choice == LEAVE:
        try:
            if keep_leave is None:
                keep_leave = create_leave(employee=emp, kind=kind, start=d, end=d, reason=reason, actor=user,
                                          by_worker=False, approve=True, note=NOTE_FROM_PANEL)
            if kind == SICK and keep_leave.mc != mc:
                decide_leave(keep_leave, action="mc", actor=user, mc=mc, note=reason)
        except LeaveError as err:
            raise Refused(str(err.message))
        if state["has_taps"] or day.hr_in or day.hr_out:  # the taps are set aside: the day counts as the leave
            day.decision, day.decided_by, day.decided_at = "rejected", user, now
            day.decision_note = f"{LEAVE_KINDS[kind]}: {reason}"[:1000]
        else:
            day.decision_note = ""
    day.save()

    # 3. lembur, from the day as it now stands (new clock times included)
    # G28-4c: a ½ day of cuti / izin keeps its lembur (DKCB: "jam OT tetap dihitung" when ½ hari is cut)
    if day.decision == "approved":
        fresh = _days_qs(org).get(pk=day.pk)
        p = taps_overtime(fresh)                                    # G28-1b: also when not eligible
        proposed = p.overtime_proposed_minutes or 0
        rest_day = Status.DAY_OFF_WORK in p.tags
        cap = PayrollSettings.for_org(org).overtime_daily_cap_minutes
        wanted = v.get("overtime")
        minutes = suggested_overtime(proposed, rest_day, cap, emp.overtime_eligible) if wanted is None else wanted
        day.overtime_approved_minutes = minutes or None
        day.save(update_fields=["overtime_approved_minutes", "updated_at"])
        if proposed and not emp.overtime_eligible:
            notes.append(f"{emp.full_name} tidak berhak upah lembur: lembur {hm(proposed)} dari tap tidak dibayar "
                         f"(ubah di Karyawan → Berhak Upah Lembur).")
        elif wanted is None and minutes < proposed:
            notes.append(f"Lembur dibatasi {hm(minutes)} per hari kerja (Pengaturan payroll); dari tap {hm(proposed)}.")

    detail = {LEAVE: f": {LEAVE_KINDS.get(kind, '')}" + (" ½ hari" if length == HALF else "")
                     + ({MC_OK: " (ada surat dokter)", MC_NONE: " (tanpa surat dokter)"}.get(mc, "")
                        if kind == SICK else "")}.get(choice, "")
    record_audit(organization=org, actor=user, action="attendance.resolve", target=day,
                 summary=f"{emp.full_name} {d:%d-%m-%Y}: {CHOICES[choice]}{detail}"
                         + (f" ({reason})" if reason else ""),
                 before=before, after=_snapshot(day), note=reason)
    return notes


class _DryRun(Exception):
    pass


class ResolveInput(serializers.Serializer):
    employee = serializers.UUIDField()
    date = serializers.DateField()
    choice = serializers.ChoiceField(choices=list(CHOICES))
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)
    clock_in = serializers.TimeField(required=False, allow_null=True, default=None)
    clock_out = serializers.TimeField(required=False, allow_null=True, default=None)
    overtime = serializers.IntegerField(required=False, allow_null=True, default=None, min_value=0, max_value=24 * 60)
    leave_kind = serializers.ChoiceField(choices=["", *LEAVE_KINDS], required=False, default="")
    leave_length = serializers.ChoiceField(choices=[FULL, HALF], required=False, default=FULL)
    mc = serializers.ChoiceField(choices=["", MC_OK, MC_NONE], required=False, default="")
    dry_run = serializers.BooleanField(required=False, default=False)


class DayResolveView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyStaff]                                      # G38-2: Staf HR too, no money

    def _employee(self, request, pk):
        return get_object_or_404(Employee.objects.select_related("default_shift"), pk=pk, organization=request.hr_org)

    def get(self, request):
        from .models import AttendanceDay
        p = request.query_params
        try:
            pk = serializers.UUIDField().to_internal_value(p.get("employee"))
            d = serializers.DateField().to_internal_value(p.get("date"))
        except (serializers.ValidationError, TypeError, ValueError):
            return Response({"success": False, "message": "Pilih karyawan dan tanggal."},
                            status=status.HTTP_400_BAD_REQUEST)
        org, emp = request.hr_org, self._employee(request, pk)
        day = (AttendanceDay.objects.filter(organization=org, employee=emp, date=d)
               .select_related("employee", "shift").first())
        state = load_state(org, emp, d, day)
        return Response({"success": True, **_payload(org, emp, d, day, state), "effect": effect(org, emp, d)})

    def post(self, request):
        from .models import AttendanceDay
        ser = ResolveInput(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        org = request.hr_org
        emp = self._employee(request, v["employee"])
        own = own_problem(request, emp.pk)                                                  # G38-2
        if own:
            return Response({"success": False, "message": own}, status=status.HTTP_403_FORBIDDEN)
        d = v["date"]
        before = effect(org, emp, d)
        after, notes = None, []
        try:
            with transaction.atomic():
                notes = apply(org, request.user, emp, d, v)
                after = effect(org, emp, d)
                if v["dry_run"]:
                    raise _DryRun()                       # roll back: the preview is exactly what saving does
        except _DryRun:
            pass
        except Refused as err:
            return Response({"success": False, "message": err.message}, status=status.HTTP_400_BAD_REQUEST)
        day = (AttendanceDay.objects.filter(organization=org, employee=emp, date=d)
               .select_related("employee", "shift").first())
        state = load_state(org, emp, d, day)
        delta = int(after["rupiah"]) - int(before["rupiah"])
        return Response({"success": True, "saved": not v["dry_run"], "before": before, "after": after,
                         "delta": str(delta), "consequences": consequences(before, after) + notes,
                         "day": _payload(org, emp, d, day, state)})
