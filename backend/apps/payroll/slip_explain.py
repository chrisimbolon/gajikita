# =============================================================================
# === backend/apps/payroll/slip_explain.py ===
# =============================================================================
"""
G49a (30 Des 2026) — the slip explains itself. Anthony (GMeet): workers ask HR why a deduction, their lembur or their
uang makan is what it is. For every line of a slip this works out, in plain words, where the amount comes from: the
dates, the times, the calculation, and the dates that did NOT count with the reason.

  * It never changes a rupiah. The slip is calculated exactly as before; this only reads.
  * It is made once, when HR locks the payroll (payrun.lock_run), and kept with that slip (SlipExplanation). A rule
    changed next month does not change last month's explanation. Unlocking removes it; locking again makes it again.
  * It must add up. The dates of a line are shown only when their total IS the amount on the slip. If HR typed the
    total himself the line says so (state "by_hand"); if anything else doesn't add up it says to ask HR ("total").
  * A problem here never stops a payroll from being locked: that line or that slip just has no explanation.
  * Only for the worker's own phone (phone_slip_views). HR's free notes, reasons and names are never in it.

  build(line, trace, nums, cfg) -> {"v": 1, "earnings": [part], "deductions": [part], "missing": [part]}
  part = {"code", "label", "amount",      the slip line it belongs to (same order as the slip)
          "state": "ok" | "by_hand" | "total",
          "hint":  "18,5 jam di 4 tanggal"         under the line on the slip ("" = nothing)
          "calc":  "18,5 jam × Rp 12.500"          ("" = nothing)
          "rows":  [{"date", "day": "Kam, 3 Des", "value": "4 jam", "amount": "50000" or None, "text"}]
          "off":   [{"date", "day", "text"}]       dates that did not count, and why
          "rule":  "..."}                          the company's rule in one or two sentences
  "missing": uang makan, lembur or tunjangan kehadiran that is NOT on the slip although the worker may expect it.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from . import engine
from . import piece_rates as P

log = logging.getLogger(__name__)

VERSION = 1
OK, BY_HAND, TOTAL = "ok", "by_hand", "total"
ZERO = Decimal("0")
HALF = Decimal("0.5")
DOW = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")
MON = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
BY_HAND_RULE = "Jumlah ini diisi HR untuk slip ini, jadi tidak ada rincian per tanggal."
TOTAL_RULE = "Rincian per tanggal tidak tersedia untuk jumlah ini. Tanyakan ke HR."
LEFT_LATE = 30                              # minutes past the shift: from here a day without uang makan is worth a word


# ── words ───────────────────────────────────────────────────────────────────────────────────────────────────────
def rp(v):
    return "Rp " + f"{int(engine.rupiah(v)):,}".replace(",", ".")


def num(v):
    """Decimal("18.50") -> "18,5"."""
    return P.quantity_text(Decimal(v).quantize(Decimal("0.01")))


def days_text(v):
    """Decimal("1.5") -> "1½"."""
    return engine._days(Decimal(v))


def short(d):
    return f"{d.day} {MON[d.month - 1]}"


def day_name(d):
    return f"{DOW[d.weekday()]}, {short(d)}"


def clock(dt):
    return timezone.localtime(dt).strftime("%H.%M") if dt else ""


def _up(dt):
    """To the next whole minute: a shift end worked back from a tap with seconds (16:20:15 + 39 minutes = 17.00)."""
    return dt + timedelta(minutes=1) - timedelta(seconds=dt.second, microseconds=dt.microsecond) \
        if dt.second or dt.microsecond else dt


def minutes_text(m):
    """240 -> "4 jam", 210 -> "3,5 jam", 47 -> "47 menit"."""
    m = int(m)
    if m % 30 == 0 and m:
        return f"{num(Decimal(m) / 60)} jam"
    h, r = divmod(m, 60)
    return f"{h} jam {r} menit" if h else f"{r} menit"


def on_dates(rows):
    return f"di {len({r['date'] for r in rows})} tanggal"


# ── one part ────────────────────────────────────────────────────────────────────────────────────────────────────
class Row:
    """One date: `exact` rupiah before rounding (None = no rupiah per date)."""
    def __init__(self, d, value, text, exact=None, qty=None, day=None):
        self.d, self.value, self.text, self.exact, self.qty, self.day = d, value, text, exact, qty, day


def spread(rows):
    """The rows as JSON. Whole rupiah whose sum is exactly the rounded total (Rp 108.333,33 twice = 108.333 + 108.334)."""
    out, total, shown = [], ZERO, ZERO
    for r in rows:
        amount = None
        if r.exact is not None:
            total += r.exact
            amount = engine.rupiah(total) - shown
            shown += amount
        out.append({"date": r.d.isoformat(), "day": r.day or day_name(r.d), "value": r.value,
                    "amount": str(amount) if amount is not None else None, "text": r.text})
    return out, shown


def off_row(d, text):
    return {"date": d.isoformat(), "day": day_name(d), "text": text}


def part(line, state=OK, hint="", calc="", rows=(), off=(), rule=""):
    return {"code": line.get("code", ""), "label": line.get("label", ""), "amount": str(line.get("amount", "0")),
            "state": state, "hint": hint, "calc": calc, "rows": list(rows), "off": list(off), "rule": rule}


def dated(line, rows, *, hint, calc, off=(), rule="", fixed=False):
    """A line made of dates: shown only when the dates add up to the slip."""
    js, total = spread(rows)
    if rows and total == Decimal(str(line["amount"])):
        return part(line, OK, hint(js), calc, js, off, rule)
    return part(line, BY_HAND if fixed else TOTAL, "diisi HR" if fixed else "", rule=BY_HAND_RULE if fixed else TOTAL_RULE)


# ── the person's period, read once ──────────────────────────────────────────────────────────────────────────────
class Slip:
    def __init__(self, line, trace, nums, cfg):
        self.line, self.trace, self.nums, self.cfg = line, trace, nums, cfg
        self.emp, self.run = line.employee, line.run
        self.fix = line.override or {}
        shift = self.emp.default_shift
        self.shift = shift
        self.working_days = shift.working_days if shift else "123456"
        self.rules = cfg.rules(self.working_days)
        self.base = Decimal(self.emp.base_rate or 0)
        self.allowance = Decimal(self.emp.fixed_allowance or 0)
        self.daily = self.emp.pay_type == "daily"

    def past_shift(self, t):
        """Minutes between the end of the shift and the clock-out, or None."""
        from apps.attendance.ringkasan import _minutes_of, _shift_window
        w = _shift_window(self.shift, t["date"]) if t["working"] else None
        out = _minutes_of(t["last_out"], t["date"])
        return out - w["end"] if w and out is not None else None


# ── gaji pokok ──────────────────────────────────────────────────────────────────────────────────────────────────
def base_pay(s, line):
    if not s.daily:
        cut = any(x.get("code") == "unpaid_leave" for x in (s.line.result or {}).get("deductions", []))
        return part(line, hint="sebulan", rule="Gaji pokok satu bulan penuh." + (
            " Hari yang tidak dibayar dipotong terpisah, lihat «Potongan izin tanpa upah»." if cut else ""))
    rows = []
    for t in s.trace:
        if t["status"] == "leave":
            if not t["unpaid_leave"]:
                rows.append(Row(t["date"], "1 hari", f"{t['leave_label'] or 'Cuti'} (dibayar)", s.base))
        elif t["present"]:
            rows.append(Row(t["date"], "1 hari", came(t), s.base))
    return dated(line, rows, hint=lambda js: f"{len(js)} hari", calc=f"{len(rows)} hari × {rp(s.base)}",
                 rule="Dibayar untuk setiap hari masuk dan hari cuti yang dibayar.")


def came(t):
    """"Masuk 07.55, pulang 17.02" with what is known."""
    a, b = clock(t["first_in"]), clock(t["last_out"])
    if a and b:
        return f"Masuk {a}, pulang {b}"
    if a:
        return f"Masuk {a}, tidak ada absen pulang"
    if b:
        return f"Pulang {b}, tidak ada absen masuk"
    away = t.get("exempt_label") or ""                          # HR's own reason for an exemption stays with HR
    return (away if away.startswith("Tugas luar") else "Tidak wajib absen") if away else "Dihitung hadir"


# ── lembur ──────────────────────────────────────────────────────────────────────────────────────────────────────
OT_RULE = "Lembur dibayar bila disetujui."
BLOCKS = {engine.NEAREST_HALF: " Menitnya dibulatkan ke setengah jam terdekat.",
          engine.DOWN_HALF: " Menitnya dibulatkan ke bawah per setengah jam.",
          engine.HALF_DOWN: " Menitnya dibulatkan ke setengah jam terdekat."}


def overtime_when(t, per_day=False):
    """From when to when, only when the taps prove it: the approved minutes are exactly the ones past the shift (or the
    whole stay on a day off). Otherwise the taps and what was approved. per_day: a day off paid per day, not per hour."""
    out, exact = t["last_out"], t["overtime"] == t.get("overtime_proposed")
    if not t["working"]:
        if t["first_in"] and out and (exact or per_day):
            return f"{clock(t['first_in'])} – {clock(out)}, hari libur"
        return f"{came(t)}, hari libur" + ("" if per_day else f", disetujui {minutes_text(t['overtime'])}")
    if out and exact:
        return f"{clock(out - timedelta(minutes=t['overtime']))} – {clock(out)}"
    return f"Pulang {clock(out)}, disetujui {minutes_text(t['overtime'])}" if out else "Lembur yang disetujui"


def overtime_off(s):
    """Dates the worker stayed on (enough to be lembur) that were not paid as lembur, and why."""
    out = []
    for t in s.trace:
        n = t.get("overtime_proposed") or 0
        if t["overtime"]:
            if not engine.round_overtime(t["overtime"], s.rules.overtime_rounding):
                out.append(off_row(t["date"], f"Lembur {minutes_text(t['overtime'])}: terlalu singkat sesudah dibulatkan"))
            continue
        if not n or t["rejected"] or t["status"] == "leave":
            continue
        seen = came(t) if not t["working"] else f"Absen pulang {clock(t['last_out'])}"
        if t.get("spl_incentive"):
            why = "dibayar sebagai insentif, bukan per jam"
        elif t["decision"]:
            why = "tidak disetujui sebagai lembur"
        elif t.get("overtime_no_spl"):
            why = "tidak ada surat perintah lembur (SPL)"
        else:
            why = "tidak ada persetujuan lembur"
        out.append(off_row(t["date"], f"{seen}, {why}"))
    return out


def overtime(s, line):
    fixed = "overtime_hours" in s.fix
    rest_line = line["code"] == "overtime_rest_day"
    flat = s.rules.overtime_mode == engine.FLAT
    rounding = s.rules.overtime_rounding
    if flat:
        rate = Decimal(s.rules.flat_rest_day if rest_line else s.rules.flat_overtime_hour)
    else:
        basis = s.base * {6: 25, 5: 21}[engine.week_pattern(s.working_days)] if s.daily else s.base
        hourly = engine.hourly_rate(basis + s.allowance)
    rows, minutes = [], 0
    for t in s.trace:
        m = engine.round_overtime(t["overtime"] or 0, rounding)
        rest = not t["working"]
        if not m or (flat and rest != rest_line):
            continue
        minutes += m
        if flat and rest:
            value, exact = "1 hari", rate
        elif flat:
            value, exact = minutes_text(m), Decimal(m) / 60 * rate
        else:
            value = minutes_text(m)
            exact = engine.overtime_pay(m, rest, engine.week_pattern(s.working_days), hourly).amount
        rows.append(Row(t["date"], value, overtime_when(t, flat and rest), exact))
    if rest_line:
        calc, hint = f"{len(rows)} hari × {rp(rate)}", lambda js: f"{len(js)} hari"
        rule = "Masuk di hari libur dibayar per hari bila disetujui."
    else:
        text = minutes_text(minutes)
        calc = f"{text} × {rp(rate)}" if flat else f"{text}, dihitung menurut PP 35/2021"
        hint = lambda js: f"{text} {on_dates(js)}"
        rule = OT_RULE + BLOCKS.get(rounding, "") + (
            "" if flat else " Upah per jamnya naik sesuai jam ke berapa dan hari libur atau bukan (PP 35/2021).")
    return dated(line, rows, hint=hint, calc=calc, off=[] if rest_line else overtime_off(s), rule=rule, fixed=fixed)


# ── uang makan dan sarapan ──────────────────────────────────────────────────────────────────────────────────────
PAID_BY = {"supervisor": "Makan sudah ditanggung supervisor (kas kecil)", "customer": "Makan sudah ditanggung customer"}


def meal_after(s):
    return s.cfg.meal_late_after.strftime("%H.%M") if s.cfg.meal_late_after else ""


def meal_rule_of(s):
    return s.trace[0]["meal_rule"] if s.trace else "none"


def meal_rule(s):
    kind = meal_rule_of(s)
    needs = bool(s.cfg.meal_needs_overtime and s.emp.overtime_eligible)
    if kind == "late_out":
        text = f"Pulang {meal_after(s)} atau lebih malam" + (" dan lemburnya disetujui" if needs else "") + " = 1 kali makan."
    elif kind == "overtime_day":
        text = "Setiap hari lembur yang disetujui = 1 kali makan."
    elif kind == "present_day":
        text = "Setiap hari masuk = 1 kali makan."
    else:
        return "Dihitung bila ditentukan HR."
    if s.cfg.meal_midnight_extra and kind != "present_day":
        text += " Pulang 00.00 atau lebih = tambah 1 kali."
    return text


def meal_why(t):
    if t.get("meal_hr") is not None:
        return f"{came(t)}. Ditentukan HR" if t["present"] else "Ditentukan HR"
    out = clock(t["last_out"])
    if t["meal"] > 1:
        return f"Pulang {out}, " + ("tengah malam" if out == "00.00" else "lewat tengah malam")
    if t["meal_rule"] == "present_day":
        return came(t)
    return f"Pulang {out}" if out else "Hari lembur"


def meal_off(s):
    out = []
    for t in s.trace:
        if t["meal"]:
            continue
        d, hr, home = t["date"], t.get("meal_hr"), clock(t["last_out"])
        if hr is not None:
            out.append(off_row(d, (f"Pulang {home}. " if home else "") + PAID_BY.get(hr.paid_by, "Menurut HR sudah ditanggung pihak lain")))
        elif not t["present"] or t["rejected"] or t["status"] in ("leave", "exempt"):
            continue
        elif t.get("meal_wait"):
            out.append(off_row(d, f"Pulang {home}, tetapi tidak ada lembur yang disetujui"))
        elif t["meal_rule"] == "present_day":
            if t["first_in"] is None:
                out.append(off_row(d, "Tidak ada absen masuk"))
        elif t["meal_rule"] == "late_out":
            past = s.past_shift(t)
            if t["last_out"] is None and t["first_in"] is not None:
                out.append(off_row(d, "Tidak ada absen pulang, jadi jam pulangnya tidak diketahui"))
            elif t["last_out"] is not None and (t["overtime"] or t.get("overtime_proposed")
                                                or (past is not None and past >= LEFT_LATE)):
                out.append(off_row(d, f"Pulang {home}, belum sampai {meal_after(s)}"))
    return out


def meal(s, line):
    rate = Decimal(s.cfg.meal_allowance or 0)
    rows = [Row(t["date"], f"{t['meal']}×", meal_why(t), t["meal"] * rate) for t in s.trace if t["meal"]]
    n = sum(t["meal"] for t in s.trace)
    return dated(line, rows, hint=lambda js: f"{n} kali {on_dates(js)}", calc=f"{n} kali × {rp(rate)}", off=meal_off(s),
                 rule=meal_rule(s), fixed="meal_days" in s.fix)


def breakfast(s, line):
    rate, before = Decimal(s.cfg.breakfast_allowance or 0), s.cfg.breakfast_before.strftime("%H.%M")
    rows = [Row(t["date"], "1×", f"Masuk {clock(t['first_in'])}", rate) for t in s.trace if t["breakfast"]]
    return dated(line, rows, hint=lambda js: f"{len(js)} hari", calc=f"{len(rows)} hari × {rp(rate)}",
                 rule=f"Masuk sebelum {before}" + (" di hari lembur" if s.cfg.breakfast_needs_overtime else "")
                      + " = 1 kali sarapan.", fixed="breakfast_days" in s.fix)


# ── terlambat, hari yang tidak dibayar ──────────────────────────────────────────────────────────────────────────
def late(s, line):
    fine, tolerance = Decimal(s.rules.late_fine_per_minute), int(s.rules.late_tolerance_minutes or 0)
    rows, off, minutes = [], [], 0
    for t in s.trace:
        d = t["date"]
        if t["late_raw"]:
            came_in = clock(t["first_in"])
            began = clock(t["first_in"] - timedelta(minutes=t["late_raw"])) if t["first_in"] else ""
            text = f"Masuk {came_in}, mulai kerja {began}"
            n = max(0, int(t["late"] or 0) - tolerance)
            if n:
                minutes += n
                rows.append(Row(d, f"{n} menit", text + (f" ({t['late']} menit, toleransi {tolerance} menit)" if tolerance else ""),
                                n * fine))
            elif t["forgiven"]:
                off.append(off_row(d, f"{text}: dimaafkan"))
            elif t["late_half"]:
                off.append(off_row(d, f"{text}: tidak didenda per menit, tetapi dipotong {_halves(t['late_halves'])} hari"))
            elif t.get("late_permit_ok"):
                off.append(off_row(d, f"{text}: izin terlambat disetujui"))
            elif t["late_tag"] and t["late"]:
                off.append(off_row(d, f"{text}: masih dalam toleransi {tolerance} menit"))
        if t["early_raw"]:
            text = f"Pulang {clock(t['last_out'])}, selesai kerja " \
                   f"{clock(_up(t['last_out'] + timedelta(minutes=t['early_raw'])))}" if t["last_out"] else "Pulang cepat"
            n = max(0, int(t["early"] or 0))
            if n:
                minutes += n
                rows.append(Row(d, f"{n} menit", text, n * fine))
            elif t["forgiven"]:
                off.append(off_row(d, f"{text}: dimaafkan"))
            elif t["early_half"]:
                off.append(off_row(d, f"{text}: tidak didenda per menit, tetapi dipotong {_halves(t['early_halves'])} hari"))
    return dated(line, rows, hint=lambda js: f"{minutes} menit {on_dates(js)}", calc=f"{minutes} menit × {rp(fine)}", off=off,
                 rule=f"Terlambat dan pulang cepat dipotong {rp(fine)} per menit.", fixed="late_minutes" in s.fix)


def _halves(n):
    return engine.halves_text(int(n or 1))


def outside(s):
    """Dates before joining and after leaving, as one row each."""
    out, a, b = [], s.run.period_start, s.run.period_end
    join, end = s.emp.join_date, s.emp.end_date
    if join and join > a:
        out.append((a, min(b, join - timedelta(days=1)), f"Belum bekerja (mulai {short(join)})"))
    if end and end < b:
        out.append((max(a, end + timedelta(days=1)), b, f"Sudah tidak bekerja (terakhir {short(end)})"))
    return out


def unpaid(s, line):
    per_day = engine.daily_rate(s.base, s.rules.daily_divisor)
    rows = []

    def add(d, n, text, day=None):
        n = Decimal(n)
        rows.append(Row(d, f"{days_text(n)} hari", text, n * per_day, n, day))

    for a, b, text in outside(s):
        add(a, (b - a).days + 1, text, day_name(a) if a == b else f"{short(a)} – {short(b)}")
    for t in s.trace:
        d = t["date"]
        if t["unpaid_leave"]:
            add(d, 1, t["leave_label"] or "Izin tanpa upah")
        elif t["absent"]:
            add(d, 1, "Hari itu tidak dihitung masuk (ditolak)" if t["rejected"] else "Tidak ada absen dan tidak ada izin tercatat")
        if t["one_tap"]:
            add(d, HALF, came(t))
        if t["permit"]:
            add(d, HALF, "Izin ½ hari tanpa upah")
        if t["late_halves"]:
            add(d, HALF * t["late_halves"], f"Masuk {clock(t['first_in'])} ({t['late_rule'] or 'terlambat lama'})")
        if t["early_halves"]:
            add(d, HALF * t["early_halves"], f"Pulang {clock(t['last_out'])} ({t['early_rule'] or 'pulang cepat'})")
    rows.sort(key=lambda r: r.d)
    n = sum((r.qty for r in rows), ZERO)
    once = " Hanya satu kali absen dalam sehari = ½ hari." if s.cfg.single_tap_half_day else ""
    return dated(line, rows, hint=lambda js: f"{days_text(n)} hari", calc=f"{days_text(n)} hari × {rp(per_day)}",
                 rule=f"Satu hari = gaji pokok ÷ {num(s.rules.daily_divisor)}.{once}", fixed="unpaid_days" in s.fix)


def maternity(s, line):
    q = line.get("quantity")
    return part(line, hint=f"{days_text(q)} hari" if q else "", rule="Upah cuti melahirkan mulai bulan ke-5 dibayar sebagian.")


# ── iuran dan pajak ─────────────────────────────────────────────────────────────────────────────────────────────
def percent(rate):
    return f"{num(Decimal(rate) * 100)}%"


def share_of_wage(s, line, wage, rate, rule):
    if wage and engine.rupiah(wage * rate) == Decimal(str(line["amount"])):
        text = f"{percent(rate)} × {rp(wage)}"
        return part(line, hint=text, calc=text, rule=rule)
    return part(line, rule=rule)


def bpjs_wage(s):
    return Decimal(str((s.line.result or {}).get("bpjs_wage") or 0))


def jht(s, line):
    return share_of_wage(s, line, bpjs_wage(s), Decimal(s.rules.jht_employee),
                         "Tabungan Jaminan Hari Tua atas nama Anda di BPJS Ketenagakerjaan. "
                         f"Perusahaan menambah {percent(s.rules.jht_company)}.")


def jp(s, line):
    cap = Decimal(s.rules.jp_wage_cap or 0)
    wage = min(bpjs_wage(s), cap) if cap > 0 else bpjs_wage(s)
    return share_of_wage(s, line, wage, Decimal(s.rules.jp_employee),
                         f"Iuran Jaminan Pensiun Anda di BPJS Ketenagakerjaan. Perusahaan menambah {percent(s.rules.jp_company)}.")


def tax(s, line):
    from . import pph21
    code, label = line["code"], line["label"]
    if code == "pph21_allowance":
        return part(line, hint="ditanggung perusahaan", rule="Perusahaan membayar PPh 21 Anda: ditambahkan di sini, lalu "
                                                            "dipotong dalam jumlah yang sama.")
    if code == "pph21_refund" or "setahun" in label:
        year = next((n for n in (s.line.result or {}).get("notes", []) if n.startswith("PPh 21 setahun")), "")
        return part(line, hint="hitungan setahun", rule="Di masa pajak terakhir, pajak setahun dihitung ulang lalu dikurangi "
                                                        "yang sudah dipotong." + (f" {year}" if year else ""))
    plain = "Pajak penghasilan karyawan, disetor perusahaan ke negara."
    by_company = pph21.tax_mode(s.emp) == pph21.GROSS_UP
    m = pph21.monthly_for_slip(s.line.result, s.emp.ptkp_status, by_company=by_company,
                               late_reduces=s.cfg.pph21_late_reduces_bruto,
                               company_jht_in_bruto=s.cfg.pph21_company_jht_in_bruto,
                               company_jp_in_bruto=s.cfg.pph21_company_jp_in_bruto, on=s.run.pay_date or s.run.period_end)
    if m.tax != Decimal(str(line["amount"])):
        return part(line, rule=plain)
    text = f"{percent(m.rate)} × {rp(m.bruto)}"
    return part(line, hint=f"tarif {percent(m.rate)}", calc=text, rule=f"{plain} Tarif bulanan (TER) untuk status "
                f"{s.emp.ptkp_status}, dikalikan penghasilan bruto termasuk iuran JKK dan JKM dari perusahaan.")


def fixed_allowance(s, line):
    return part(line, hint="tetap tiap bulan", rule="Tunjangan tetap setiap bulan.")


def bonus(s, line):
    return part(line, hint="penuh", rule="Dibayar penuh bila tidak terlambat, tidak sakit dan tidak ada hari yang tidak dibayar.")


# ── produksi (tarif per satuan) ─────────────────────────────────────────────────────────────────────────────────
def production(s, line, rate, rates):
    """Per date, with the payroll's own functions (day_value, worked_on, workday)."""
    from . import production as prod
    from .models import ProductionDayFix, ProductionEntry
    a, b = rate.span(s.run.period_start, s.run.period_end)
    codes = list(rate.from_codes) if rate.counted else [rate.code]
    entries = list(ProductionEntry.objects.filter(organization_id=s.run.organization_id, employee=s.emp, code__in=codes,
                                                  date__gte=a, date__lte=b).order_by("date", "created_at"))
    fixes = {(f.code, f.date): f.value for f in ProductionDayFix.objects.filter(
        organization_id=s.run.organization_id, employee=s.emp, code__in=codes + [rate.code], date__gte=a, date__lte=b)}
    by_day = {}
    for e in entries:
        by_day.setdefault(e.date, []).append(e)
    when = f" Dihitung untuk pekerjaan {short(a)} – {short(b)}." if rate.calendar else ""
    if rate.shared:
        return shared(s, line, rate, by_day, a, b, when)
    per, rows, off = rate.rate_for(s.emp.pk), [], []
    for d in sorted(set(by_day) | {d for (c, d) in fixes if c == rate.code and rate.counted}):
        es, fix = by_day.get(d, []), fixes.get((rate.code, d))
        if rate.counted:
            sums = {c: sum((e.quantity for e in es if e.code == c), ZERO) for c in codes}
            worked = any(n and prod.day_value(rates[c], n, fixes.get((c, d))) > 0 for c, n in sums.items())
            v = fix if fix is not None else (rate.workday(sum(sums.values(), ZERO)) if worked else ZERO)
            text = ", ".join(f"{rates[c].label} {num(n)} {rates[c].entry_unit}" for c, n in sums.items() if n) or "Ditentukan HR"
        else:
            n = sum((e.quantity for e in es), ZERO)
            v = prod.day_value(rate, n, fix)
            text = entry_text(es, f"{num(n)} {rate.entry_unit}" if rate.per_day else "")
        if fix is not None and text != "Ditentukan HR":
            text += " (ditentukan HR)"
        if v > 0:
            rows.append(Row(d, f"{num(v)} {rate.unit}", text, v * per, v))
        else:
            off.append(off_row(d, f"{text}: tidak dihitung"))
    n = sum((r.qty for r in rows), ZERO)
    rule = "Jumlahnya dari catatan produksi."
    if rate.per_day:
        rule = f"Aturan: {rate.per_day.words(rate.unit)}."
    elif rate.counted:
        rule = "Setiap hari kerja = 1 kali." + (f" Lebih dari {num(rate.extra_over)} "
               f"{rates[codes[0]].entry_unit if codes and codes[0] in rates else 'jam'} sehari = 2 kali." if rate.extra_over is not None else "")
    return dated(line, rows, hint=lambda js: f"{num(n)} {rate.unit} {on_dates(js)}", calc=f"{num(n)} {rate.unit} × {rp(per)}",
                 off=off, rule=rule + when)


