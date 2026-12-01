# =============================================================================
# === backend/apps/attendance/team_verify.py ===
# =============================================================================
"""
G25-2 (1 Des 2026) — the atasan (SPV) verifies his crew's lembur hours on the phone (design note v0.3, section 5.6).

  GET  /api/worker/overtime/          team.verify: every day of his crew covered by an accepted SPL in the last
                                      VERIFY_DAYS days (his rencana, his "Catat dari log", HR's), newest first, with
                                      its state:
                                        open      taps in, overtime in the finger, not decided: he picks the hours
                                        mine      he verified it: "Ubah" until the payroll is locked or HR changes it
                                        hr        decided (or refused) by HR in the office: read only
                                        waiting   no taps imported yet ("menunggu absen")
                                        no_out    no pulang tap: HR fixes the time first
                                        none      no overtime in the finger
                                        not_eligible / locked: read only
  POST /api/worker/overtime/verify/   {days: [{day, minutes, note}]}  minutes = the PAID minutes he picked from
                                      "choices" (the finger rounded the company's way, then down in ½ hours to 0).
                                      Lower than the finger needs a reason. A Pompa day takes no hours. All or nothing.

His verification IS the day's decision (D3, D18, D19): decision "approved", overtime_approved_minutes, decided_by =
his phone login, decision_note = his reason. HR sees it in Siap gajian ("Disetujui atasan") and can still change it
there or in Tinjau per periode (then it is HR's decision). Late / early / ½-day handling of the day is not touched.
Every day is one audit line ("attendance.overtime_verify") with a batch id, so HR's "Urungkan" works on it too.
"""
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import AuditEntry
from apps.payroll.models import PayrollSettings, PayRun

from . import spl as S
from . import supervisor as V
from .day_status import Status
from .models import AttendanceDay, AttendanceExemption
from .review import evaluate, leaves_between, night_context
from .review_kinds import capped_overtime
from .review_overtime import as_pending, new_batch, snapshot
from .team_views import NOT_ATASAN, _bad, _forbidden, _me_or_403, crew_of, home

AUDIT_ACTION = "attendance.overtime_verify"
MAX_AT_ONCE = 100
WHY = {
    "waiting": "Menunggu absen (finger belum diimpor HR).",
    "no_out": "Tidak ada tap pulang: HR membetulkan jamnya dulu.",
    "none": "Tidak ada lembur di finger.",
    "hr": "Sudah diputuskan HR.",
    "not_eligible": "Tidak berhak upah lembur (data karyawan).",
    "locked": "Payroll periode itu sudah dikunci.",
    "dl": "Tugas luar (DL): tidak ada lembur.",                                       # G25-3b
}


def _hm(dt):
    return timezone.localtime(dt).strftime("%H:%M") if dt else None


def _locked_ranges(org, start, end):
    return list(PayRun.objects.filter(organization=org, status=PayRun.Status.LOCKED, period_start__lte=end,
                                      period_end__gte=start).values_list("period_start", "period_end"))


