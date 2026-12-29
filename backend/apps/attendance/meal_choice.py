# =============================================================================
# === backend/apps/attendance/meal_choice.py ===
# =============================================================================
"""
G46a (29 Des 2026) — uang makan per day: the company rule, or HR's own answer.

Why: at DKCB a supervisor (from kas kecil), the batching plant manager or a customer often pays the food of a night's
work. The rule says who EARNED a meal, not who already paid it. Anthony's three answers per person per day:

  rule   Sesuai aturan perusahaan   no MealDecision row: payroll/meals.py decides, as before G46
  none   Tidak ada uang makan       count 0, with who paid (Supervisor / manager, Customer, Lainnya + catatan)
  set    Ditentukan HR              count 1..5 times the company's uang makan, with a catatan

One place decides and one place reads: decide() saves, review.night_context() hands the choices to
payrun.collect_numbers(), so payroll, Rekap, Log kehadiran and Ringkasan always agree. The rule's own number stays in the
trace ("meal_ruled") and on the screen. Only the number of meals changes: not lembur, sarapan, attendance or late minutes.
A total typed on the payroll line (Angka payroll) still wins over the days, as it does for every number; the answer says so.
"""
from dataclasses import dataclass
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from apps.core.audit import record_audit
from apps.employees.models import Employee

from .models import AttendanceDay, MealDecision

RULE, NONE, SET = "rule", "none", "set"
MODES = {RULE: "Sesuai aturan perusahaan", NONE: "Tidak ada uang makan", SET: "Ditentukan HR"}
PAID_BY = dict(MealDecision.PaidBy.choices)
MAX = MealDecision.MAX
DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")


class Refused(Exception):
    """Nothing was saved. problems: [{"employee", "name", "message"}] (employee None = about the whole request)."""
    def __init__(self, problems):
        self.problems = [{"employee": None, "name": "", "message": problems}] if isinstance(problems, str) else problems
        super().__init__(" ".join(p["message"] for p in self.problems))


@dataclass(frozen=True)
class Choice:
    """One saved answer, as every screen reads it."""
    count: int
    paid_by: str = ""
    note: str = ""
    by: str = ""
    at: datetime | None = None

    @property
    def mode(self):
        return SET if self.count else NONE

    def why(self):
        """"ditanggung customer. «nasi kotak»"."""
        who = {"supervisor": "ditanggung supervisor / manager (kas kecil)", "customer": "ditanggung customer"}.get(self.paid_by, "")
        return ", ".join(x for x in (who, f"«{self.note}»" if self.note else "") if x)

    def text(self, ruled):
        return f"Keputusan HR{': ' if self.why() else ''}{self.why()} (aturan {ruled}×)"

    def payload(self):
        return {"mode": self.mode, "count": self.count, "paid_by": self.paid_by, "paid_by_label": PAID_BY.get(self.paid_by, ""),
                "note": self.note, "by": self.by, "at": self.at.isoformat() if self.at else None}


def choices_between(organization_id, employee_ids, start, end):
    """{(employee_id, date): Choice}. One query."""
    qs = MealDecision.objects.filter(organization_id=organization_id, date__gte=start, date__lte=end)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    return {(v["employee_id"], v["date"]): Choice(v["count"], v["paid_by"], v["note"], v["decided_by__full_name"] or "", v["decided_at"])
            for v in qs.values("employee_id", "date", "count", "paid_by", "note", "decided_by__full_name", "decided_at")}


def parse(mode, count, paid_by, note):
    """The form -> (count, paid_by, note), or None for the rule. Refused with what is missing. Pure."""
    note = " ".join(str(note or "").split())
    if len(note) > 200:
        raise Refused("Catatan paling panjang 200 huruf.")
    if mode == RULE:
        return None
    if mode == NONE:
        if paid_by not in PAID_BY:
            raise Refused("Pilih siapa yang sudah menanggung makannya.")
        if paid_by == MealDecision.PaidBy.OTHER and not note:
            raise Refused("Tulis siapa yang menanggung atau alasannya di Catatan.")
        return 0, paid_by, note
    if mode == SET:
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX:
            raise Refused(f"Isi berapa kali: 1 sampai {MAX}. Untuk 0, pilih «{MODES[NONE]}».")
        if not note:
            raise Refused("Tulis alasannya di Catatan.")
        return count, "", note
    raise Refused("Pilih salah satu dari tiga pilihan.")


# ── reading one date ──

def day_traces(org, date, employees, now=None):
    """{employee_id: that day as payroll decides it} (payrun.collect_numbers, one day)."""
    from apps.payroll.models import PayrollSettings
    from apps.payroll.payrun import _days_by_employee, _leaves_by_employee, collect_numbers
    from .review import night_context
    ids, now, cfg = [e.pk for e in employees], now or timezone.now(), PayrollSettings.for_org(org)
    days, leaves = _days_by_employee(org, date, date, ids), _leaves_by_employee(org, date, date, ids)
    ctx, permits, out = night_context(org.pk, ids, date, date), _permits(org, date), {}
    for e in employees:
        trace = []
        collect_numbers(e, date, date, cfg, days.get(e.pk, {}), leaves.get(e.pk, {}), now, ctx=ctx, trace=trace, permits=permits)
        if trace:                                                                       # none = not employed that day
            out[e.pk] = trace[0]
    return out


def _permits(org, date):
    from .late_permit import approved_map
    return approved_map(org.pk, date, date)