def entry_text(entries, lead=""):
    """"2 trip · BP 8912 · No. 120, 121" (the operator's own notes are not shown)."""
    tools = list(dict.fromkeys(e.tool for e in entries if e.tool))
    refs = list(dict.fromkeys(e.ref for e in entries if e.ref))
    more = f" dan {len(refs) - 4} lagi" if len(refs) > 4 else ""
    return " · ".join(x for x in (lead, ", ".join(tools), f"No. {', '.join(refs[:4])}{more}" if refs else "") if x)


def shared(s, line, rate, by_day, a, b, when):
    """Bagi hasil: the sum is over the whole period, so the dates show the trips and the calculation the rupiah.
    Chris, 30 Des: the company's ongkos and solar are not shown, only the net that is on the slip already."""
    from .production import share_totals
    x = share_totals(s.run.organization_id, {rate.code: rate}, [s.emp.pk], a, b).get((str(s.emp.pk), rate.code))
    if x is None or x.amount != Decimal(str(line["amount"])):
        return part(line, TOTAL, rule=TOTAL_RULE)
    names, rows = dict(rate.route_list()), []
    for d in sorted(by_day):
        per = {}
        for e in by_day[d]:
            per[e.route] = per.get(e.route, ZERO) + e.quantity
        rows.append(Row(d, f"{num(sum(per.values(), ZERO))} {rate.unit}",
                        ", ".join(f"{names.get(r, r) or 'Tanpa rute'} {num(n)}×" for r, n in per.items())))
    return part(line, OK, f"{num(x.trips)} {rate.unit}", f"{num(rate.share)}% × {rp(x.net)}",
                spread(rows)[0], rule="Bagian Anda dari ongkos sesudah dikurangi solar." + when)


