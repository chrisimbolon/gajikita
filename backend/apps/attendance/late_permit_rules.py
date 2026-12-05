# =============================================================================
# === backend/apps/attendance/late_permit_rules.py ===
# =============================================================================
"""
G25-5b-3 (5 Des 2026) — izin terlambat from the phone. Anthony (WA 3 Des): "izin terlambat yang disetujui SPV tidak
dihitung UL". Pure: plain values in, a message out (None = fine).

  * The worker asks for a date (today or later, at most AHEAD_DAYS ahead) with the time he will be there at the
    latest ("datang paling lambat jam") and a reason; his atasan approves or refuses.
  * Approved and he came by that time: the late table (UL ½ / 1 hari, Pengaturan payroll) does not cut that day.
    The per-minute fine follows the company setting "Izin terlambat tetap didenda per menit" (default: yes, Q41);
    when it is off, the day counts as not late at all (no fine, tunjangan kehadiran kept).
  * Came later than the approved time: the permit does not apply, the normal rules do (predictable, no partial math).
  * The atasan decides until the payroll period of that date ends; never on a locked payroll (the views check it).
"""
from datetime import datetime, timedelta

AHEAD_DAYS = 31
REASON_MAX = 200

PENDING, APPROVED, REJECTED, CANCELLED = "pending", "approved", "rejected", "cancelled"
DECISIONS = (APPROVED, REJECTED)


def ask_problem(d, until, today, has_atasan, reason, shift_start=None, shift_end=None):
    """The worker's "Ajukan izin terlambat". until: datetime.time."""
    if not has_atasan:
        return "Anda belum punya atasan di SeeGaji, jadi belum bisa mengajukan izin terlambat. Minta HR mengaturnya."
    if d < today:
        return ("Izin terlambat diajukan paling lambat pada hari itu. Untuk hari yang sudah lewat, minta atasan Anda "
                "menghubungi HR.")
    if d > today + timedelta(days=AHEAD_DAYS):
        return f"Paling jauh {AHEAD_DAYS} hari ke depan."
    if shift_start is not None and until <= shift_start:
        return f"Jam datang harus sesudah jam masuk shift ({shift_start:%H:%M})."
    if shift_start is not None and shift_end is not None and shift_end > shift_start and until >= shift_end:
        return (f"Jam datang harus sebelum jam pulang shift ({shift_end:%H:%M}). Untuk tidak masuk, ajukan cuti / "
                f"izin di menu Cuti & izin.")
    text = (reason or "").strip()
    if len(text) < 3:
        return "Tulis alasannya, mis. \"Antar anak ke rumah sakit\"."
    if len(text) > REASON_MAX:
        return f"Alasannya terlalu panjang (paling banyak {REASON_MAX} huruf)."
    return None


def decide_problem(status, decision, today, period_end):
    if decision not in DECISIONS:
        return "Pilih Setujui atau Tolak."
    if status != PENDING:
        return "Pengajuan ini sudah diputuskan atau dibatalkan. Muat ulang halaman."
    if today > period_end:
        return f"Periode gaji tanggal itu sudah selesai ({period_end:%d-%m-%Y}). Hubungi HR untuk mencatatnya."
    return None


def cancel_problem(status, today, period_end):
    if status != APPROVED:
        return "Hanya izin terlambat yang sudah disetujui yang bisa dibatalkan."
    if today > period_end:
        return f"Periode gaji tanggal itu sudah selesai ({period_end:%d-%m-%Y}). Hubungi HR untuk mengubahnya."
    return None


def came_in_time(first_in, until):
    """first_in: the day's clock-in (local naive datetime or time) or None; until: datetime.time."""
    if first_in is None or until is None:
        return False
    t = first_in.time() if isinstance(first_in, datetime) else first_in
    return t <= until


def adjust(late, rules, until, first_in, fine):
    """Apply an approved permit to one day before the late table. Returns (late, rules, applied).
    rules: engine.LateRules (the late part is dropped when the permit applies)."""
    if until is None or not late or not came_in_time(first_in, until):
        return late, rules, False
    rules = type(rules)(None, rules.early)
    return (late if fine else 0), rules, True
