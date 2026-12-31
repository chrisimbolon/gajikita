# =============================================================================
# === backend/apps/attendance/machine_reports.py ===
# =============================================================================
"""
Two more fingerprint reports (G51, 31 Des 2026). Pure Python, no Django. Used only by fingerprint.read_punches().

  1. "Catatan Kehadiran Karyawan" (.xls / .xlsx)   a card per person, each with its OWN row of day numbers:
         Tanggal Kehadiran:2026-11-01~2026-11-30
         User ID.： 7 | Nama： eko | Departemen： pa
         1 | 2 | 3 | ... | 30
         "06:51\\n15:01" | ...                       (that day's taps in one cell)
     The older "Attendance Record Report" (one row of day numbers for everybody) stays in fingerprint.py.

  2. "Data Transaksi" (.pdf)   the list some machine programs can only print: No. ID, Nama, Waktu, Status ...
     One tap per line. Read from the text inside the PDF, never from a picture: a scan or a photo is refused,
     because a guessed digit is a wrong wage.

The PDF rule: every line after the title row that holds a date or a clock time must be understood completely.
If one is not, the whole file is refused and that line is shown. Nothing is left out in silence.
"""
import io
import re
from datetime import date as Date, datetime, time

from .fingerprint import (FileError, Punch, _cell_text, _find_day_cols, _find_period, _is_id_row, _label_value, _texts,
                          clean_id, taps_in_cell)

# ── 1. a card per person ──
CARD_ID = r"User\s*ID\s*\.?"


def _is_card_row(texts):
    return any(re.match(rf"^{CARD_ID}\s*[:：]", t, re.I) for t in texts)


def is_card_report(rows):
    """Only when the sheet has "User ID" cards and none of the older report's "ID:" rows."""
    texts = [_texts(r) for r in rows]
    return any(_is_card_row(t) for t in texts) and not any(_is_id_row(t) for t in texts)


def parse_card_report(rows):
    """-> (punches, unread cells), like parse_record_grid()."""
    period = _find_period(rows)
    if period is None:
        raise FileError("Periode laporan (mis. \"Tanggal Kehadiran: 2026-11-01 ~ 2026-11-30\") tidak ditemukan di sheet.")
    punches, unread = [], 0
    machine_id = name = dept = ""
    day_cols = {}
    for r in rows:
        texts = _texts(r)
        if _is_card_row(texts):
            raw = _label_value(texts, CARD_ID)
            machine_id = clean_id(raw.split()[0]) if raw else ""
            name = _label_value(texts, "Name|Nama")
            dept = _label_value(texts, r"Dept\.?|Department|Departemen|Bagian")
            day_cols = {}
            continue
        if not machine_id:
            continue
        if not day_cols:
            day_cols = _find_day_cols([r], *period)
            if not day_cols and any(taps_in_cell(c)[0] for c in r if c is not None):
                raise FileError(f"Baris tanggal (1, 2, 3 ...) tidak ditemukan di atas jam absen ID {machine_id}.")
            continue
        for col, cell in enumerate(r):
            taps, bad = taps_in_cell(cell)
            if (taps or bad) and col not in day_cols:
                unread += 1                                   # a time outside the period's columns: say so
                continue
            unread += bad
            punches += [Punch(machine_id, datetime.combine(day_cols[col], time(h, m)), name, dept) for h, m in taps]
    if not punches:
        raise FileError("Tidak ada jam absen yang terbaca di laporan ini.")
    return punches, unread


# ── 2. the list of taps as a PDF ──
MAX_PAGES = 200                          # about 10,000 taps; one company's month is far below this
HEADER = re.compile(r"^(?:No\.?\s*ID|ID\s*No\.?|AC-?\s*No\.?|User\s*ID|ID|No\.?)\s+(?:Nama|Name)\s+(?:Waktu|Time)\b", re.I)
TAP = re.compile(r"^(?P<id>[A-Za-z0-9-]*\d[A-Za-z0-9-]*)\s+(?:(?P<name>\S.*?)\s+)?"
                 r"(?P<d>\d{1,2})/(?P<m>\d{1,2})/(?P<y>\d{4})\s+(?P<hh>\d{1,2})[:.](?P<mm>\d{2})(?:[:.]\d{2})?(?P<rest>\s.*)?$")
