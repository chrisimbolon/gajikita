# =============================================================================
# === backend/apps/attendance/pulang_questions.py ===
# =============================================================================
"""
G33-6 (18 Des 2026) — "Jam pulangnya jam berapa?": three more Saran SeeGaji for a day without a clock-out.

Why: Syaiful (DKCB, 5 Nov) worked until 06:54 the next morning. The import reads a tap from 2 h before the shift as a
new "masuk", and s1/s3 only look before 05:00, so nobody asked and his uang makan was missing. SeeGaji can't know what
a lone early tap is, so it ALWAYS asks and HR decides. Nothing here changes pay by itself.

  s5  day D has exactly ONE tap, in the morning and at least `early` minutes before the person's own shift starts, and
      D-1 has no clock-out: "Apakah 06:54 jam pulang 5 Nov?" -> the tap moves to D-1 (as s1/s3).
  s6  D has no clock-out and on D+1, a working day, he was first seen more than LATE_HOURS after his shift start, or
      not at all: "Lembur sampai malam? Isi jam pulang dari form lembur."
  s7  HR forgave D ("ada alasan") but it has no clock-out: lembur and uang makan malam can't be counted for it.

At most one question per day: s1/s3/s5 (a real tap) win over s2 (approved lembur), then s6, then s7.

Every company's own data decides, nothing is written for one customer: the person's shift, the company's night rule
(night_rules.py, for what happens to D after s5) and two settings (PayrollSettings.ask_missing_out / _minutes).

Quiet for: night-shift people, people who earn neither lembur nor "pulang malam" meals, locked days, days HR rejected
or fixed, cuti / izin / tidak wajib absen / libur, and days the data does not fully cover yet. "Covered" is per
machine: a fingerprint day counts as complete only when THAT machine has a tap on a later date (a file exported in
the morning, or one machine's file still missing, must never look like somebody who did not come back).

`Extra` carries what find() can't see in the period itself: `edge` is the day after the period (a tap on the 26th can
be the 25th's pulang), traced by the same payroll function as every other day.
"""
from dataclasses import dataclass, field
from datetime import date as Date, timedelta

from django.utils import timezone

LATE_HOURS = 2                 # D+1 first seen later than this after the shift start = "datang siang"
EARLIEST_MINUTES, LATEST_MINUTES = 10, 180          # the setting's limits (the import opens a day at most 2 h early)
KINDS = {"s5": "Tap pagi: jam pulang kemarin?", "s6": "Jam pulang belum ada", "s7": "Uang makan belum dihitung"}
FORM_SOURCE = "dari form lembur"


@dataclass
class Extra:
    on: bool = False                          # PayrollSettings.ask_missing_out
    early: int = 30                           # PayrollSettings.ask_missing_out_minutes
    edge: dict = None                         # the day after the period, as in collect_numbers' trace (None = not there)
    reach: dict = field(default_factory=dict)  # {date: the last date the source of that day's first tap has data for}


# ── pure ──

def can_earn(emp, t, rates):
    """Does a clock-out on this day matter for pay? Lembur, or a 'pulang malam' meal."""
    return bool(getattr(emp, "overtime_eligible", False)) or (t.get("meal_rule") == "late_out" and bool(rates.meal))


def _open_day(t):
    """A day whose missing clock-out may still be filled."""
    return (t["last_out"] is None and not t["locked"] and not t["exempt"] and not t["rejected"]
            and t["status"] != "leave" and not t["permit"] and not t["half_leave"])


def _start_minutes(shift):
    return shift.start_time.hour * 60 + shift.start_time.minute


def _reaches_past(extra, tap_day, d):
    return extra.reach.get(tap_day, Date.min) > d


def early_tap(emp, t, prev, day_taps, extra, rates):
    """s5: t's only tap may be prev's clock-out. -> the tap (local) or None."""
    if not extra.on or len(day_taps) != 1 or not _open_day(prev) or not (prev["first_in"] or prev["overtime"]):
        return None
    if t["locked"] or t["hr_fixed"] or t["exempt"] or t["rejected"] or t["disrupted"] or not can_earn(emp, prev, rates):
        return None
    tap = timezone.localtime(day_taps[0])
    if tap.date() != t["date"] or not _reaches_past(extra, t["date"], t["date"]):
        return None
    return tap if tap.hour * 60 + tap.minute <= _start_minutes(emp.default_shift) - extra.early else None


def came_back_late(emp, t, nxt, extra, rates):
    """s6: the words for "besoknya ..." when t has no clock-out and the next day says he may have worked late, or ""."""
    if not extra.on or nxt is None or not t["first_in"] or not _open_day(t) or not can_earn(emp, t, rates):
        return ""
    if (not nxt["working"] or nxt["exempt"] or nxt["rejected"] or nxt["disrupted"] or nxt["status"] == "leave"
            or nxt["permit"] or nxt["half_leave"] or nxt["late_permit"]):
        return ""                                           # a day off or a known reason says nothing about last night
    if not _reaches_past(extra, t["date"], nxt["date"]):
        return ""
    seen = nxt["first_in"] or nxt["last_out"]               # last_out alone: one tap in the afternoon (G17-1)
    if seen is None:
        return "besoknya tidak ada tap sama sekali" if nxt["absent"] else ""
    seen = timezone.localtime(seen)
    if seen.date() != nxt["date"] or seen.hour * 60 + seen.minute <= _start_minutes(emp.default_shift) + LATE_HOURS * 60:
        return ""
    return f"besoknya tap pertama baru jam {seen:%H:%M}"


