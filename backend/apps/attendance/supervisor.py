# =============================================================================
# === backend/apps/attendance/supervisor.py ===
# =============================================================================
"""
G25-1 (30 Nov 2026) — the rules for an atasan (SPV) and his crew doing lembur from the phone. Pure: plain values in,
a message out (None = fine), so they are tested in seconds and the phone screens and the API say the same thing.

Decided with Anthony / Chris (G25 design note v0.3):
  * An SPV acts only for his own crew (the people whose atasan he is), never for himself (D9).
  * G25-1b (Anthony's call, 30 Nov evening, D15-D17): the SPV posts a RENCANA lembur (today or later); his crew tap
    "Ikut lembur" before the work (= the request and their consent); he accepts or refuses each one (Lab / Pompa) and
    sends it to HR. The accepted people ARE the SPL. Lembur nobody asked for is recorded by the SPV from his manual log
    ("Catat dari log": work already done, at most SUSULAN_DAYS back) and that record counts as the worker's consent.
  * One order covers at most MAX_DAYS days (the same as HR's SPL); ahead at most AHEAD_DAYS days.
  * "Dibayar sebagai" per person (D12): "overtime" (jam lembur, the default) or "incentive" (the concrete pump: no
    lembur hours that day, an incentive instead). Only for people marked "Lembur bisa diganti insentif".
  * People who left or have no right to lembur pay are refused with their names.
Locked payrolls and days already decided are checked by the views (they need the database).
"""
from datetime import timedelta

from .spl import APPROVED, AWAITING, INCENTIVE, OVERTIME, REJECTED    # the same words as the SPL itself

SUSULAN_DAYS = 7                 # visit sheet Q24 (7 Des): Anthony may change it
AHEAD_DAYS = 31
MAX_DAYS = 14
MAX_PEOPLE = 100
PAY_AS = (OVERTIME, INCENTIVE)
DECISIONS = (APPROVED, REJECTED)


def window(today):
    """(earliest, latest) dates an SPV may put on an order today."""
    return today - timedelta(days=SUSULAN_DAYS), today + timedelta(days=AHEAD_DAYS)


def dates_problem(start, end, today):
    if end < start:
        return "Tanggal selesai tidak boleh sebelum tanggal mulai."
    if (end - start).days + 1 > MAX_DAYS:
        return f"Satu perintah lembur paling lama {MAX_DAYS} hari. Buat perintah baru untuk sisanya."
    earliest, latest = window(today)
    if start < earliest:
        return (f"Catatan susulan paling lambat {SUSULAN_DAYS} hari setelah lembur "
                f"(mulai {earliest:%d-%m-%Y}). Yang lebih lama dicatat HR.")
    if end > latest:
        return f"Paling jauh {AHEAD_DAYS} hari ke depan (sampai {latest:%d-%m-%Y})."
    return None


def record_dates_problem(start, end, today):
    """G25-1b, "Catat dari log": only lembur that already happened (up to today), at most SUSULAN_DAYS back."""
    if end >= start and end > today:
        return ("\"Catat dari log\" hanya untuk lembur yang sudah terjadi (paling lambat hari ini). "
                "Untuk lembur nanti, buat Rencana lembur supaya tim Anda bisa klik \"Ikut lembur\".")
    return dates_problem(start, end, today)


def plan_dates_problem(start, end, today):
    """G25-1b, a rencana lembur: before the work, so it starts today or later."""
    if end >= start and start < today:
        return ("Rencana lembur dimulai hari ini atau nanti. "
                "Lembur yang sudah terjadi dicatat lewat \"Catat dari log\".")
    return dates_problem(start, end, today)


def text_problem(work, planned_start, planned_end):
    if not (work or "").strip():
        return "Tulis pekerjaannya, mis. \"Cor lantai 2 proyek X\"."
    if bool(planned_start) != bool(planned_end):
        return "Isi jam rencana mulai dan selesai, atau kosongkan keduanya."
    return None


