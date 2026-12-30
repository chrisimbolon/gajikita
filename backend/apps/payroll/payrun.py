# =============================================================================
# === backend/apps/payroll/payrun.py ===
# =============================================================================
"""
Running payroll for a company (G8b part 1, 1 Nov 2026): the glue between the
database and the pure engine.

  collect_numbers()  one employee's period, from attendance and leave:
                     present days, absent days, unpaid leave, days outside employment,
                     approved overtime per day, late / early minutes, meal days,
                     days still waiting in Perlu Tinjau
  create_run()       a new draft run with a line per employee (recurring items copied
                     from each person's previous run), then calculate_run()
  calculate_run()    refresh the numbers from attendance and recalculate every slip
  lock_run() / reopen_run()   locking also locks those attendance days (is_locked)
"""
from collections import Counter, defaultdict
from datetime import date as Date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.attendance.day_status import DL_PREFIX, Status                                  # G25-4: DL_PREFIX
from apps.attendance import late_permit_rules                                              # G25-5b-3
from apps.attendance.models import AttendanceDay
from apps.attendance.rekap_codes import day_cell, outside_cell
from apps.attendance.review import evaluate, evaluate_missing, night_context
from apps.core.audit import record_audit
from apps.employees.models import Employee
from . import meals                                                     # G12d
from apps.leave.models import LeaveRequest
from apps.leave.rules import SICK, UNPAID_PAY_KINDS                                     # G25-5b-1

from . import engine, slip_explain
from .models import PayrollSettings, PayRun, PayRunItem, PayRunLine

MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]
# what HR may correct on a line, with the plain words the page shows
OVERRIDE_FIELDS = {
    "overtime_hours": "Jam lembur", "rest_days_worked": "Hari lembur libur", "meal_days": "Hari uang makan",
    "late_minutes": "Menit terlambat", "unpaid_days": "Hari potong gaji",
    "breakfast_days": "Hari uang sarapan",                                       # G12e
}


class PayrollError(Exception):
    pass


def rupiah(value):
    """-1108500 -> '-1.108.500', for messages."""
    return f"{Decimal(value):,.0f}".replace(",", ".")


# G17-0 (13 Nov 2026): a payslip below zero is never right. In R1 Dony's night shifts were read as day
# shifts and his net pay came out at -1.108.500. The line keeps its numbers (HR must see why), but the run
# can't be locked until every net pay is zero or more.
NEGATIVE_WARNING = ("Gaji bersih minus (Rp {net}). Payroll tidak bisa dikunci sebelum ini diperbaiki: cek absensinya "
                    "(terlambat, tidak hadir, tidak wajib absen) atau kurangi potongannya (pinjaman, potongan lain).")


