# =============================================================================
# === backend/apps/attendance/supervisor.py ===
# =============================================================================
"""
G25-1 (30 Nov 2026) — the rules for an atasan (SPV) ordering lembur from his phone. Pure: plain values in, a message
out (None = fine), so they are tested in seconds and the phone screens and the API say the same thing.

Decided with Anthony / Chris (G25 design note v0.2):
  * An SPV orders lembur only for his own crew (the people whose atasan he is), never for himself (D9).
  * Afterwards ("susulan") at most SUSULAN_DAYS days back (D6); ahead at most AHEAD_DAYS days.
  * One order covers at most MAX_DAYS days (the same as HR's SPL).
  * "Dibayar sebagai" per person (D12): "overtime" (jam lembur, the default) or "incentive" (e.g. the concrete pump:
    no lembur hours that day, an incentive instead). Only for people marked "Lembur bisa diganti insentif".
  * People who left or have no right to lembur pay are refused with their names.
Locked payrolls and days already decided are checked by the views (they need the database).
"""
from datetime import timedelta

from .spl import INCENTIVE, OVERTIME          # "Dibayar sebagai": the same two words as the SPL itself

SUSULAN_DAYS = 7
AHEAD_DAYS = 31
MAX_DAYS = 14
MAX_PEOPLE = 100
PAY_AS = (OVERTIME, INCENTIVE)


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
        return (f"Perintah susulan paling lambat {SUSULAN_DAYS} hari setelah lembur "
                f"(mulai {earliest:%d-%m-%Y}). Yang lebih lama dicatat HR.")
    if end > latest:
        return f"Paling jauh {AHEAD_DAYS} hari ke depan (sampai {latest:%d-%m-%Y})."
    return None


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
        if pay_as not in PAY_AS:
            return "Pilih Lab (jam lembur) atau Pompa (insentif)."
        if pay_as == INCENTIVE and not crew[e]["dual"]:
            return (f"{crew[e]['name']} tidak ditandai \"Lembur bisa diganti insentif\" di data karyawan; "
                    f"lemburnya dibayar sebagai jam lembur.")
    return None


def changes_need_new_consent(before, after):
    """Changing what was agreed (dates, work, times, location) asks everyone again (UU 27/2026 Pasal 116 ayat 1a).
    before / after: dicts with start, end, work, planned_start, planned_end, site."""
    keys = ("start", "end", "work", "planned_start", "planned_end", "site")
    return any(before.get(k) != after.get(k) for k in keys)
