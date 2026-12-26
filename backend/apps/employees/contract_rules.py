# =============================================================================
# === backend/apps/employees/contract_rules.py ===
# =============================================================================
"""
G43-3a (26 Des 2026) — kontrak (PKWT) and masa percobaan: the pure rules. No database here, so every rule is tested
with plain dates (tests/test_g43_3a.py). contracts.py does the saving, reminder_email.py the e-mails.

Anthony (WA 24 Des): reminders "ini boleh". SeeGaji REMINDS, HR DECIDES: nothing here changes an employee by itself.

  Rules            the company's setting «Pengingat kontrak» (off by default; JSON, so a new option needs no migration)
  warnings()       law checks shown on Karyawan, never blocking:
                     PKWT with a masa percobaan           UU 13/2003 Pasal 58 (a probation in a PKWT is void)
                     PKWTT masa percobaan > 3 bulan       UU 13/2003 Pasal 60 ayat (1)
                     PKWT longer than 5 years in total    PP 35/2021 Pasal 8 ayat (1) and (2)
                     PKWT without «Kontrak sampai»        SeeGaji cannot remind
  terms()          «Riwayat kontrak»: the first term runs from Tanggal masuk; every «Perpanjang» starts a new term;
                   the LAST term always ends on the employee's current «Kontrak sampai», so a date corrected on
                   Karyawan corrects the history too (one truth, nothing to keep in step).
  due_rows()       the list «perlu diputuskan»: a contract ending within N days, a probation ending within N days,
                   and anything already past that nobody decided (it stays until decided; a person with a Tanggal
                   keluar is decided).
  email_plan()     which e-mails are due now: the weekly summary (one per ISO week) and «tinggal 7 hari / sudah
                   lewat» (once per person, kind and date). Keys make a repeated run send nothing twice.
"""
from dataclasses import asdict, dataclass, field
from datetime import date, time, timedelta

PKWT, PKWTT = "pkwt", "pkwtt"
PKWT_MAX_MONTHS = 60                        # PP 35/2021 Pasal 8: paling lama 5 tahun, termasuk perpanjangan
PROBATION_MAX_MONTHS = 3                    # UU 13/2003 Pasal 60 ayat (1)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

CONTRACT, PROBATION = "contract", "probation"
LATE, SOON = "late", "soon"

# kinds of ContractStep (models.py); the ones that shape «Riwayat kontrak»
EXTEND, PERMANENT, ENDED, PROBATION_PASSED, PROBATION_FAILED = (
    "extend", "permanent", "ended", "probation_passed", "probation_failed")
STEP_LABELS = {EXTEND: "Kontrak diperpanjang", PERMANENT: "Dijadikan karyawan tetap", ENDED: "Kontrak tidak diperpanjang",
               PROBATION_PASSED: "Lolos masa percobaan", PROBATION_FAILED: "Tidak lolos masa percobaan"}


class RuleError(ValueError):
    pass


def day_text(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}" if d else ""


def add_months(d, n):
    """The same day n months later; the 31st becomes the month's last day (31 Jan + 1 = 28/29 Feb)."""
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(d.day, last))


def last_allowed_day(start, months):
    """The last day of a period of `months` starting on `start` (5 years from 16 Jan 2025 = 15 Jan 2030)."""
    return add_months(start, months) - timedelta(days=1)


def span_text(start, end):
    """How long start..end (both days included) is, in words: «2 tahun», «1 tahun 3 bulan», «11 bulan», «20 hari»."""
    if not start or not end or end < start:
        return ""
    after = end + timedelta(days=1)
    months = (after.year - start.year) * 12 + after.month - start.month
    if add_months(start, months) > after:
        months -= 1
    if months <= 0:
        return f"{(after - start).days} hari"
    rest = (after - add_months(start, months)).days
    y, m = divmod(months, 12)
    words = ([f"{y} tahun"] if y else []) + ([f"{m} bulan"] if m else [])
    return " ".join(words) + (f" {rest} hari" if rest and not (y and m) else "")


# ── the company's setting ──
@dataclass(frozen=True)
class Rules:
    enabled: bool = False
    contract_days: int = 30          # remind this many days before «Kontrak sampai»
    probation_days: int = 14         # ... before «Masa percobaan sampai»
    weekly: bool = True              # the weekly summary e-mail
    weekday: int = 0                 # 0 = Senin
    at: str = "07:00"                # local time (Asia/Jakarta), also the earliest hour of the 7-day e-mail
    urgent: bool = True              # one more e-mail when a person reaches «tinggal N hari» or is past
    urgent_days: int = 7
    to_admins: bool = True           # Pemilik, Admin and HR
    to_staff: bool = False           # staff roles whose «Detail karyawan» is Lihat or Ubah

    def as_json(self):
        return asdict(self)

    @property
    def at_time(self):
        h, m = self.at.split(":")
        return time(int(h), int(m))