# ── item dan pinjaman ───────────────────────────────────────────────────────────────────────────────────────────
def loan(s, line, item):
    from .loans import balance_before
    from .models import KasbonRequest
    x, amount = item.loan, item.amount
    left = max(ZERO, balance_before(x, s.run) - amount)
    asked = KasbonRequest.objects.filter(loan=x).first()
    paid = f"Dicairkan {short(asked.paid_on)}. " if asked is not None and asked.paid_on else ""
    if x.is_kasbon:
        text = f"{paid}Kasbon dipotong dari gaji bulan ini."
        hint = f"dicairkan {short(asked.paid_on)}" if paid else "dipotong sekali"
    else:
        text = f"{paid}Cicilan per bulan {rp(x.installment)}." + (f" Bulan ini {rp(amount)}." if amount != x.installment else "")
        hint = "cicilan"
    return part(line, hint=hint, rule=f"{text} " + (f"Sisa sesudah potongan ini {rp(left)}." if left else "Sesudah potongan ini lunas."))


def item_part(s, line, item):
    if item is None:
        return part(line, TOTAL, rule=TOTAL_RULE)
    if item.loan_id:
        return loan(s, line, item)
    calc = ""
    if item.quantity and item.rate and P.amount(item.quantity, item.rate) == engine.rupiah(item.amount):
        calc = f"{num(item.quantity)} {item.unit} × {rp(item.rate)}".replace("  ", " ")
    hint = f"{num(item.quantity)} {item.unit}".strip() if item.quantity else ("tetap tiap bulan" if item.recurring else "")
    return part(line, OK if calc or item.recurring else BY_HAND, hint, calc,
                rule="Jumlah tetap setiap bulan." if item.recurring and not calc else ("" if calc else BY_HAND_RULE))