def verify_rows(me, org, crew, today, cfg=None):
    """Every (person, date) of my crew covered by an accepted SPL in the last VERIFY_DAYS days, newest first."""
    cfg = cfg or PayrollSettings.for_org(org)
    mode, rounding, cap = cfg.overtime_mode, cfg.overtime_rounding, cfg.overtime_daily_cap_minutes
    start = today - timedelta(days=V.VERIFY_DAYS)
    by_id = {e.pk: e for e in crew}
    if not by_id:
        return []
    index = S.spl_index(org.id, list(by_id), start, today)
    if not index:
        return []
    days = {(d.employee_id, d.date): d for d in
            AttendanceDay.objects.filter(organization=org, employee_id__in=list(by_id), date__gte=start, date__lte=today)
            .select_related("employee", "employee__default_shift", "shift").prefetch_related("events__site")}
    ctx = night_context(org.id, list(by_id), start, today)
    leaves = leaves_between(org.id, start, today)
    locked_ranges = _locked_ranges(org, start, today)
    dl_days = set()                                                     # G25-3b: a DL day has no lembur
    for e_id, s, e in (AttendanceExemption.objects.filter(organization=org, employee_id__in=list(by_id),
                                                          start__lte=today, end__gte=start,
                                                          reason__startswith=V.DL_PREFIX)
                       .values_list("employee_id", "start", "end")):
        dd = max(s, start)
        while dd <= min(e, today):
            dl_days.add((e_id, dd))
            dd += timedelta(days=1)
    now = timezone.now()
    rows = []
    for emp_id, d in sorted(index, key=lambda k: (-k[1].toordinal(), by_id[k[0]].full_name)):
        emp, ref, day = by_id[emp_id], index[(emp_id, d)], days.get((emp_id, d))
        pompa = ref.pay_as == S.INCENTIVE
        row = {"employee": {"id": str(emp.pk), "full_name": emp.full_name, "employee_no": emp.employee_no},
               "date": d.isoformat(), "spl": ref.number, "work": ref.work, "pompa": pompa,
               "day_id": str(day.pk) if day else None, "in": None, "out": None, "finger": 0, "rest_day": False,
               "flat_rest": False, "choices": [], "state": "waiting", "paid": None, "note": "", "can_verify": False,
               "why": ""}
        if day is not None:
            r = evaluate(as_pending(day), now, leave=leaves.get((emp_id, d), ""), ctx=ctx)
            rest = Status.DAY_OFF_WORK in r.tags or bool(r.holiday)
            proposed = r.overtime_proposed_minutes or 0
            base = capped_overtime(proposed, None if rest else cap) or 0
            choices = V.verify_choices(base, rest, mode, rounding)
            locked = day.is_locked or any(s <= d <= e for s, e in locked_ranges)
            decided = bool(day.decision) or day.overtime_approved_minutes is not None
            row.update({"in": _hm(r.first_in), "out": _hm(r.last_out), "finger": proposed, "rest_day": rest,
                        "flat_rest": rest and mode == "flat", "choices": choices, "base": base})
            if decided:
                row["paid"] = V.paid_minutes(day.overtime_approved_minutes or 0, rest, mode, rounding)
                row["note"] = day.decision_note or ""
                row["rejected"] = day.decision == "rejected"
                mine = day.decision == "approved" and day.decided_by_id is not None and day.decided_by_id == me.user_id
                state = "mine" if mine else "hr"
            elif not (r.first_in or r.last_out):
                state = "waiting"
            elif r.first_in and not r.last_out:
                state = "no_out"
            elif not proposed:
                state = "none"
            elif not emp.overtime_eligible and not pompa:
                state = "not_eligible"
            else:
                state = "open"
            if locked and state in ("open", "mine"):
                row["locked"] = True
                row["why"] = WHY["locked"]
            row["state"] = state
            row["can_verify"] = state in ("open", "mine") and not locked and bool(proposed)
        if (emp_id, d) in dl_days and row["state"] in ("open", "none", "no_out", "waiting"):    # G25-3b
            row["state"], row["can_verify"], row["why"] = "dl", False, ""
        if not row["why"] and row["state"] in WHY:
            row["why"] = WHY[row["state"]]
        rows.append(row)
    return rows


def to_verify(rows):
    return sum(1 for r in rows if r["state"] == "open" and r["can_verify"])


def _change_text(row, minutes, stored, note):
    who = f"{row['employee']['full_name']} {row['date'][8:10]}-{row['date'][5:7]}-{row['date'][:4]}"
    if row["pompa"]:
        return f"{who}: insentif pompa, tanpa jam lembur (atasan)"
    top = row["choices"][0]
    if row["flat_rest"]:
        what = "lembur hari libur disetujui atasan" if minutes else "hari libur tanpa lembur (atasan)"
    elif minutes == top:
        what = f"lembur disetujui atasan {V.hours_text(minutes)}" if minutes else "hadir, tanpa lembur (atasan)"
    elif minutes:
        what = f"lembur dikurangi atasan dari {V.hours_text(top)} ke {V.hours_text(minutes)}"
    else:
        what = f"hadir, tanpa lembur (atasan; finger {V.hours_text(top)})"
    return f"{who}: {what}" + (f": {note}" if note and minutes < top else "")