def locked_ids(org, date, ids):
    """(payroll name or "", {employee ids whose own day is locked})."""
    from apps.payroll.models import PayRun
    run = PayRun.objects.filter(organization=org, period_start__lte=date, period_end__gte=date, status=PayRun.Status.LOCKED).first()
    return (run.name if run else ""), set(AttendanceDay.objects.filter(organization=org, employee_id__in=ids, date=date, is_locked=True)
                                          .values_list("employee_id", flat=True))


def blocker(emp, trace, date, locked, own="", today=None):
    """Why nobody can answer for this person and day, or ""."""
    if own:
        return own
    if locked:
        return f"{locked} sudah dikunci dan dibayar seperti ini. Buka kunci payroll dulu."
    if date > (today or timezone.localdate()):
        return "Hari ini belum lewat."
    if trace is None:
        return "Belum atau sudah tidak bekerja di tanggal itu."
    return ""


# ── saving ──

def _effect(line):
    """What HR sees of one slip: meals and bersih."""
    override = (line.override or {}).get("meal_days")
    return {"meals": (line.auto or {}).get("meal_days", 0), "net": f"{line.net:.2f}", "fixed_total": override not in (None, "")}


def decide(org, actor, date, employee_ids, mode, count=None, paid_by="", note="", own_problem=lambda pk: "", dry_run=False, now=None):
    """
    The same answer for one or more people on one date. All or nothing (Refused). Draft payroll lines of the people whose
    answer changed are read again (payrun.recalculate_line); nobody else's.
    -> {"changed": n, "people": [{"employee", "name", "before", "after", "slip": {...} or None}]}
    dry_run: exactly the same, rolled back, so the preview is what saving does.
    """
    from apps.payroll.models import PayRunLine, PayRun
    from apps.payroll.payrun import recalculate_line
    answer = parse(mode, count, paid_by, note)
    ids = list(dict.fromkeys(employee_ids))
    if not ids:
        raise Refused("Pilih minimal satu karyawan.")
    with transaction.atomic():
        # the people first, then the payroll: two people saving at once go in turn, and Kunci waits for us or we see it
        people = list(Employee.objects.select_for_update(of=("self",)).select_related("default_shift")
                      .filter(organization=org, pk__in=ids).order_by("employee_no", "pk"))
        if len(people) != len(ids):
            raise Refused("Ada karyawan yang tidak ditemukan di perusahaan ini.")
        list(PayRun.objects.select_for_update().filter(organization=org, period_start__lte=date, period_end__gte=date))
        run_locked, day_locked = locked_ids(org, date, ids)
        traces, problems = day_traces(org, date, people, now), []
        for e in people:
            t = traces.get(e.pk)
            why = blocker(e, t, date, run_locked or ("Hari ini" if e.pk in day_locked else ""), own_problem(e.pk))
            if not why and mode == SET and not t["present"]:
                why = ("Tidak ada kehadiran hari itu. Uang makannya dicatat di Produksi." if t["status"] == "free" else
                       "Tidak masuk hari itu. Perbaiki dulu harinya di «Apa yang terjadi hari ini?».")
            if why:
                problems.append({"employee": str(e.pk), "name": e.full_name, "message": f"{e.full_name}: {why}"})
        if problems:
            raise Refused(problems)
        saved = {x.employee_id: x for x in MealDecision.objects.select_for_update().filter(employee__in=people, date=date)}
        lines = {l.employee_id: l for l in PayRunLine.objects.select_related("employee", "employee__default_shift", "run", "run__organization")
                 .filter(run__organization=org, employee__in=people, run__period_start__lte=date, run__period_end__gte=date)}
        out = []
        for e in people:
            t, old, line = traces[e.pk], saved.get(e.pk), lines.get(e.pk)
            if answer is None and old is None or old is not None and (old.count, old.paid_by, old.note) == answer:
                continue
            if line is not None and dry_run:
                recalculate_line(line, now)                    # the preview shows this change alone, not older ones
            before = _effect(line) if line is not None else None
            if answer is None:
                old.delete()
            else:
                MealDecision.objects.update_or_create(employee=e, date=date, defaults={
                    "organization": org, "count": answer[0], "paid_by": answer[1], "note": answer[2],
                    "decided_by": actor if getattr(actor, "is_authenticated", False) else None})
            meals = t["meal_ruled"] if answer is None else answer[0]
            was = f"{t['meal']}× · " + (_words(old) if old else "aturan")
            now_is = f"{meals}× · " + ("aturan" if answer is None else _words(Choice(*answer)))
            if not dry_run:
                record_audit(organization=org, actor=actor, action="attendance.meal", target=e, note=answer[2] if answer else "",
                             changes=[{"key": "meal", "label": f"Uang makan {date:%d-%m-%Y}", "before": was, "after": now_is}],
                             summary=f"{e.full_name}: uang makan {DAYS[date.weekday()]} {date:%d-%m-%Y} {t['meal']}× -> {meals}×"
                                     + (" (kembali ke aturan)" if answer is None else ""))
            slip = None
            if line is not None:
                recalculate_line(line, now)
                after = _effect(line)
                slip = {"run": line.run.name, "meals_before": before["meals"], "meals_after": after["meals"],
                        "net_before": before["net"], "net_after": after["net"], "fixed_total": after["fixed_total"]}
            out.append({"employee": str(e.pk), "name": e.full_name, "before": t["meal"], "after": meals, "slip": slip})
        if dry_run:
            transaction.set_rollback(True)
    return {"changed": len(out), "people": out}


def _words(x):
    """What the log says about an answer: "Supervisor / manager (kas kecil) · nasi kotak"."""
    return " · ".join(w for w in (PAID_BY.get(x.paid_by, "") or MODES[SET], x.note) if w)