def people_problem(me_id, wanted, crew):
    """
    wanted: [(employee_id, pay_as)] in the order the SPV picked; crew: {employee_id: {"name", "eligible", "dual"}}
    for the SPV's crew still working (people who left are not in it). -> a message or None.
    """
    if not wanted:
        return "Pilih minimal satu orang dari tim Anda."
    if len(wanted) > MAX_PEOPLE:
        return f"Paling banyak {MAX_PEOPLE} orang dalam satu perintah."
    ids = [e for e, _ in wanted]
    if len(set(ids)) != len(ids):
        return "Ada nama yang dipilih dua kali."
    if me_id in ids:
        return "Lembur Anda sendiri diperintahkan oleh atasan Anda (atau HR), bukan oleh Anda."
    outside = [e for e in ids if e not in crew]
    if outside:
        return "Ada nama yang bukan anggota tim Anda (atau sudah keluar). Muat ulang halaman, lalu pilih lagi."
    not_eligible = [crew[e]["name"] for e in ids if not crew[e]["eligible"]]
    if not_eligible:
        return f"Tidak berhak upah lembur: {', '.join(not_eligible)}."
    for e, pay_as in wanted:
        problem = pay_as_problem(crew[e]["name"], pay_as, crew[e]["dual"])
        if problem:
            return problem
    return None


def pay_as_problem(name, pay_as, dual):
    if pay_as not in PAY_AS:
        return "Pilih Lab (jam lembur) atau Pompa (insentif)."
    if pay_as == INCENTIVE and not dual:
        return (f"{name} tidak ditandai \"Lembur bisa diganti insentif\" di data karyawan; "
                f"lemburnya dibayar sebagai jam lembur.")
    return None


def changes_need_new_consent(before, after):
    """Changing what was agreed (dates, work, times, location) asks everyone again (UU 27/2026 Pasal 116 ayat 1a).
    before / after: dicts with start, end, work, planned_start, planned_end, site."""
    keys = ("start", "end", "work", "planned_start", "planned_end", "site")
    return any(before.get(k) != after.get(k) for k in keys)


# ── G25-1b: the rencana lembur ────────────────────────────────────────────────────────────────────────────────
def join_problem(plan, me, row, today):
    """
    May `me` tap "Ikut lembur" on this rencana?
      plan: {"is_plan", "active", "sent", "atasan_id", "end"}   me: {"atasan_id", "eligible"}
      row:  None (not asked yet) or {"approval", "consent"} (his row on it)
    """
    if not plan["is_plan"] or not plan["active"]:
        return "Rencana lembur ini sudah tidak berlaku."
    if plan["atasan_id"] is None or plan["atasan_id"] != me["atasan_id"]:
        return "Rencana ini dari atasan lain. Anda hanya bisa ikut rencana lembur atasan Anda."
    if row is not None and row["approval"] == REJECTED:
        return "Atasan Anda sudah memutuskan: Anda tidak ikut lembur ini."
    if plan["sent"]:
        return "Rencana ini sudah dikirim ke HR, pendaftaran ditutup. Hubungi atasan Anda."
    if plan["end"] < today:
        return "Rencana lembur ini sudah lewat."
    if not me["eligible"]:
        return "Anda tidak berhak upah lembur (data karyawan). Hubungi HR bila ini keliru."
    return None


def leave_problem(plan, row):
    """May the worker take back his "Ikut lembur"? Only while the SPV hasn't decided."""
    if row is None:
        return "Anda belum ikut rencana ini."
    if not plan["active"]:
        return "Rencana lembur ini sudah tidak berlaku."
    if row["approval"] == APPROVED:
        return "Atasan sudah menyetujui Anda. Kalau batal ikut, beri tahu atasan Anda supaya ia mengubahnya."
    if row["approval"] == REJECTED:
        return "Atasan Anda sudah memutuskan: Anda tidak ikut lembur ini."
    return None


def decide_problem(decisions, rows):
    """
    The SPV accepts or refuses the people who asked.
      decisions: [(employee_id, "approved" | "rejected", pay_as)]
      rows:      {employee_id: {"name", "eligible", "dual"}} for the people on this rencana
    """
    if not decisions:
        return "Pilih minimal satu orang."
    if len(decisions) > MAX_PEOPLE:
        return f"Paling banyak {MAX_PEOPLE} orang sekaligus."
    ids = [e for e, _, _ in decisions]
    if len(set(ids)) != len(ids):
        return "Ada nama yang dipilih dua kali."
    if any(e not in rows for e in ids):
        return "Ada nama yang tidak ikut rencana ini (atau sudah membatalkan). Muat ulang halaman."
    for e, decision, pay_as in decisions:
        if decision not in DECISIONS:
            return "Pilih Setujui atau Tolak."
        if decision == APPROVED:
            if not rows[e]["eligible"]:
                return f"Tidak berhak upah lembur: {rows[e]['name']}."
            problem = pay_as_problem(rows[e]["name"], pay_as, rows[e]["dual"])
            if problem:
                return problem
    return None