def _int(raw, key, low, high, label):
    v = raw.get(key, getattr(Rules, key))
    try:
        v = int(str(v).strip())
    except (TypeError, ValueError):
        raise RuleError(f"{label}: isi angka.") from None
    if not low <= v <= high:
        raise RuleError(f"{label}: antara {low} dan {high}.")
    return v


def _bool(raw, key):
    v = raw.get(key, getattr(Rules, key))
    if isinstance(v, bool):
        return v
    if str(v).strip().lower() in ("1", "true", "ya"):
        return True
    if str(v).strip().lower() in ("0", "false", "tidak", ""):
        return False
    raise RuleError(f"{key}: isi ya / tidak.")


def parse(raw):
    """The setting as typed on Pengaturan -> Rules, or RuleError with a sentence for HR. Unknown keys are dropped."""
    raw = raw if isinstance(raw, dict) else {}
    at = str(raw.get("at", Rules.at)).strip()
    parts = at.split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts) or not (0 <= int(parts[0]) <= 23 and 0 <= int(parts[1]) <= 59):
        raise RuleError("Jam email: tulis seperti 07:00.")
    rules = Rules(enabled=_bool(raw, "enabled"),
                  contract_days=_int(raw, "contract_days", 1, 120, "Kontrak habis: hari sebelumnya"),
                  probation_days=_int(raw, "probation_days", 1, 60, "Masa percobaan: hari sebelumnya"),
                  weekly=_bool(raw, "weekly"), weekday=_int(raw, "weekday", 0, 6, "Hari email"),
                  at=f"{int(parts[0]):02d}:{int(parts[1]):02d}",
                  urgent=_bool(raw, "urgent"), urgent_days=_int(raw, "urgent_days", 1, 30, "Email lagi saat tinggal"),
                  to_admins=_bool(raw, "to_admins"), to_staff=_bool(raw, "to_staff"))
    if rules.enabled and (rules.weekly or rules.urgent) and not (rules.to_admins or rules.to_staff):
        raise RuleError("Pilih siapa yang menerima email, atau matikan emailnya.")
    return rules


def safe(raw):
    """A stored setting is read with this: anything unreadable falls back to the default (off), never an error."""
    try:
        return parse(raw)
    except RuleError:
        return Rules()


# ── Karyawan: law checks (warnings, never blocking) ──
def warnings(employment_type, join_date, probation_end, contract_end):
    out = []
    if employment_type == PKWT and probation_end:
        out.append({"code": "pkwt_probation",
                    "text": "Kontrak (PKWT) tidak boleh memakai masa percobaan (UU 13/2003 Pasal 58); masa percobaannya "
                            "batal demi hukum. Kosongkan «Masa percobaan sampai»."})
    if employment_type != PKWT and probation_end and join_date:
        last = last_allowed_day(join_date, PROBATION_MAX_MONTHS)
        if probation_end > last:
            out.append({"code": "probation_long",
                        "text": f"Masa percobaan paling lama 3 bulan (UU 13/2003 Pasal 60): paling lambat {day_text(last)}."})
    if employment_type == PKWT and contract_end and join_date:
        last = last_allowed_day(join_date, PKWT_MAX_MONTHS)
        if contract_end > last:
            out.append({"code": "pkwt_over_5y",
                        "text": f"Total kontrak sejak {day_text(join_date)} menjadi {span_text(join_date, contract_end)}: "
                                f"lebih dari batas 5 tahun (PP 35/2021 Pasal 8), paling lambat {day_text(last)}."})
    if employment_type == PKWT and not contract_end:
        out.append({"code": "pkwt_no_end", "text": "«Kontrak sampai» belum diisi, jadi SeeGaji tidak bisa mengingatkan."})
    return out


