# =============================================================================
# === backend/apps/attendance/forgot_rules.py ===
# =============================================================================
"""
G25-5b-2 (5 Des 2026) — "lupa finger" from the phone. Anthony (WA 3 Des): a forgotten tap is tolerated through
"apply lupa finger": the worker asks, his atasan approves. Pure: plain values in, a message out (None = fine), so the
phone and the API say the same thing and the rules are tested in seconds.

  * One request = ONE missing tap: masuk or pulang, at the time the worker says, with a reason.
  * Only for a day that has the other tap (a day with no tap at all is an absence: HR decides, not the phone).
  * Asked and decided until the payroll period of that date ends (the same rule as a forgotten DL, G25-5a),
    never for a time still to come, never on a locked payroll (checked by the views).
  * Approved = a tap "Lupa finger (disetujui atasan)" at that time: the day is complete (no "tap sekali" ½ day, the
    tunjangan kehadiran is kept), and a late time is still late, exactly as if the finger had read it.
"""
from datetime import datetime, timedelta

IN, OUT = "in", "out"
KINDS = {IN: "Masuk", OUT: "Pulang"}
REASON_MAX = 200

PENDING, APPROVED, REJECTED, CANCELLED = "pending", "approved", "rejected", "cancelled"
DECISIONS = (APPROVED, REJECTED)


def moment(d, t, kind, shift_start=None, shift_end=None):
    """The naive datetime of the tap. A night shift (it ends at or before it starts) puts a "pulang" earlier than
    the shift start on the next day: 20:00-05:00, pulang 05:10 on 3 Des = 4 Des 05:10."""
    at = datetime.combine(d, t)
    if (kind == OUT and shift_start is not None and shift_end is not None and shift_end <= shift_start
            and t < shift_start):
        at += timedelta(days=1)
    return at


def ask_problem(kind, d, at, now, today, has_atasan, reason, period_end):
    """The worker's "Ajukan lupa finger". at / now: local naive datetimes."""
    if not has_atasan:
        return "Anda belum punya atasan di SeeGaji, jadi belum bisa mengajukan lupa finger. Minta HR mengaturnya."
    if kind not in KINDS:
        return "Pilih: lupa absen masuk atau lupa absen pulang."
    if d > today:
        return "Tanggalnya belum lewat."
    if at > now:
        return "Jamnya belum lewat."
    if today > period_end:
        return (f"Periode gaji tanggal itu sudah selesai ({period_end:%d-%m-%Y}). Lupa finger paling lambat diajukan "
                f"sampai akhir periodenya. Minta atasan Anda menghubungi HR.")
    text = (reason or "").strip()
    if len(text) < 3:
        return "Tulis alasannya, mis. \"Lupa finger pulang, buru-buru\" atau \"Mesin finger error\"."
    if len(text) > REASON_MAX:
        return f"Alasannya terlalu panjang (paling banyak {REASON_MAX} huruf)."
    return None


def day_problem(kind, at, first_in, last_out):
    """Does the day really miss this tap? first_in / last_out: what the day shows now (local naive or None)."""
    if first_in is None and last_out is None:
        return ("Hari itu tidak ada tap sama sekali. Lupa finger hanya untuk satu tap yang terlewat (masuk atau "
                "pulang). Kalau Anda masuk kerja hari itu, minta atasan Anda menghubungi HR.")
    if kind == IN:
        if first_in is not None:
            return f"Absen masuk hari itu sudah ada (jam {first_in:%H:%M})."
        if at >= last_out:
            return f"Jam masuk harus sebelum jam pulang ({last_out:%H:%M})."
    else:
        if last_out is not None:
            return f"Absen pulang hari itu sudah ada (jam {last_out:%H:%M})."
        if at <= first_in:
            return f"Jam pulang harus sesudah jam masuk ({first_in:%H:%M})."
    return None


def decide_problem(status, decision, today, period_end):
    """The atasan's Setujui / Tolak."""
    if decision not in DECISIONS:
        return "Pilih Setujui atau Tolak."
    if status != PENDING:
        return "Pengajuan ini sudah diputuskan atau dibatalkan. Muat ulang halaman."
    if today > period_end:
        return f"Periode gaji tanggal itu sudah selesai ({period_end:%d-%m-%Y}). Hubungi HR untuk mencatatnya."
    return None


def cancel_problem(status, today, period_end):
    """The atasan undoes his own approval (a mistake)."""
    if status != APPROVED:
        return "Hanya lupa finger yang sudah disetujui yang bisa dibatalkan."
    if today > period_end:
        return f"Periode gaji tanggal itu sudah selesai ({period_end:%d-%m-%Y}). Hubungi HR untuk mengubahnya."
    return None