# ── G25-2: the SPV verifies the hours (design note v0.3, section 5.6) ─────────────────────────────────────────
VERIFY_DAYS = 35                 # days back the SPV can verify (the finger is imported weekly or monthly)
POMPA_NOTE = "Insentif pompa (bukan jam lembur)"


def hours_text(minutes):
    """150 -> "2 j 30 mnt", 180 -> "3 j", 0 -> "0 j" (as the phone's minutesText)."""
    m = max(0, int(minutes or 0))
    h, r = divmod(m, 60)
    if not r:
        return f"{h} j"
    return f"{h} j {r} mnt" if h else f"{r} mnt"


def paid_minutes(minutes, rest_day, mode, rounding):
    """What the payroll pays for these minutes (engine.round_overtime on a working day under a flat rate;
    a flat-rate rest day and PP 35 keep the minutes). The same rule as frontend lib/overtimeInput.paidMinutes."""
    from apps.payroll.engine import FLAT, round_overtime
    m = max(0, int(minutes or 0))
    return round_overtime(m, rounding) if mode == FLAT and not rest_day else m


def verify_choices(base, rest_day, mode, rounding):
    """
    The hours the SPV may pick, as the payroll pays them, highest first: the finger's value (base = the taps'
    proposal, capped like HR's "Bayar lembur") rounded the company's way, then down in ½ hours to 0. Never more than
    the finger (D18). A rest day under a flat rate is paid per day: [the day, 0].
    """
    from apps.payroll.engine import FLAT
    top = paid_minutes(base, rest_day, mode, rounding)
    if not top:
        return [0]
    if mode == FLAT and rest_day:
        return [top, 0]
    out, m = [top], (top - 1) // 30 * 30
    while m > 0:
        out.append(m)
        m -= 30
    return out + [0]


def verify_problem(minutes, choices, note, pompa):
    """minutes = what the SPV picked (paid minutes). A lower value needs a reason. A Pompa day has no hours."""
    if pompa:
        return None
    if minutes not in choices:
        if minutes > choices[0]:
            return f"Tidak bisa lebih dari jam finger ({hours_text(choices[0])})."
        return "Pilih salah satu jam yang tersedia."
    if minutes < choices[0] and not (note or "").strip():
        return "Tulis alasannya kalau jam dikurangi, mis. \"Cor selesai 21:00\"."
    return None


def stored_minutes(minutes, choices, base, pompa):
    """What goes into overtime_approved_minutes: the finger's own minutes when the SPV keeps the top value (the payroll
    rounds them to exactly that), the picked value when he lowers it (already a rounded value), 0 for Pompa."""
    if pompa:
        return 0
    return base if minutes == choices[0] else minutes


# ── G25-3: tugas luar (DL) from the atasan (design note v0.3, section 6) ───────────────────────────────────────
DL_PREFIX = "Tugas luar: "       # the same words as HR's "Tandai tugas luar" (G17-3), so every screen reads it alike
DL_REASON_MAX = 200 - len(DL_PREFIX)


def dl_dates_problem(start, end, today):
    """A DL can be recorded up to SUSULAN_DAYS days after (as lembur) and up to AHEAD_DAYS ahead; MAX_DAYS long."""
    if end < start:
        return "Tanggal selesai tidak boleh sebelum tanggal mulai."
    if (end - start).days + 1 > MAX_DAYS:
        return f"Satu catatan tugas luar paling lama {MAX_DAYS} hari. Buat catatan baru untuk sisanya."
    earliest, latest = window(today)
    if start < earliest:
        return (f"Tugas luar paling lambat dicatat {SUSULAN_DAYS} hari setelahnya "
                f"(mulai {earliest:%d-%m-%Y}). Yang lebih lama dicatat HR.")
    if end > latest:
        return f"Paling jauh {AHEAD_DAYS} hari ke depan (sampai {latest:%d-%m-%Y})."
    return None