# ── «Riwayat kontrak» ──
def terms(join_date, steps, contract_end, employment_type):
    """[{no, start, end, text}] — steps: [{kind, start, end}] in the order they were made (ContractStep rows)."""
    if not join_date:
        return []
    out, start, closed = [], join_date, False
    for s in steps:
        kind = s.get("kind")
        if kind == EXTEND and s.get("start"):
            out.append((start, s["start"] - timedelta(days=1)))
            start = s["start"]
        elif kind == PERMANENT and s.get("start"):
            out.append((start, s["start"] - timedelta(days=1)))
            closed = True
            break
        elif kind == ENDED and s.get("end"):
            out.append((start, s["end"]))
            closed = True
            break
    if not closed:
        if employment_type == PKWT and contract_end:
            out.append((start, contract_end))
        elif employment_type == PKWT and out:
            out.append((start, None))                       # the current term, end not filled in yet
        elif employment_type != PKWT and not out:
            return []                                       # never a contract (or no history kept)
    return [{"no": i + 1, "start": a.isoformat(), "end": b.isoformat() if b else None,
             "text": span_text(a, b) if b else ""} for i, (a, b) in enumerate(out) if not b or b >= a]


def total_text(join_date, contract_end):
    """«2 tahun dari batas 5 tahun»."""
    if not join_date or not contract_end:
        return ""
    return f"{span_text(join_date, contract_end)} dari batas 5 tahun"


# ── the list «perlu diputuskan» ──
@dataclass
class Person:
    id: str
    name: str
    employment_type: str
    join_date: date = None
    contract_end: date = None
    probation_end: date = None
    probation_result: str = ""
    end_date: date = None
    active: bool = True
    position: str = ""
    employee_no: str = ""
    term_no: int = 1
    extra: dict = field(default_factory=dict)


def due_rows(people, today, rules):
    """[{id, name, ..., kind, date, days, level}] — late first, then by date and name."""
    rows = []
    for p in people:
        if not p.active or p.end_date:
            continue                                        # left, or leaving: already decided
        base = {"id": p.id, "name": p.name, "position": p.position, "employee_no": p.employee_no,
                "employment_type": p.employment_type, "join_date": p.join_date.isoformat() if p.join_date else None}
        if p.employment_type == PKWT and p.contract_end:
            days = (p.contract_end - today).days
            if days <= rules.contract_days:
                rows.append({**base, "kind": CONTRACT, "date": p.contract_end.isoformat(), "days": days,
                             "level": LATE if days < 0 else SOON, "term_no": p.term_no,
                             "total": total_text(p.join_date, p.contract_end)})
        if p.probation_end and not p.probation_result:
            days = (p.probation_end - today).days
            if days <= rules.probation_days:
                rows.append({**base, "kind": PROBATION, "date": p.probation_end.isoformat(), "days": days,
                             "level": LATE if days < 0 else SOON})
    rows.sort(key=lambda r: (r["level"] != LATE, r["date"], r["name"]))
    return rows


def when_text(days):
    if days < 0:
        return f"{-days} hari lalu"
    return "hari ini" if days == 0 else ("besok" if days == 1 else f"{days} hari lagi")


def row_sentence(r):
    """One line for an e-mail: «Rina Marlina (Admin gudang): kontrak habis 15 Jan 2027, 20 hari lagi»."""
    who = r["name"] + (f" ({r['position']})" if r.get("position") else "")
    what = "kontrak habis" if r["kind"] == CONTRACT else "masa percobaan selesai"
    d = date.fromisoformat(r["date"])
    late = " — sudah lewat, belum diputuskan" if r["days"] < 0 else ""
    return f"{who}: {what} {day_text(d)}, {when_text(r['days'])}{late}"


# ── e-mails ──
def weekly_key(now):
    y, w, _ = now.isocalendar()
    return f"weekly:{y}-W{w:02d}"


def urgent_key(r):
    return f"urgent:{r['id']}:{r['kind']}:{r['date']}"


def email_plan(rules, now, rows, sent):
    """What to send now (local time `now`). -> {"weekly": key or None, "urgent": [rows], "mark": [keys]}.
    `sent` = keys already sent for this company. The 7-day e-mail waits for the same hour as the weekly one, so mail
    arrives in the morning; on the weekly day it rides inside the summary (marked, not sent twice)."""
    plan = {"weekly": None, "urgent": [], "mark": []}
    if not rules.enabled or not rows or now.time() < rules.at_time or not (rules.to_admins or rules.to_staff):
        return plan
    near = [r for r in rows if r["days"] <= rules.urgent_days and urgent_key(r) not in sent] if rules.urgent else []
    key = weekly_key(now)
    if rules.weekly and now.weekday() == rules.weekday and key not in sent:
        plan["weekly"] = key
        plan["mark"] = [key] + [urgent_key(r) for r in near]
        return plan
    if near:
        plan["urgent"] = near
        plan["mark"] = [urgent_key(r) for r in near]
    return plan