# ── the whole slip ──────────────────────────────────────────────────────────────────────────────────────────────
PARTS = {"base": base_pay, "fixed_allowance": fixed_allowance, "overtime": overtime, "overtime_rest_day": overtime,
         "meal": meal, "breakfast": breakfast, "attendance_bonus": bonus, "late": late, "unpaid_leave": unpaid,
         "maternity_cut": maternity, "jht_employee": jht, "jp_employee": jp, "pph21": tax, "pph21_allowance": tax,
         "pph21_refund": tax}


def missing(s):
    """What the worker may look for and not find on the slip: no uang makan or lembur at all, or a lost bonus."""
    have = {x.get("code") for x in (s.line.result or {}).get("earnings", [])}
    out = []

    def add(code, label, off, rule):
        out.append(part({"code": code, "label": label, "amount": "0"}, OK, "tidak ada bulan ini", "", (), off, rule))

    if "overtime" not in have and "overtime_hours" not in s.fix and s.emp.overtime_eligible and s.emp.pay_type != "piece":
        off = overtime_off(s)
        if off:
            add("overtime", "Lembur", off, OT_RULE)
    if "meal" not in have and "meal_days" not in s.fix:
        off = meal_off(s)
        if off:
            add("meal", "Uang makan", off, meal_rule(s))
    if Decimal(s.emp.attendance_bonus or 0) > 0 and "attendance_bonus" not in have:
        pick = lambda k: Decimal(str(s.fix[k] if s.fix.get(k) not in (None, "") else s.nums.get(k) or 0))
        why = engine.attendance_lost(pick("late_minutes"), pick("sick_days"), pick("unpaid_days"), pick("long_leave_days"))
        if why:
            add("attendance_bonus", "Tunjangan kehadiran", [], f"Tidak dibayar bulan ini karena {', '.join(why)}.")
    return out


