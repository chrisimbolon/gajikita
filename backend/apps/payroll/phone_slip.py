# =============================================================================
# === backend/apps/payroll/phone_slip.py ===
# =============================================================================
"""
G42 (24 Des 2026) — Slip gaji di HP: the rules a company sets in Pengaturan payroll → «Slip gaji di HP».

  enabled   off (the default: installing this shows nothing) / on
  when      "lock"     the slip shows when HR locks the payroll
            "pay_date" on the payroll's pay date at `time` (never before it is locked; no pay date = when locked)
  time      "HH:MM", for "pay_date"
  since     None = every locked payroll; "YYYY-MM" = payrolls paid for that month and later (older slips stay off
            the phone; the printed slip is unchanged)

A slip is on the phone only while its payroll is locked: unlocking takes it away until it is locked again.
Pure functions; the views (phone_slip_views.py) and the settings serializer use them.
"""
import re
from dataclasses import dataclass
from datetime import datetime, time as Time

from django.utils import timezone

LOCK, PAY_DATE = "lock", "pay_date"
MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]


class PhoneSlipError(ValueError):
    pass


@dataclass(frozen=True)
class Rules:
    enabled: bool = False
    when: str = LOCK
    time: str = "08:00"
    since: str | None = None

    def as_json(self):
        return {"enabled": self.enabled, "when": self.when, "time": self.time, "since": self.since}


def parse(raw):
    """A clean Rules from what was saved or sent; anything wrong raises PhoneSlipError (said in plain words)."""
    raw = raw if isinstance(raw, dict) else {}
    enabled = bool(raw.get("enabled", False))
    when = raw.get("when") or LOCK
    if when not in (LOCK, PAY_DATE):
        raise PhoneSlipError("Pilih kapan slip muncul di HP.")
    t = str(raw.get("time") or "08:00").strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise PhoneSlipError("Jam muncul slip: tulis seperti 08:00.")
    t = f"{int(m.group(1)):02d}:{m.group(2)}"
    since = raw.get("since") or None
    if since is not None:
        m2 = re.fullmatch(r"(\d{4})-(\d{2})", str(since))
        if not m2 or not 1 <= int(m2.group(2)) <= 12:
            raise PhoneSlipError("Pilih bulan mulai slip tampil di HP.")
        since = f"{m2.group(1)}-{m2.group(2)}"
    return Rules(enabled, when, t, since)


def safe(raw):
    """For reading: a broken saved value never shows a slip by mistake (it reads as off)."""
    try:
        return parse(raw)
    except PhoneSlipError:
        return Rules()


def month_of(run):
    """The pay month of a payroll (its period's last day): November 2026 for 26 Okt – 25 Nov."""
    return f"{run.period_end.year}-{run.period_end.month:02d}"


def listed(run, rules):
    return rules.since is None or month_of(run) >= rules.since


def opens_at(run, rules):
    """When the slip of a locked payroll shows on the phone (aware datetime), or None (not locked)."""
    if not run.is_locked or run.locked_at is None:
        return None
    if rules.when == PAY_DATE and run.pay_date:
        h, m = (int(x) for x in rules.time.split(":"))
        at = timezone.make_aware(datetime.combine(run.pay_date, Time(h, m)))
        return max(at, run.locked_at)
    return run.locked_at


def visible(run, rules, now=None):
    if not rules.enabled or not listed(run, rules):
        return False
    at = opens_at(run, rules)
    return at is not None and (now or timezone.now()) >= at


def words(rules):
    """One line for HR: how the company set it."""
    if not rules.enabled:
        return "Slip gaji di HP: tidak aktif."
    when = ("saat payroll dikunci" if rules.when == LOCK
            else f"pada tanggal bayar pukul {rules.time} (paling cepat saat dikunci)")
    since = "semua payroll yang dikunci" if rules.since is None else \
        f"payroll {MONTHS[int(rules.since[5:]) - 1]} {rules.since[:4]} dan sesudahnya"
    return f"Slip muncul di HP {when}; {since}."
