# =============================================================================
# === backend/apps/payroll/kasbon_rules.py ===
# =============================================================================
"""
G29-1 (9 Des 2026) — the rules of pengajuan kasbon dari HP. Pure Python (no database): kasbon.py does the rest.

Anthony (WA 9 Des): "Boleh" to kasbon asked on the phone, with a switch HR can turn ON / OFF. Everything he has not
answered yet is a company setting with a safe default, so his answers later are settings, not code:

    PayrollSettings.kasbon_requests = {
        "enabled":     false,          # the switch; OFF = the phone page says "belum dibuka", HR sees nothing new
        "approver":    "hr",           # "hr" = HR decides; "atasan_hr" = the atasan first (on his phone), then HR
        "limit":       null,           # {"kind": "rp", "value": "500000"} or {"kind": "pct", "value": "50"} of gaji
                                       #   pokok sebulan, for the KASBON taken in one pay month; null = no limit
        "cutoff_day":  null,           # cashed out after this day of the period's last month -> next month's pay
        "installment": false,          # may a worker ask for a cicilan (paid back over months) on the phone?
        "max_months":  12,             # the longest cicilan he may ask for
        "ask_until_day": null,         # G37-K: he may ask on his phone until this day of each period; null = any day
    }

G29-4 (10 Des 2026, Anthony: "kasbon kecil itu 500k ... kasbon besar untuk permintaan dan approval khusus";
"finance yg approve angka pastinya"):
    "above_limit": "special"   # over the limit he may still ask; HR / finance see "perlu persetujuan khusus"
                               #   ("block" = he cannot send it, the G29-1 behaviour)
    and HR / finance approve the exact amount (at most what was asked): only that is handed over and deducted.

A request moves:  atasan -> hr -> approved -> paid      (or rejected / cancelled on the way)
    atasan     waits for his atasan (approver "atasan_hr" and he has one)
    hr         waits for HR
    approved   HR said yes; the money is not handed over yet: nothing is deducted
    paid       HR handed the money over ("Dicairkan"): an EmployeeLoan exists and payroll deducts it
    rejected   the atasan or HR said no (with the reason, shown on his phone)
    cancelled  he took it back while it was waiting
The worker only ever sees his own kasbon (amount, status, the month it is deducted): never his pay.

G37-K (21 Des 2026, Anthony: "karyawan ajukan pinjaman maximal tgl 10 ... cair tgl 15"; "bisa tmbhkn max
pngajuan tgl 10 per periodenya, lbih dari itu, hanya hr yg bisa input"):
    "ask_until_day": 10        # the phone takes requests from the period's first day until the 10th that falls in it;
                               #   after that the phone is closed until the next period starts. HR can still record a
                               #   loan any day (Pinjaman baru). Not the same as cutoff_day (which pay month deducts).
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation

KASBON, CICILAN = "kasbon", "cicilan"
KIND_TEXT = {KASBON: "Kasbon", CICILAN: "Pinjaman cicilan"}
ATASAN, HR, APPROVED, PAID, REJECTED, CANCELLED = "atasan", "hr", "approved", "paid", "rejected", "cancelled"
STATUS_TEXT = {ATASAN: "Menunggu atasan", HR: "Menunggu HR", APPROVED: "Disetujui, belum dicairkan",
               PAID: "Dicairkan", REJECTED: "Ditolak", CANCELLED: "Dibatalkan"}
OPEN = (ATASAN, HR, APPROVED)                    # not decided for good yet
WAITING = (ATASAN, HR)                           # he may still take it back
APPROVER_HR, APPROVER_ATASAN_HR = "hr", "atasan_hr"
ABOVE_SPECIAL, ABOVE_BLOCK = "special", "block"     # G29-4: over the limit = may ask, special approval / cannot ask
TUNAI, TRANSFER = "tunai", "transfer"
VIA_TEXT = {TUNAI: "tunai", TRANSFER: "transfer"}

MIN_AMOUNT = Decimal("10000")
MAX_AMOUNT = Decimal("999999999")
DEFAULT_MAX_MONTHS = 12
DAILY_DAYS = 25                                   # a daily worker's month for a "% of gaji pokok" limit

DISABLED = "Pengajuan kasbon dari HP belum dibuka perusahaan. Hubungi HR."
ASK_UNTIL_BAD = "Batas pengajuan dari HP: isi tanggal 1 sampai 31, atau kosongkan."              # G37-K


class KasbonRuleError(ValueError):
    """A settings value HR cannot save; the message is what HR sees."""


@dataclass(frozen=True)
class Rules:
    enabled: bool = False
    approver: str = APPROVER_HR
    limit_kind: str = ""                         # "", "rp", "pct"
    limit_value: Decimal = None
    cutoff_day: int = None
    installment: bool = False
    max_months: int = DEFAULT_MAX_MONTHS
    above_limit: str = ABOVE_SPECIAL               # G29-4 (Anthony: "kasbon besar untuk approval khusus")
    ask_until_day: int = None                      # G37-K: the last day of each period he may ask on his phone

    def as_json(self):
        return {"enabled": self.enabled, "approver": self.approver,
                "limit": ({"kind": self.limit_kind, "value": str(self.limit_value)} if self.limit_kind else None),
                "cutoff_day": self.cutoff_day, "installment": self.installment, "max_months": self.max_months,
                "above_limit": self.above_limit, "ask_until_day": self.ask_until_day}


def _bool(v, what):
    if isinstance(v, bool):
        return v
    raise KasbonRuleError(f"{what}: pilih ya atau tidak.")


def _int(v):
    if isinstance(v, bool):
        raise ValueError
    if isinstance(v, str):
        v = v.strip()
    return int(v)


def parse(raw):
    """The settings as saved -> Rules. Empty -> the defaults (switched OFF). Raises KasbonRuleError."""
    if raw in (None, "", {}):
        return Rules()
    if not isinstance(raw, dict):
        raise KasbonRuleError("Format pengaturan kasbon tidak dikenal.")
    enabled = _bool(raw.get("enabled", False), "Pengajuan kasbon dari HP")
    approver = raw.get("approver") or APPROVER_HR
    if approver not in (APPROVER_HR, APPROVER_ATASAN_HR):
        raise KasbonRuleError("Pilih siapa yang menyetujui: HR saja, atau atasan dulu lalu HR.")
    kind, value = "", None
    limit = raw.get("limit")
    if limit not in (None, "", {}):
        if not isinstance(limit, dict) or limit.get("kind") not in ("rp", "pct"):
            raise KasbonRuleError("Batas kasbon: pilih rupiah atau persen dari gaji pokok.")
        kind = limit["kind"]
        try:
            value = Decimal(str(limit.get("value")).strip())
        except (InvalidOperation, TypeError):
            raise KasbonRuleError("Batas kasbon: isi angkanya.")
        if not value.is_finite() or value != value.to_integral_value():
            raise KasbonRuleError("Batas kasbon: isi angka bulat.")
        if kind == "pct" and not 1 <= value <= 100:
            raise KasbonRuleError("Batas kasbon: isi 1 sampai 100 persen.")
        if kind == "rp" and not MIN_AMOUNT <= value <= MAX_AMOUNT:
            raise KasbonRuleError("Batas kasbon: paling sedikit Rp 10.000.")
        value = value.quantize(Decimal("1"))
    cutoff = raw.get("cutoff_day")
    if cutoff in (None, ""):
        cutoff = None
    else:
        try:
            cutoff = _int(cutoff)
        except (TypeError, ValueError):
            raise KasbonRuleError("Tanggal batas: isi 1 sampai 31, atau kosongkan.")
        if not 1 <= cutoff <= 31:
            raise KasbonRuleError("Tanggal batas: isi 1 sampai 31, atau kosongkan.")
    installment = _bool(raw.get("installment", False), "Pinjaman cicilan dari HP")
    try:
        max_months = _int(raw.get("max_months", DEFAULT_MAX_MONTHS) or DEFAULT_MAX_MONTHS)
    except (TypeError, ValueError):
        raise KasbonRuleError("Lama cicilan paling lama: isi 2 sampai 36 bulan.")
    if not 2 <= max_months <= 36:
        raise KasbonRuleError("Lama cicilan paling lama: isi 2 sampai 36 bulan.")
    above = raw.get("above_limit") or ABOVE_SPECIAL                                    # G29-4
    if above not in (ABOVE_SPECIAL, ABOVE_BLOCK):
        raise KasbonRuleError("Di atas batas: pilih boleh diajukan (persetujuan khusus) atau tidak bisa diajukan.")
    until = raw.get("ask_until_day")                                                   # G37-K
    if until in (None, ""):
        until = None
    else:
        try:
            until = _int(until)
        except (TypeError, ValueError):
            raise KasbonRuleError(ASK_UNTIL_BAD)
        if not 1 <= until <= 31:
            raise KasbonRuleError(ASK_UNTIL_BAD)
    return Rules(enabled, approver, kind, value, cutoff, installment, max_months, above, until)


def parse_or_off(raw):
    """For reading screens: a broken value never breaks a page, it just means OFF."""
    try:
        return parse(raw)
    except KasbonRuleError:
        return Rules()


# ── money ───────────────────────────────────────────────────────────────────────────────────────────────────────
def amount_of(raw):
    """"500.000" / "500000" / 500000 -> Decimal("500000"); anything else (or not whole rupiah) -> None."""
    if isinstance(raw, bool) or raw in (None, ""):
        return None
    try:
        if isinstance(raw, str):
            text = raw.strip().replace("Rp", "").replace(" ", "")
            if "," in text:
                text = text.split(",")[0] if set(text.split(",")[1]) <= {"0"} else "x"
            v = Decimal(text.replace(".", ""))
        else:
            v = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not v.is_finite() or v != v.to_integral_value() or v <= 0:
        return None
    return v.quantize(Decimal("1"))


def monthly_base(pay_type, base_rate):
    """Gaji pokok sebulan for a "%" limit: monthly = the rate; daily = 25 days; per pekerjaan = unknown (None)."""
    base = Decimal(base_rate or 0)
    if base <= 0:
        return None
    if pay_type == "monthly":
        return base
    if pay_type == "daily":
        return base * DAILY_DAYS
    return None


def limit_for(rules, base):
    """The most KASBON one person may take in one pay month, or None (no limit / not knowable)."""
    if rules.limit_kind == "rp":
        return rules.limit_value
    if rules.limit_kind == "pct" and base:
        return (base * rules.limit_value / 100 / 1000).to_integral_value(rounding=ROUND_FLOOR) * 1000   # whole Rp 1.000
    return None


def installment_for(amount, months):
    """Per month, rounded UP to Rp 1.000 so it is paid off within `months` (the last month takes the rest)."""
    amount = Decimal(amount)
    if months <= 1:
        return amount
    per = (amount / months / 1000).to_integral_value(rounding=ROUND_CEILING) * 1000
    return min(per, amount)


def rp(v):
    return "Rp " + f"{int(v):,}".replace(",", ".")


# ── months ──────────────────────────────────────────────────────────────────────────────────────────────────────
_MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
           "November", "Desember"]


def month_text(d):
    return f"{_MONTHS[d.month - 1]} {d.year}"


def add_months(d, n):
    k = d.year * 12 + d.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


def _clamp(y, m, day):
    return date(y, m, min(day, monthrange(y, m)[1]))


def period_end_of(d, start_day):
    """The last day of the payroll period holding d (start day 26: 20 Nov -> 25 Nov; 26 Nov -> 25 Des)."""
    if start_day <= 1:
        return _clamp(d.year, d.month, 31)
    y, m = (d.year, d.month)
    if d.day >= start_day:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return _clamp(y, m, start_day) - timedelta(days=1)


def pay_month(d, start_day, cutoff_day=None):
    """
    The pay month (1st of the month, like EmployeeLoan.start_month) whose payroll deducts money handed over on d:
    the period holding d; after the cut-off day of that period's last month -> the next month.
    Start day 26, cut-off 20: 12 Nov -> November; 21 Nov -> Desember; 28 Okt -> November.
    """
    end = period_end_of(d, start_day)
    month = date(end.year, end.month, 1)
    if cutoff_day:
        cut = min(_clamp(end.year, end.month, cutoff_day), end)
        if d > cut:
            month = add_months(month, 1)
    return month


def period_of(d, start_day):
    """G37-K: (first day, last day) of the payroll period holding d. Start day 26: 21 Des -> 26 Nov - 25 Des;
    26 Des -> 26 Des - 25 Jan. Start day 1: the calendar month. Same sums as engine.period_for."""
    end = period_end_of(d, start_day)
    if start_day <= 1:
        return date(end.year, end.month, 1), end
    prev = add_months(date(end.year, end.month, 1), -1)
    return _clamp(prev.year, prev.month, start_day), end


def _short(d):
    return f"{d.day} {_MONTHS[d.month - 1][:3]}"


def ask_until(d, start_day, until_day):
    """G37-K: the last day he may ask in the period holding d: the first day numbered `until_day` from the period's
    first day (never after its last day), or None (no limit). Start 26, until 10: 21 Des -> 10 Des; 26 Des -> 10 Jan.
    Start 26, until 28: 27 Nov -> 28 Nov. Start 1, until 10: 5 Des -> 10 Des. Until 31 in a short month -> its last day."""
    if not until_day:
        return None
    start, end = period_of(d, start_day)
    if until_day >= start.day:                                # still in the month the period starts in
        cand = _clamp(start.year, start.month, until_day)
    else:
        cand = _clamp(end.year, end.month, until_day)
    return min(cand, end)


def ask_window(today, start_day, until_day):
    """G37-K: what the phone shows. {"until", "until_text", "closed", "reopens", "reopens_text", "next_until_text"}."""
    until = ask_until(today, start_day, until_day)
    if until is None:
        return {"until": None, "until_text": None, "closed": False, "reopens": None, "reopens_text": None,
                "next_until_text": None}
    _, end = period_of(today, start_day)
    reopens = end + timedelta(days=1)
    return {"until": until.isoformat(), "until_text": _short(until), "closed": today > until,
            "reopens": reopens.isoformat(), "reopens_text": _short(reopens),
            "next_until_text": _short(ask_until(reopens, start_day, until_day))}


def deadline_problem(rules, today, start_day):
    """G37-K: why the phone cannot take a request today (the period's asking days are over), or None."""
    w = ask_window(today, start_day, rules.ask_until_day)
    if not w["closed"]:
        return None
    return (f"Batas pengajuan periode ini sudah lewat (tanggal {rules.ask_until_day}). "
            f"Bisa ajukan lagi mulai {w['reopens_text']}. Perlu cepat? Hubungi HR.")


# ── what may happen ─────────────────────────────────────────────────────────────────────────────────────────────
def first_status(rules, has_atasan):
    return ATASAN if rules.approver == APPROVER_ATASAN_HR and has_atasan else HR


def ask_problem(rules, kind, amount, months, reason, used, limit):
    """Why the worker cannot send this request, or None. `used` = kasbon already taken / asked for that month."""
    if not rules.enabled:
        return DISABLED
    if kind not in (KASBON, CICILAN):
        return "Pilih kasbon atau pinjaman cicilan."
    if kind == CICILAN and not rules.installment:
        return "Pinjaman cicilan diajukan lewat HR, tidak lewat HP."
    if amount is None or amount < MIN_AMOUNT:
        return "Isi jumlahnya (angka bulat), paling sedikit Rp 10.000."
    if amount > MAX_AMOUNT:
        return "Jumlahnya terlalu besar."
    if kind == CICILAN:
        if not isinstance(months, int) or isinstance(months, bool) or not 2 <= months <= rules.max_months:
            return f"Pilih lama cicilan 2 sampai {rules.max_months} bulan."
        if len((reason or "").strip()) < 3:
            return "Tulis untuk keperluan apa pinjamannya."
    if over_limit(kind, amount, used, limit) and rules.above_limit == ABOVE_BLOCK:       # G29-4: special = may ask
        left = max(Decimal("0"), limit - used)
        return (f"Melebihi batas kasbon sebulan ({rp(limit)}). "
                + (f"Yang masih bisa diajukan: {rp(left)}." if left >= MIN_AMOUNT else "Batas bulan ini sudah terpakai."))
    return None


def over_limit(kind, amount, used, limit):
    """G29-4: a kasbon that takes the month over the limit (cicilan never counts)."""
    return bool(kind == KASBON and limit is not None and amount is not None and used + amount > limit)


def amount_problem(asked, approved):
    """G29-4: finance approves the exact amount: at least Rp 10.000, never more than was asked."""
    if approved is None or approved < MIN_AMOUNT:
        return "Isi jumlah yang disetujui (angka bulat), paling sedikit Rp 10.000."
    if approved > asked:
        return f"Jumlah yang disetujui tidak boleh lebih dari yang diajukan ({rp(asked)})."
    return None


def withdraw_problem(status):
    return None if status in WAITING else "Pengajuan ini sudah diproses. Kalau perlu diubah, hubungi HR."


def atasan_problem(status, decision, note):
    if decision not in (APPROVED, REJECTED):
        return "Pilih setujui atau tolak."
    if status != ATASAN:
        return "Pengajuan ini sudah tidak menunggu atasan."
    if decision == REJECTED and len((note or "").strip()) < 2:
        return "Tulis alasan ditolak, supaya karyawan tahu."
    return None


def hr_problem(status, decision, note):
    if decision not in (APPROVED, REJECTED):
        return "Pilih setujui atau tolak."
    if decision == APPROVED and status not in WAITING:
        return "Pengajuan ini sudah diputuskan."
    if decision == REJECTED and status not in OPEN:
        return "Pengajuan ini sudah selesai: tidak bisa ditolak lagi." if status == PAID else "Pengajuan ini sudah diputuskan."
    if decision == REJECTED and len((note or "").strip()) < 2:
        return "Tulis alasan ditolak, supaya karyawan tahu."
    return None


def pay_problem(status, paid_on, via, today, asked_on):
    if status == PAID:
        return "Sudah dicairkan."
    if status != APPROVED:
        return "Setujui dulu sebelum dicairkan."
    if via not in (TUNAI, TRANSFER):
        return "Pilih tunai atau transfer."
    if paid_on is None:
        return "Isi tanggal uangnya diserahkan."
    if paid_on > today:
        return "Tanggal cair belum lewat."
    if paid_on < asked_on:
        return "Tanggal cair tidak boleh sebelum tanggal pengajuan."
    return None