def build(line, trace, nums, cfg):
    """One slip's explanation. A line that cannot be explained says to ask HR; it never guesses."""
    from .production import made_rates
    s = Slip(line, trace, nums, cfg)
    rates = made_rates(cfg)
    items = list(line.items.select_related("loan"))
    used, out = set(), {"v": VERSION}
    for kind, key in (("earning", "earnings"), ("deduction", "deductions")):
        parts = []
        for x in (line.result or {}).get(key, []):
            item = next((i for i in items if i.pk not in used and i.kind == kind and i.code == x["code"] and i.label == x["label"]
                         and engine.rupiah(i.amount) == Decimal(str(x["amount"]))), None)
            try:
                with transaction.atomic():
                    if kind == "earning" and x["code"] in rates:
                        parts.append(production(s, x, rates[x["code"]], rates))
                    elif item is not None:                      # HR's own item, whatever its code says
                        used.add(item.pk)
                        parts.append(item_part(s, x, item))
                    else:
                        parts.append(PARTS.get(x["code"], lambda s, x: item_part(s, x, None))(s, x))
            except Exception:
                log.exception("slip explanation: line %s, %s", line.pk, x.get("code"))
                parts.append(part(x, TOTAL, rule=TOTAL_RULE))
        out[key] = parts
    try:
        out["missing"] = missing(s)
    except Exception:
        log.exception("slip explanation: line %s, missing", line.pk)
        out["missing"] = []
    return out