def forgiven_without_out(emp, t, extra, rates):
    """s7: HR gave the day a reason, its clock-out is still missing."""
    return bool(extra.on and t["forgiven"] and t["decision"] == "approved" and t["first_in"] and _open_day(t)
                and can_earn(emp, t, rates) and _reaches_past(extra, t["date"], t["date"]))


def form_suggestions(emp, trace, notes, rates, dismissed, taken, extra, named_out, day_text):
    """
    s6 and s7, as find() returns them. taken: days that already have a question. named_out(date) -> "HH:MM" when HR's
    note names a clock-out, else "".
    """
    by_date = {t["date"]: t for t in trace}
    if extra.edge:
        by_date.setdefault(extra.edge["date"], extra.edge)
    out = []
    for t in trace:
        d, iso = t["date"], t["date"].isoformat()
        if d in taken or t["overtime"]:                     # approved lembur without a clock-out is s2
            continue
        kind, text = "", ""
        why = came_back_late(emp, t, by_date.get(d + timedelta(days=1)), extra, rates)
        if why and (iso, "s6") not in dismissed:
            kind = "s6"
            text = f"{day_text(d)} tidak ada jam pulang, dan {why}. Lembur sampai malam?"
        elif not why and (iso, "s7") not in dismissed and forgiven_without_out(emp, t, extra, rates):
            kind = "s7"
            text = f"{day_text(d)} tidak dipotong, tapi jam pulangnya belum ada. Kalau lembur malam, uang makannya belum dihitung."
        if not kind:
            continue
        named = named_out(d)
        note, reason = notes.get(d) or {}, (t.get("reason") or "").strip()
        evidence = [f"catatan HR: “{note.get('text') or note.get('code')}”"] if named else []
        if kind == "s7" and reason:
            evidence.append(f"alasan HR: “{reason[:80]}”")
        out.append({"id": f"{kind}:{iso}", "kind": kind, "kind_label": KINDS[kind], "date": iso, "to_date": None,
                    "tap": None, "strength": "lemah", "question": True, "text": text, "evidence": evidence,
                    "cost": "Isi jam pulang dari form lembur. Tidak lembur? Tutup saja, tidak ada yang berubah.",
                    "prefill": {"clock_in": None, "clock_out": named, "source": "catatan HR" if named else FORM_SOURCE,
                                "clock_in_source": ""}})
    return out


# ── the database part ──

def _reach(org, employee_ids, start, end):
    """{employee_id: {date: last date with data}} for each day's first tap, start .. end + 1 day. Two queries."""
    from django.db.models import Max
    from .models import ClockEvent
    machine = ClockEvent.Source.FINGERPRINT
    last = {m: timezone.localtime(at).date() for m, at in
            ClockEvent.objects.filter(organization=org, source=machine).order_by()
            .values_list("machine_id").annotate(at=Max("occurred_at"))}
    today = timezone.localdate()
    out = {}
    rows = (ClockEvent.objects.filter(organization=org, employee_id__in=employee_ids, day__date__gte=start,
                                      day__date__lte=end + timedelta(days=1))
            .order_by("occurred_at").values_list("employee_id", "day__date", "source", "machine_id"))
    for emp_id, d, source, machine_id in rows:
        # a phone or kiosk tap is live: everything before today is complete
        out.setdefault(emp_id, {}).setdefault(d, last.get(machine_id, d) if source == machine else today)
    return out


def _edge(org, emps, cfg, d):
    """{employee_id: the day d as payroll traces it}; nothing for a day that has not started yet."""
    from apps.payroll.payrun import _days_by_employee, _leaves_by_employee, collect_numbers
    from .late_permit import approved_map
    from .review import night_context
    if d > timezone.localdate():
        return {}
    ids = [e.id for e in emps]
    days, leaves = _days_by_employee(org, d, d, ids), _leaves_by_employee(org, d, d, ids)
    ctx, permits, now, out = night_context(org.id, ids, d, d), approved_map(org.id, d, d), timezone.now(), {}
    for emp in emps:
        trace = []
        collect_numbers(emp, d, d, cfg, days.get(emp.id, {}), leaves.get(emp.id, {}), now, ctx=ctx, trace=trace,
                        permits=permits)
        if trace:                                            # not employed that day: nothing
            out[emp.id] = trace[0]
    return out


def extras(org, emps, start, end, cfg):
    """{employee_id: Extra} for suggestions.find(): the settings, the day after the period and how far the data goes."""
    emps = list(emps)
    edge = _edge(org, emps, cfg, end + timedelta(days=1))
    reach = _reach(org, [e.id for e in emps], start, end) if cfg.ask_missing_out else {}
    return {e.id: Extra(on=cfg.ask_missing_out, early=cfg.ask_missing_out_minutes, edge=edge.get(e.id),
                        reach=reach.get(e.id, {})) for e in emps}
