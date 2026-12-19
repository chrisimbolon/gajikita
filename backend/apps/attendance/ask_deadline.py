# =============================================================================
# === backend/apps/attendance/ask_deadline.py ===
# =============================================================================
"""
G35-1 (19 Des 2026) — until when a worker may still ask for a day that has passed (lupa finger, tugas luar).

Why: the finger file of the last days of a period is imported AFTER the period ends, so a worker who forgot to tap on
the 23rd could only find out when asking was already closed. Every company chooses how many days it allows:
PayrollSettings.ask_days_after (0 = until the period's last day, as before).

  * The deadline belongs to the payroll period of the asked day: its last day + ask_days_after.
  * Never on or after payday: the latest is the day before the pay date, so the slip can still be made.
  * A locked payroll always wins (the views check it), whatever the setting says.
  * Only ASKING has a deadline. The atasan may decide, or undo his own approval, until HR locks the payroll: a worker
    never loses half a day because his atasan answered late.
  * Izin terlambat is asked on the day itself at the latest (late_permit_rules.py); only its decision follows this.
  * Cuti & izin have their own rules (leave/).

frontend/lib/askDeadline.ts shows the same dates while HR types the number in Pengaturan payroll.
"""
from datetime import timedelta

from django.utils import timezone

MAX_DAYS = 31


# ── pure ──

def last_day(period_end, pay_day, days):
    """The last day a worker may ask for a day in the period that ends on period_end."""
    from apps.payroll.engine import pay_date_for
    before_payday = pay_date_for(period_end, pay_day) - timedelta(days=1)
    return max(period_end, min(period_end + timedelta(days=days), before_payday))


def closed_text(until):
    return f"Masa pengajuan untuk tanggal itu sudah selesai ({until:%d-%m-%Y}). Minta atasan Anda menghubungi HR."


# ── with the company's settings ──

def _period(d, cfg):
    from apps.payroll.production import period_containing
    return period_containing(d, cfg.period_start_day)


def deadline(org, d):
    """The last day somebody of this company may ask for date d."""
    from apps.payroll.models import PayrollSettings
    cfg = PayrollSettings.for_org(org)
    return last_day(_period(d, cfg)[1], cfg.pay_day, cfg.ask_days_after)


def open_periods(org, today=None):
    """For the phone: [{"start", "end", "until"}] of the periods still open for asking, the older one first."""
    from apps.payroll.models import PayrollSettings
    from .team_verify import _locked_ranges
    today = today or timezone.localdate()
    cfg = PayrollSettings.for_org(org)
    current = _period(today, cfg)
    out = []
    for start, end in (_period(current[0] - timedelta(days=1), cfg), current):
        until = last_day(end, cfg.pay_day, cfg.ask_days_after)
        if today <= until and not _locked_ranges(org, start, end):
            out.append({"start": start.isoformat(), "end": end.isoformat(), "until": until.isoformat()})
    return out


def waiting_requests(org, start, end):
    """For HR before locking: requests in the period an atasan has not answered. {"total", "text"}."""
    from .models import DutyRequest, ForgotTapRequest, LatePermitRequest
    counts = [
        (ForgotTapRequest.objects.filter(organization=org, status=ForgotTapRequest.Status.PENDING,
                                         date__gte=start, date__lte=end).count(), "lupa finger"),
        (LatePermitRequest.objects.filter(organization=org, status=LatePermitRequest.Status.PENDING,
                                          date__gte=start, date__lte=end).count(), "izin terlambat"),
        (DutyRequest.objects.filter(organization=org, status=DutyRequest.Status.PENDING,
                                    start__lte=end, end__gte=start).count(), "tugas luar"),
    ]
    return {"total": sum(n for n, _ in counts), "text": ", ".join(f"{n} {word}" for n, word in counts if n)}