# ── making, keeping, reading ────────────────────────────────────────────────────────────────────────────────────
def remember(run, now=None):
    """Called while a payroll is being locked, right after it was calculated: the explanation of every slip.
    Nothing here may stop the lock: every slip in its own savepoint, a problem is logged and that slip has none.
    -> how many slips were explained."""
    from apps.attendance.late_permit import approved_map
    from apps.attendance.review import night_context
    from .models import PayrollSettings, SlipExplanation
    from .payrun import _days_by_employee, _leaves_by_employee, collect_numbers
    n = 0
    try:
        with transaction.atomic():
            forget(run)
            cfg = PayrollSettings.for_org(run.organization)
            now = now or run.calculated_at or timezone.now()
            lines = list(run.lines.select_related("employee", "employee__default_shift", "run", "run__organization"))
            ids, a, b = [x.employee_id for x in lines], run.period_start, run.period_end
            days, leaves = (f(run.organization, a, b, ids) for f in (_days_by_employee, _leaves_by_employee))
            ctx = night_context(run.organization_id, ids, a, b)
            permits = approved_map(run.organization_id, a, b)
    except Exception:
        log.exception("slip explanation: payroll %s", run.pk)
        return 0
    for line in lines:
        try:
            with transaction.atomic():
                trace = []
                nums = collect_numbers(line.employee, a, b, cfg, days.get(line.employee_id, {}), leaves.get(line.employee_id, {}),
                                       now, ctx=ctx, trace=trace, permits=permits)
                SlipExplanation.objects.create(line=line, data=build(line, trace, nums, cfg))
                n += 1
        except Exception:
            log.exception("slip explanation: line %s", line.pk)
    return n


def forget(run):
    from .models import SlipExplanation
    SlipExplanation.objects.filter(line__run=run).delete()


def read(line):
    """The kept explanation, or None (a payroll locked before G49a, or one that is not exactly about this slip)."""
    from .models import SlipExplanation
    x = SlipExplanation.objects.filter(line=line).first()
    if x is None or x.data.get("v") != VERSION:
        return None
    same = lambda key: [(p["code"], p["label"], Decimal(p["amount"])) for p in x.data.get(key, [])] == \
        [(r.get("code"), r.get("label"), Decimal(str(r.get("amount")))) for r in (line.result or {}).get(key, [])]
    if not (same("earnings") and same("deductions")):
        return None
    return {k: x.data.get(k, []) for k in ("earnings", "deductions", "missing")}