class VerifyView(APIView):
    """The SPV's verification of his crew's lembur hours. Final (D3): nothing waits for HR."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _me_or_403(request)
        if refused:
            return refused
        today = timezone.localdate()
        crew = crew_of(me, today)
        if not crew:
            return _forbidden(NOT_ATASAN)
        raw = request.data.get("days")
        if not isinstance(raw, list) or not raw:
            return _bad("Pilih minimal satu hari.")
        if len(raw) > MAX_AT_ONCE:
            return _bad(f"Paling banyak {MAX_AT_ONCE} hari sekaligus.")
        wanted = []
        for item in raw:
            if not isinstance(item, dict):
                return _bad("Data verifikasi tidak terbaca. Muat ulang halaman.")
            try:
                day_id = str(uuid.UUID(str(item.get("day"))))
                minutes = int(item.get("minutes"))
            except (ValueError, TypeError, AttributeError):
                return _bad("Data verifikasi tidak terbaca. Muat ulang halaman.")
            if minutes < 0:
                return _bad("Jam lembur tidak boleh minus.")
            wanted.append((day_id, minutes, str(item.get("note") or "").strip()[:200]))
        if len({w[0] for w in wanted}) != len(wanted):
            return _bad("Ada hari yang dipilih dua kali.")
        org = me.organization
        rows = {r["day_id"]: r for r in verify_rows(me, org, crew, today) if r["day_id"]}
        for day_id, minutes, note in wanted:
            row = rows.get(day_id)
            if row is None:
                return _bad("Ada hari yang bukan untuk Anda verifikasi (atau sudah berubah). Muat ulang halaman.")
            name = f"{row['employee']['full_name']} ({row['date'][8:10]}-{row['date'][5:7]})"
            if not row["can_verify"]:
                return _bad(f"{name}: {row['why'] or 'tidak bisa diverifikasi.'}")
            problem = V.verify_problem(minutes, row["choices"], note, row["pompa"])
            if problem:
                return _bad(f"{name}: {problem}")
        batch, now, audits, done = new_batch(), timezone.now(), [], 0
        with transaction.atomic():
            locked = {str(d.pk): d for d in AttendanceDay.objects.select_for_update().filter(
                organization=org, pk__in=[w[0] for w in wanted])}
            for day_id, minutes, note in wanted:
                row, day = rows[day_id], locked.get(day_id)
                if day is None or day.is_locked or (day.decision and day.decided_by_id != request.user.id):
                    transaction.set_rollback(True)
                    return _bad(f"{row['employee']['full_name']} ({row['date'][8:10]}-{row['date'][5:7]}): "
                                f"baru saja diubah HR. Muat ulang halaman.")
                stored = V.stored_minutes(minutes, row["choices"], row["base"], row["pompa"])
                text = V.POMPA_NOTE if row["pompa"] else (note if minutes < row["choices"][0] else "")
                new = ("approved", stored or None, text, request.user.id)
                if (day.decision, day.overtime_approved_minutes, day.decision_note, day.decided_by_id) == new:
                    continue
                before = snapshot(day)
                day.decision, day.overtime_approved_minutes, day.decision_note = "approved", stored or None, text
                day.decided_by, day.decided_at = request.user, now
                day.save(update_fields=["decision", "overtime_approved_minutes", "decision_note", "decided_by",
                                        "decided_at", "updated_at"])
                audits.append(AuditEntry(
                    organization=org, actor=request.user, action=AUDIT_ACTION,
                    target_type=day._meta.label_lower, target_id=str(day.pk),
                    summary=_change_text(row, minutes, stored, note)[:255],
                    data={"before": before, "after": snapshot(day), "batch": batch, "proposed": row["finger"],
                          "picked": minutes, "atasan": me.full_name, "spl": row["spl"], "note": text}))
                done += 1
            AuditEntry.objects.bulk_create(audits, batch_size=500)
        body = home(me)
        body["message"] = f"{done} hari lembur diverifikasi." if done else "Tidak ada yang berubah."
        return Response(body)