def dl_problem(me_id, people, crew_ids, reason):
    """people: the employee ids he picked; crew_ids: his crew still working."""
    if not people:
        return "Pilih minimal satu orang dari tim Anda."
    if len(people) > MAX_PEOPLE:
        return f"Paling banyak {MAX_PEOPLE} orang sekaligus."
    if len(set(people)) != len(people):
        return "Ada nama yang dipilih dua kali."
    if me_id in people:
        return "Tugas luar Anda sendiri dicatat oleh atasan Anda (atau HR), bukan oleh Anda."
    if any(p not in crew_ids for p in people):
        return "Ada nama yang bukan anggota tim Anda (atau sudah keluar). Muat ulang halaman, lalu pilih lagi."
    text = (reason or "").strip()
    if not text:
        return "Tulis tugasnya, mis. \"Belanja alat TMS\" atau \"Standby di office BSP\"."
    if len(text) > DL_REASON_MAX:
        return f"Tulisan tugasnya terlalu panjang (paling banyak {DL_REASON_MAX} huruf)."
    return None


# ── G25-3b: the worker asks for tugas luar, his atasan approves (Anthony, WA 1 Des malam) ─────────────────────
DL_LATE_DAYS = 2                 # a forgotten DL may still be asked this many days after (WA follow-up Q1)
DL_ASK_PENDING, DL_ASK_APPROVED, DL_ASK_REJECTED, DL_ASK_CANCELLED = "pending", "approved", "rejected", "cancelled"


def dl_ask_problem(start, end, today, has_atasan, task, period_end=None):
    """The worker's "Ajukan tugas luar". G25-5a: with period_end (the last day of the payroll period holding
    `start`), a forgotten DL may be asked until that day (Anthony, WA 3 Des: "tidak boleh melebihi tgl 25");
    without it, the G25-3b rule (DL_LATE_DAYS)."""
    if not has_atasan:
        return "Anda belum punya atasan di SeeGaji, jadi belum bisa mengajukan tugas luar. Minta HR mengaturnya."
    if end < start:
        return "Tanggal selesai tidak boleh sebelum tanggal mulai."
    if (end - start).days + 1 > MAX_DAYS:
        return f"Satu pengajuan tugas luar paling lama {MAX_DAYS} hari. Ajukan lagi untuk sisanya."
    if period_end is not None and today > period_end:                                  # G25-5a
        return (f"Periode gaji tanggal itu sudah selesai ({period_end:%d-%m-%Y}). Tugas luar paling lambat diajukan "
                f"sampai akhir periodenya. Minta atasan Anda menghubungi HR.")
    if period_end is None and start < today - timedelta(days=DL_LATE_DAYS):
        return (f"Tugas luar paling lambat diajukan {DL_LATE_DAYS} hari setelahnya. "
                f"Yang lebih lama, minta atasan Anda menghubungi HR.")
    if end > today + timedelta(days=AHEAD_DAYS):
        return f"Paling jauh {AHEAD_DAYS} hari ke depan."
    text = (task or "").strip()
    if not text:
        return "Tulis tugasnya, mis. \"Belanja alat TMS\" atau \"Standby di office BSP\"."
    if len(text) > DL_REASON_MAX:
        return f"Tulisan tugasnya terlalu panjang (paling banyak {DL_REASON_MAX} huruf)."
    return None


def dl_decide_problem(status, decision, start, today):
    """The atasan's Setujui / Tolak on a request."""
    if decision not in (DL_ASK_APPROVED, DL_ASK_REJECTED):
        return "Pilih Setujui atau Tolak."
    if status != DL_ASK_PENDING:
        return "Pengajuan ini sudah diputuskan atau dibatalkan. Muat ulang halaman."
    earliest, _ = window(today)
    if start < earliest:
        return f"Sudah lebih dari {SUSULAN_DAYS} hari. Hubungi HR untuk mencatatnya."
    return None


def send_problem(sent, approvals):
    """"Kirim ke HR": approvals = the approval of every person on the rencana."""
    if sent:
        return "Rencana ini sudah dikirim ke HR."
    waiting = sum(1 for a in approvals if a == AWAITING)
    if waiting:
        return f"Masih ada {waiting} orang yang menunggu keputusan Anda (Setujui / Tolak)."
    if not any(a == APPROVED for a in approvals):
        return "Belum ada yang disetujui. Kalau lembur tidak jadi, batalkan rencananya."
    return None