LOOKS_LIKE_A_TAP = re.compile(r"\d{1,4}[/-]\d{1,2}[/-]\d{1,4}|\d{1,2}[:.]\d{2}(?!\d)")
SCAN = ("PDF ini tidak berisi teks, hanya gambar (hasil scan atau foto), jadi jamnya tidak bisa dibaca dengan pasti. "
        "Pakai PDF yang langsung dibuat dari program mesin, atau file Excel / .dat dari mesin.")
UNKNOWN = ("PDF ini bukan daftar absen yang dikenali. SeeGaji membaca laporan \"Data Transaksi\" dari program mesin, "
           "dengan judul kolom No. ID, Nama dan Waktu.")


def is_pdf(filename, data):
    return data[:1024].lstrip().startswith(b"%PDF-") or (filename or "").lower().endswith(".pdf")


def pdf_pages(data):
    """The text lines of every page."""
    from pypdf import PdfReader                                # already on the server: xhtml2pdf (the slips) uses it
    try:
        reader = PdfReader(io.BytesIO(data))
        locked = reader.is_encrypted and not reader.decrypt("")
        count = 0 if locked else len(reader.pages)
    except Exception:
        raise FileError("File PDF tidak bisa dibuka. Mungkin rusak atau belum selesai diunduh.")
    if locked:
        raise FileError("File PDF ini dilindungi password. Buat ulang tanpa password, lalu coba lagi.")
    if count > MAX_PAGES:
        raise FileError(f"PDF ini {count} halaman, paling banyak {MAX_PAGES}. Cetak satu bulan saja, lalu coba lagi.")
    try:
        return [[" ".join(line.split()) for line in (p.extract_text() or "").splitlines()] for p in reader.pages]
    except Exception:
        raise FileError("Isi file PDF ini tidak bisa dibaca. Mungkin rusak, coba buat ulang dari program mesin.")


def parse_tap_list(pages):
    """pages: lists of text lines -> punches. Raises FileError when any line with a date or time is not understood."""
    lines = [(n, line) for n, page in enumerate(pages, start=1) for line in page if line]
    if not lines:
        raise FileError(SCAN)
    empty = [n for n, page in enumerate(pages, start=1) if not any(page)]
    start = next((i for i, (_, line) in enumerate(lines) if HEADER.match(line)), None)
    if start is None:
        raise FileError(UNKNOWN)
    if empty:                                                  # one scanned page between good ones would lose its taps
        raise FileError(f"Halaman {empty[0]} di PDF ini kosong atau hanya gambar, jadi absennya bisa tidak lengkap. "
                        "Buat ulang PDF dari program mesin.")
    punches, wrong = [], []
    for n, line in lines[start:]:
        m = TAP.match(line)
        try:
            if m and not LOOKS_LIKE_A_TAP.search(m["name"] or "") and not LOOKS_LIKE_A_TAP.search(m["rest"] or ""):
                day = Date(int(m["y"]), int(m["m"]), int(m["d"]))        # always day/month/year
                punches.append(Punch(clean_id(m["id"]), datetime.combine(day, time(int(m["hh"]), int(m["mm"]))),
                                     (m["name"] or "").strip()))
                continue
        except ValueError:                                     # 31/02, 25:10
            pass
        if LOOKS_LIKE_A_TAP.search(line):
            wrong.append((n, line))
    if wrong:
        n, line = wrong[0]
        raise FileError(f"{len(wrong)} baris di PDF ini tidak bisa dibaca dengan pasti, jadi tidak ada yang disimpan. "
                        f"Yang pertama di halaman {n}: \"{line[:90]}\"")
    if not punches:
        raise FileError("Tidak ada baris absen yang terbaca di PDF ini.")
    return punches


def read_pdf(data):
    return parse_tap_list(pdf_pages(data))