def _dates(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def employees_in_period(org, start, end):
    return (Employee.objects.filter(organization=org, join_date__lte=end)
            .filter(Q(end_date__isnull=True) | Q(end_date__gte=start))
            .filter(Q(status=Employee.Status.ACTIVE) | Q(end_date__isnull=False))
            .select_related("default_shift").order_by("full_name"))


def _days_by_employee(org, start, end, employee_ids):
    days = defaultdict(dict)
    qs = (AttendanceDay.objects.filter(organization=org, employee_id__in=employee_ids, date__gte=start, date__lte=end)
          .select_related("employee", "employee__default_shift", "shift").prefetch_related("events__site"))
    for d in qs:
        days[d.employee_id][d.date] = d
    return days


def _leaves_by_employee(org, start, end, employee_ids):
    """
    {employee_id: {date: (kind, label, pay_pct, loses_bonus)}} for approved leave in the period.
    G14-2: pay_pct < 100 on cuti melahirkan days from month 5 (UU 27/2026 Pasal 123 ayat 3, Pengaturan cuti);
    loses_bonus on cuti melahirkan / istirahat keguguran / istirahat panjang days unless the company keeps the
    attendance bonus.
    """
    from apps.leave import rules as leave_rules
    from apps.leave.models import LeaveSettings
    cfg = LeaveSettings.for_org(org)
    out = defaultdict(dict)
    qs = LeaveRequest.objects.filter(organization=org, employee_id__in=employee_ids, status=LeaveRequest.Status.APPROVED,
                                     start_date__lte=end, end_date__gte=start)
    for l in qs:
        cut_from = leave_rules.maternity_reduced_from(l.start_date) if l.kind == leave_rules.MATERNITY else None
        loses = l.kind in leave_rules.CALENDAR_KINDS and not cfg.long_leave_keeps_attendance_bonus
        for d in _dates(max(l.start_date, start), min(l.end_date, end)):
            pct = cfg.maternity_extension_pay if (cut_from and d >= cut_from) else 100
            out[l.employee_id][d] = (l.pay_kind, l.label, pct, loses)        # G25-5b-1: sick without letter = UL
    return out


def collect_numbers(emp, start, end, cfg, days, leaves, now, cells=None, ctx=None, trace=None, permits=None):
    """
    The month's numbers for one employee. With cells=[], also one Rekap Absensi cell per day (G10).
    ctx: review.night_context() for the whole screen (G12e); None = load it for this one person.
    G20-1: with trace=[], also one dict per day of employment saying what this function decided for it (late,
    early, ½ days, absent, meals...), so Log Kehadiran explains the payroll with the payroll's own decisions.
    """
    ctx = ctx or night_context(emp.organization_id, [emp.id], start, end)
    if permits is None:                                                 # G25-5b-3: izin terlambat (approved)
        from apps.attendance.late_permit import approved_map
        permits = approved_map(emp.organization_id, start, end, emp.id)
    shift = emp.default_shift
    nums = {"working_days": 0, "present_days": 0, "absent_days": 0, "unpaid_leave_days": 0, "outside_days": 0, "paid_leave_days": 0,
            "overtime": [], "late_raw": [], "meal_days": 0, "breakfast_days": 0, "review_days": 0, "leave": {},
            "exempt_days": 0, "exempt_reason": "", "half_days": 0,                     # G12i, G17-1
            "dl_days": 0, "dl_task": "",                                              # G25-4: tugas luar
            "free_days": 0,                                                           # G45-5c
            "disrupted_days": 0, "disrupted_reason": "", "holiday_days": 0, "holiday_reason": "",   # G17-2
            "permit_half_days": 0, "overtime_open_days": 0,                          # G17-4, G17-7
            "sick_days": 0,                                                           # G13-3
            "reduced_pay_days": 0, "reduced_pay_pct": 100, "long_leave_days": 0,      # G14-2
            "spl_days": 0, "overtime_no_spl_days": 0, "spl_over_plan_days": 0, "spl_no_consent_days": 0,   # G17-E1
            "long_halves": 0, "long_days": 0,                                         # G13-4
            "long_rules": []}                                                         # G25-5a2: the rules that cut
    leave_count = Counter()
    meal_rule = meals.rule_for(emp.meal_rule, cfg.meal_rule)              # G12d: per employee
    tz = timezone.get_current_timezone()
    breakfast = bool(cfg.breakfast_allowance) and meal_rule != meals.NONE           # G12e
    for d in _dates(start, end):
        if d < emp.join_date or (emp.end_date and d > emp.end_date):
            nums["outside_days"] += 1
            if cells is not None:
                cells.append(outside_cell(d))
            continue
        working = shift is None or shift.is_working_day(d)
        day, leave = days.get(d), leaves.get(d)
        label = leave[1] if leave else ""
        if leave and len(leave) > 2 and leave[2] < 100:            # G14-2: cuti melahirkan months 5-6 (calendar days)
            nums["reduced_pay_days"] += 1
            nums["reduced_pay_pct"] = leave[2]
        r = evaluate(day, now, leave=label, ctx=ctx) if day else evaluate_missing(emp, d, now, leave=label, ctx=ctx)
        if r.holiday:                                       # G17-2: not a working day; worked = rest-day pay
            working = False
            nums["holiday_days"] += 1
            nums["holiday_reason"] = nums["holiday_reason"] or r.event
        if r.status == Status.FREE:                         # G45-5c: paid per job: not a day he had to come
            working = False
            nums["free_days"] += 1
        if r.disrupted:
            nums["disrupted_days"] += 1
            nums["disrupted_reason"] = nums["disrupted_reason"] or r.event
        if working:
            nums["working_days"] += 1
        absent = r.status == Status.ABSENT or (r.status == Status.REJECTED and working)     # G20-1: named
        present = False                                                                # G21-1: for the trace
        if r.status == Status.LEAVE:
            leave_count[label] += 1
            if leave and leave[0] == SICK:                                          # G13-3
                nums["sick_days"] += 1
            if len(leave) > 3 and leave[3]:                                          # G14-2: attendance bonus
                nums["long_leave_days"] += 1
            if leave[0] in UNPAID_PAY_KINDS:                                         # G25-5b-1
                nums["unpaid_leave_days"] += 1
            else:
                nums["paid_leave_days"] += 1
        elif r.status == Status.EXEMPT:                     # G12i: tidak wajib absen = worked
            nums["present_days"] += 1
            present = True
            if r.exempt_reason.startswith(DL_PREFIX):       # G25-4: tugas luar (DL), a normal working day
                nums["dl_days"] += 1
                nums["dl_task"] = nums["dl_task"] or r.exempt_reason[len(DL_PREFIX):]
            else:
                nums["exempt_days"] += 1
                nums["exempt_reason"] = nums["exempt_reason"] or r.exempt_reason
        elif absent:
            nums["absent_days"] += 1
        elif r.first_in or r.last_out or r.disrupted or r.half_leave:   # G17-1 lone clock-out; G17-2; G17-4
            nums["present_days"] += 1
            present = True
        if day is not None and r.needs_review and not day.decision:
            nums["review_days"] += 1
        if day is not None and not day.decision and r.overtime_proposed_minutes and day.overtime_approved_minutes is None \
                and not r.overtime_spl_minutes and not r.overtime_no_spl and not r.spl_incentive:   # G17-E1; G25-1
            nums["overtime_open_days"] += 1                                            # G17-7
        forgiven = day is not None and day.waive_late and day.decision != "rejected"   # G17-7: "Maafkan" alone
        one_tap = bool(cfg.single_tap_half_day and r.half_day and not forgiven)
        if one_tap:                                                        # G17-1: ½ day unpaid
            nums["half_days"] += 1
        permit = r.half_leave == "unpaid"
        if permit:                                                         # G17-4: ½ day permit without pay
            nums["permit_half_days"] += 1
        late = r.late_minutes if Status.LATE in r.tags else 0
        early = r.early_minutes if Status.EARLY_OUT in r.tags else 0
        rules = engine.day_late_rules(d, cfg)                                                    # G25-5a
        permit_until = permits.get((emp.id, d))                                                  # G25-5b-3
        late, rules, permit_ok = late_permit_rules.adjust(
            late, rules, permit_until, timezone.localtime(r.first_in) if r.first_in else None, cfg.late_permit_fine)
        late_in, early_in = late, early                                                          # G20-1
        cut = engine.late_split(late, early, rules, room=2 - int(one_tap) - int(permit))         # G13-4, G25-5a
        late, early, long_halves = cut.late, cut.early, cut.halves
        if long_halves:
            nums["long_halves"] += long_halves
            nums["long_days"] += 1
            for rule in (cut.late_rule, cut.early_rule):
                words = engine.late_rule_text(rules, rule)
                if words and words not in nums["long_rules"]:
                    nums["long_rules"].append(words)
        if late or early:
            nums["late_raw"].append([late, early])
        ot = day.overtime_approved_minutes if (day is not None and day.decision == "approved") else 0
        if not ot and r.overtime_spl_minutes:                     # G17-E1: SPL mode, HR hasn't decided the day
            from apps.attendance.review_kinds import capped_overtime
            ot = capped_overtime(r.overtime_spl_minutes, cfg.overtime_daily_cap_minutes if working else None) or 0
            nums["spl_days"] += 1
        if r.overtime_no_spl:
            nums["overtime_no_spl_days"] += 1
        if ot and r.spl_over_plan:
            nums["spl_over_plan_days"] += 1
        if ot and r.spl and r.spl_consent and r.spl_consent != "yes":
            nums["spl_no_consent_days"] += 1
        if ot:
            nums["overtime"].append({"date": d.isoformat(), "minutes": ot, "rest_day": not working})
        rejected = r.status == Status.REJECTED
        no_taps = rejected or r.status == Status.EXEMPT          # G12i: taps decide nothing on an exempt day
        meal_ot = bool(cfg.meal_needs_overtime and emp.overtime_eligible)                # G23-1
        meal = meals.meal_count(meal_rule, d, r.first_in, r.last_out, no_taps, ot,
                                cfg.meal_late_after, tz, midnight_extra=cfg.meal_midnight_extra, needs_overtime=meal_ot)
        ruled, choice = meal, ctx.meal_for(emp.id, d)                                    # G46a: HR's own answer wins
        if choice is not None:
            meal = choice.count
        meal_wait = choice is None and not meal and meals.waits_for_overtime(meal_rule, d, r.first_in, r.last_out, no_taps, ot,
                                                          cfg.meal_late_after, tz, meal_ot)
        if meal_wait:
            nums["meal_wait_days"] = nums.get("meal_wait_days", 0) + 1
        nums["meal_days"] += meal
        got_breakfast = bool(breakfast and (ot or r.spl or not cfg.breakfast_needs_overtime)
                             and meals.earns_breakfast(d, r.first_in, no_taps, cfg.breakfast_before, tz))   # G13-4
        if got_breakfast:
            nums["breakfast_days"] += 1
        if cells is not None:
            cells.append(day_cell(d, r, day, leave, ot))
        if trace is not None:                                                             # G20-1
            trace.append({
                "date": d, "day_id": str(day.id) if day is not None else None, "working": working,
                "status": r.status, "first_in": r.first_in, "last_out": r.last_out, "event": r.event,
                "late_raw": r.late_minutes or 0, "early_raw": r.early_minutes or 0,
                "inside_grace": r.inside_grace_minutes or 0,
                "night_excused": r.night_excused_minutes or 0, "night_note": r.night_note,             # G20-2
                "locked": bool(day is not None and day.is_locked),                                       # G20-2
                "late_tag": Status.LATE in r.tags, "early_tag": Status.EARLY_OUT in r.tags,
                "late": late, "early": early, "late_half": bool(late_in and not late),
                "early_half": bool(early_in and not early),
                "late_halves": cut.late_halves, "early_halves": cut.early_halves,                       # G25-5a
                "late_rule": engine.late_rule_text(rules, cut.late_rule),
                "early_rule": engine.late_rule_text(rules, cut.early_rule),
                "one_tap": one_tap, "permit": permit, "half_leave": r.half_leave, "forgiven": forgiven,
                "late_permit": f"{permit_until:%H:%M}" if permit_until and r.late_minutes else "",       # G25-5b-3
                "late_permit_ok": permit_ok,
                "hr_fixed": day is not None and (day.hr_in is not None or day.hr_out is not None),
                "decision": day.decision if day is not None else "", "rejected": rejected,
                "decided_role": day.decided_role if day is not None else "",                             # G45-3a
                "reason": day.decision_note if day is not None else "",                                  # G33-6
                "leave_kind": leave[0] if leave else "", "leave_label": label,
                "absent": absent, "unpaid_leave": bool(r.status == Status.LEAVE and leave and leave[0] in UNPAID_PAY_KINDS),
                "exempt": r.status == Status.EXEMPT, "meal": meal, "breakfast": got_breakfast, "overtime": ot,
                "exempt_label": r.label if r.status == Status.EXEMPT else "",                    # G25-4
                "meal_rule": meal_rule, "meal_wait": meal_wait,                                 # G23-1
                "meal_ruled": ruled, "meal_hr": choice,                                          # G46a
                "overtime_open": bool(day is not None and not day.decision and r.overtime_proposed_minutes),
                "present": present, "holiday": bool(r.holiday), "disrupted": bool(r.disrupted),       # G21-1
                "worked_minutes": r.worked_minutes or 0, "spl": r.spl or "", "night_rule": r.night_rule or "",
                "overtime_proposed": r.overtime_proposed_minutes or 0,                            # G49a: read by slip_explain
                "overtime_no_spl": bool(r.overtime_no_spl), "spl_incentive": bool(r.spl_incentive),
            })
    nums["leave"] = dict(leave_count)
    nums["late_minutes"] = engine.chargeable_late_minutes(nums["late_raw"], cfg.late_tolerance_minutes)
    half = nums["half_days"] + nums["permit_half_days"] + nums["long_halves"]        # G17-1, G17-4, G13-4
    nums["unpaid_days"] = (nums["absent_days"] + nums["unpaid_leave_days"] + nums["outside_days"]
                           + (half // 2 if half % 2 == 0 else half / 2))                # G17-1: 1 -> 0.5
    if emp.fixed_allowance or emp.attendance_bonus:          # G45-5c changes what HR reads, never the money: an allowance
        nums["unpaid_days"] += nums["free_days"]             # or bonus is still earned by days, as before
    return nums


def _dec(value):
    return Decimal(str(value)) if value not in (None, "") else None


def calculate_line(line, cfg):
    """Engine inputs from the line's numbers + HR's corrections + items -> the slip, stored on the line."""
    emp = line.employee
    shift = emp.default_shift
    working_days = shift.working_days if shift else "123456"
    rules = cfg.rules(working_days)
    nums, fix = line.auto or {}, line.override or {}

    def pick(key):
        return _dec(fix[key]) if key in fix else _dec(nums.get(key, 0)) or Decimal("0")

    base, allowance = Decimal(emp.base_rate or 0), Decimal(emp.fixed_allowance or 0)
    unpaid = pick("unpaid_days")
    unpaid_for_bonus = unpaid                        # G13-3: a daily worker's absent days still lose the bonus
    terms_kw = {}
    if emp.pay_type == Employee.PayType.DAILY:
        pattern = engine.week_pattern(working_days)
        days_paid = Decimal(nums.get("present_days", 0)) + Decimal(nums.get("paid_leave_days", 0))
        terms_kw = {"overtime_basis": base * {6: 25, 5: 21}[pattern] + allowance, "check_minimum_wage": False}
        base, unpaid = base * days_paid, Decimal("0")
    elif emp.pay_type == Employee.PayType.PIECE:
        terms_kw = {"check_minimum_wage": False, "overtime_eligible": False}
        base = Decimal("0")
    terms = engine.EmployeeTerms(base_salary=base, fixed_allowance=allowance, bpjs_tk=emp.bpjs_tk_enrolled,
                                 overtime_eligible=terms_kw.pop("overtime_eligible", emp.overtime_eligible),
                                 jht_by_company=emp.jht_by_company,                                       # G13-3
                                 bpjs_wage=Decimal(emp.bpjs_wage) if emp.bpjs_wage else None,             # G16-1
                                 jp=emp.jp_enrolled,
                                 attendance_bonus=Decimal(emp.attendance_bonus or 0),
                                 under_one_year=(engine.serves_under_one_year(emp.join_date, line.run.period_end)   # G18-0
                                                 if emp.join_date else None),
                                 **terms_kw)

    items = list(line.items.all())
    from .production import production_extras                                          # G26-2
    made, made_codes, made_warnings = production_extras(line, cfg)                      # G43-2a: + warnings
    to_extra = lambda i: engine.Extra(i.code, i.label, i.amount, quantity=i.quantity, unit=i.unit, rate=i.rate)
    if "overtime_hours" in fix:
        ot_days, ot_hours, rest_days = (), pick("overtime_hours"), pick("rest_days_worked")
    else:
        ot_days = tuple(engine.OvertimeDay(Date.fromisoformat(o["date"]), int(o["minutes"]),
                                           bool(o["rest_day"])) for o in nums.get("overtime", []))
        ot_hours = rest_days = None
    period = engine.PeriodInput(
        overtime_days=ot_days, overtime_hours=ot_hours, rest_days_worked=rest_days,
        meal_days=pick("meal_days"), breakfast_days=pick("breakfast_days"),               # G12e
        late_minutes=pick("late_minutes"), unpaid_days=unpaid,
        sick_days=_dec(nums.get("sick_days", 0)) or Decimal("0"), attendance_unpaid_days=unpaid_for_bonus,   # G13-3
        reduced_pay_days=(pick("reduced_pay_days") if emp.pay_type == Employee.PayType.MONTHLY      # G14-2
                          else Decimal("0")),
        reduced_pay_pct=_dec(nums.get("reduced_pay_pct", 100)) or Decimal("0"),
        long_leave_days=_dec(nums.get("long_leave_days", 0)) or Decimal("0"),
        additions=tuple(to_extra(i) for i in items if i.kind == PayRunItem.Kind.EARNING and i.amount
                        and i.code not in made_codes) + made,                                  # G26-2: Produksi
        deductions=tuple(to_extra(i) for i in items if i.kind == PayRunItem.Kind.DEDUCTION and i.amount),   # 0 = skipped
    )
    slip = engine.calculate(terms, period, rules)
    slip.warnings += made_warnings                                                   # G43-2a: bagi hasil
    if cfg.pph21_enabled:                                                            # G16-3: off by default
        from .pph21_slip import add_pph21
        add_pph21(slip, line, cfg)
    if nums.get("overtime_no_spl_days"):                                            # G17-E1
        slip.warnings.insert(0, f"Lembur {nums['overtime_no_spl_days']} hari tanpa SPL: tidak dibayar. Catat SPL di "
                                f"Lembur → SPL bila lembur itu memang diperintahkan.")
    if nums.get("spl_over_plan_days"):
        slip.notes.append(f"Lembur {nums['spl_over_plan_days']} hari selesai lebih dari 1 jam setelah rencana di SPL "
                          f"(dibayar sesuai finger).")
    if nums.get("spl_no_consent_days"):
        slip.notes.append(f"Lembur {nums['spl_no_consent_days']} hari dengan SPL yang belum mencatat persetujuan "
                          f"karyawan (UU 27/2026 Pasal 116 ayat 1 huruf a).")
    if nums.get("overtime_open_days"):             # G17-7: late / one tap are facts; only overtime waits for HR
        slip.warnings.insert(0, f"Lembur {nums['overtime_open_days']} hari belum diputuskan HR: belum dibayar "
                                f"(Perlu Tinjau → Lembur).")
    if nums.get("meal_wait_days"):                                                   # G23-1: never silent
        slip.notes.append(f"Uang makan pulang malam {nums['meal_wait_days']} hari tidak dibayar: lembur hari itu "
                          f"tidak disetujui (Pengaturan: uang makan pulang malam hanya jika lembur disetujui).")
    if nums.get("disrupted_days"):                                                   # G17-2: never silent
        slip.warnings.append(f"{nums['disrupted_reason']} ({nums['disrupted_days']} hari): tap yang hilang dimaafkan "
                             f"(tanpa potongan ½ hari atau tidak hadir); terlambat yang tercatat tetap dihitung.")
    if nums.get("holiday_days"):
        slip.warnings.append(f"{nums['holiday_reason']} ({nums['holiday_days']} hari): bukan hari kerja.")
    if nums.get("long_halves"):                                                      # G13-4 / G25-5a2: never silent
        words = "; ".join(nums.get("long_rules") or [])
        slip.warnings.insert(0, f"Aturan perusahaan: {words} ({nums.get('long_days', 0)} hari): dipotong "
                                f"{engine.halves_text(nums['long_halves'])} hari, tanpa denda per menit untuk itu. "
                                f"Maafkan di Siap gajian bila ada alasannya.")
    if nums.get("permit_half_days"):                                                 # G17-4: never silent
        slip.warnings.append(f"Izin ½ hari tanpa upah {nums['permit_half_days']} hari: dipotong ½ hari per hari.")
    if nums.get("half_days"):                                                        # G17-1: never silent
        slip.warnings.insert(0, f"Tap sekali {nums['half_days']} hari: dipotong ½ hari per hari (aturan perusahaan). "
                                f"Maafkan di Perlu Tinjau bila ada alasannya (mis. mati lampu).")
    if nums.get("dl_days"):                                                          # G25-4: a note, not a warning
        slip.notes.append(f"Tugas luar (DL) {nums['dl_days']} hari ({nums.get('dl_task') or '-'}): dihitung hadir "
                          f"seperti hari kerja biasa, tanpa lembur.")
    if nums.get("exempt_days"):                                                      # G12i: never silent
        slip.warnings.insert(0, f"Tidak wajib absen ({nums.get('exempt_reason') or '-'}): {nums['exempt_days']} hari "
                                f"kerja dihitung hadir tanpa tap. Pastikan masih berlaku.")
    if nums.get("reduced_pay_days") and emp.pay_type != Employee.PayType.MONTHLY:     # G14-2
        slip.notes.append(f"Cuti melahirkan bulan ke-5–6 ({nums['reduced_pay_days']} hari): upah "
                          f"{nums.get('reduced_pay_pct', 100)}% tidak dihitung otomatis untuk pekerja harian / borongan.")
    if nums.get("sick_days"):                                     # G14-2: UU 27/2026 Pasal 149 ayat 3, a note only
        from apps.leave.services import long_sick_note
        note = long_sick_note(emp, line.run.period_start, line.run.period_end)
        if note:
            slip.notes.append(note)
    worked_days, absent = nums.get("working_days", 0), nums.get("absent_days", 0)
    if worked_days and absent * 2 >= worked_days:
        slip.warnings.insert(0, f"Tidak hadir {absent} dari {worked_days} hari kerja di periode ini.")
    if slip.net < 0:                                                                 # G17-0: always first
        slip.warnings.insert(0, NEGATIVE_WARNING.format(net=rupiah(slip.net)))

    as_json = lambda lines: [{"code": l.code, "label": l.label, "amount": str(l.amount),
                              "quantity": str(l.quantity) if l.quantity is not None else None, "unit": l.unit}
                             for l in lines]
    line.result = {"earnings": as_json(slip.earnings), "deductions": as_json(slip.deductions),
                   "employer": as_json(slip.employer), "warnings": slip.warnings,
                   "notes": slip.notes,                                         # G18-0: not counted
                   "bpjs_wage": str(slip.bpjs_wage) if slip.bpjs_wage is not None else None}     # G27-2
    line.gross, line.deductions, line.net = slip.gross, slip.total_deductions, slip.net
    line.employer_cost = sum((l.amount for l in slip.employer), Decimal("0"))
    line.warning_count = len(slip.warnings)
    return line


def sync_loans(line, run):
    from .loans import sync_line
    sync_line(line, run)


def _settings(run):
    return PayrollSettings.for_org(run.organization)


def calculate_run(run, now=None, refresh=True):
    """Re-read attendance and leave (unless refresh=False) and recalculate every line. Adds newly hired people."""
    if run.is_locked:
        raise PayrollError("Payroll ini sudah dikunci. Buka kunci dulu untuk menghitung ulang.")
    now = now or timezone.now()
    cfg = _settings(run)
    with transaction.atomic():
        from .production import late_joiners
        employees = list(employees_in_period(run.organization, run.period_start, run.period_end))
        employees += late_joiners(run, cfg)                                               # G48: by calendar month
        existing = {l.employee_id: l for l in run.lines.select_related("employee", "employee__default_shift")}
        for emp in employees:
            if emp.id not in existing:
                existing[emp.id] = _new_line(run, emp)
        ids = list(existing)
        days = _days_by_employee(run.organization, run.period_start, run.period_end, ids) if refresh else {}
        leaves = _leaves_by_employee(run.organization, run.period_start, run.period_end, ids) if refresh else {}
        ctx = night_context(run.organization_id, ids, run.period_start, run.period_end) if refresh else None
        for line in existing.values():
            sync_loans(line, run)                                                     # G13 part 2
            if refresh:
                line.auto = collect_numbers(line.employee, run.period_start, run.period_end, cfg,
                                            days.get(line.employee_id, {}), leaves.get(line.employee_id, {}), now,
                                            ctx=ctx)
            calculate_line(line, cfg)
            line.save()
        run.calculated_at = now
        run.save(update_fields=["calculated_at"])
    return run


def recalculate_line(line, now=None):
    """
    G21-2 (25 Nov 2026): one person's line read again from attendance and leave, as calculate_run does for everyone,
    after HR fixed one of their days (Ringkasan Karyawan). The other lines stay as they are, and so does the run's
    calculated_at (that is "everyone was recalculated at"). HR's corrections and items on the line are kept.
    """
    run = line.run
    if run.is_locked:
        raise PayrollError("Payroll ini sudah dikunci. Buka kunci dulu untuk menghitung ulang.")
    now = now or timezone.now()
    cfg = _settings(run)
    emp = line.employee
    start, end = run.period_start, run.period_end
    with transaction.atomic():
        sync_loans(line, run)
        line.auto = collect_numbers(emp, start, end, cfg,
                                    _days_by_employee(run.organization, start, end, [emp.id]).get(emp.id, {}),
                                    _leaves_by_employee(run.organization, start, end, [emp.id]).get(emp.id, {}), now)
        calculate_line(line, cfg)
        line.save()
    return line


def _new_line(run, emp):
    line = PayRunLine.objects.create(organization=run.organization, run=run, employee=emp)
    previous = (PayRunLine.objects.filter(employee=emp, run__period_start__lt=run.period_start)
                .order_by("-run__period_start").first())
    if previous:
        for item in previous.items.filter(recurring=True):
            PayRunItem.objects.create(organization=run.organization, line=line, kind=item.kind, code=item.code,
                                      label=item.label, amount=item.amount, quantity=item.quantity, unit=item.unit,
                                      rate=item.rate,                                                   # G26-1
                                      recurring=True, note=item.note)
    return line


def create_run(org, year, month, actor, now=None):
    cfg = PayrollSettings.for_org(org)
    start, end = engine.period_for(year, month, cfg.period_start_day)
    if PayRun.objects.filter(organization=org, period_start=start).exists():
        raise PayrollError(f"Payroll {MONTHS[month - 1]} {year} sudah ada.")
    with transaction.atomic():
        run = PayRun.objects.create(organization=org, name=f"Payroll {MONTHS[month - 1]} {year}", period_start=start,
                                    period_end=end, pay_date=engine.pay_date_for(end, cfg.pay_day),
                                    created_by=actor if getattr(actor, "is_authenticated", False) else None)
        record_audit(organization=org, actor=actor, action="payroll.create", target=run,
                     summary=f"{run.name} dibuat ({start:%d-%m-%Y} s/d {end:%d-%m-%Y})")
        calculate_run(run, now)
    return run


def lock_run(run, actor, note=""):
    if run.is_locked:
        raise PayrollError("Payroll ini sudah dikunci.")
    calculate_run(run)                           # lock what the attendance says right now
    minus = [l.employee.full_name for l in run.lines.filter(net__lt=0).select_related("employee")
             .order_by("employee__full_name")]
    if minus:                                    # G17-0: never lock a payslip below zero (the recalculation stays)
        raise PayrollError(f"Payroll belum bisa dikunci: gaji bersih minus untuk {len(minus)} karyawan "
                           f"({', '.join(minus)}). Perbaiki absensi atau potongannya dulu.")
    from .pph21_year import run_masa
    with transaction.atomic():
        run.status, run.locked_by, run.locked_at = PayRun.Status.LOCKED, actor, timezone.now()
        if not (run.masa_year and run.masa_month):                     # G16-5a: what is locked is what is reported
            run.masa_year, run.masa_month, _ = run_masa(run, _settings(run))
        run.save(update_fields=["status", "locked_by", "locked_at", "masa_year", "masa_month"])
        slip_explain.remember(run)                                     # G49a: why every amount is what it is (never stops a lock)
        n = AttendanceDay.objects.filter(organization=run.organization, date__gte=run.period_start,
                                         date__lte=run.period_end,
                                         employee_id__in=run.lines.values("employee_id")).update(is_locked=True)
        record_audit(organization=run.organization, actor=actor, action="payroll.lock", target=run,
                     summary=f"{run.name} dikunci ({n} hari absensi ikut dikunci)", note=note)
    return run


def reopen_run(run, actor, note):
    if not run.is_locked:
        raise PayrollError("Payroll ini belum dikunci.")
    if not (note or "").strip():
        raise PayrollError("Tulis alasan membuka kunci.")
    with transaction.atomic():
        run.status, run.locked_by, run.locked_at = PayRun.Status.DRAFT, None, None
        run.save(update_fields=["status", "locked_by", "locked_at"])
        slip_explain.forget(run)                                                          # G49a: made again at the next lock
        AttendanceDay.objects.filter(organization=run.organization, date__gte=run.period_start,
                                     date__lte=run.period_end,
                                     employee_id__in=run.lines.values("employee_id")).update(is_locked=False)
        record_audit(organization=run.organization, actor=actor, action="payroll.reopen", target=run,
                     summary=f"{run.name} dibuka kembali", note=note)
    return run
