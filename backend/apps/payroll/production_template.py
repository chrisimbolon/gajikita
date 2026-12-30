# =============================================================================
# === backend/apps/payroll/production_template.py ===
# =============================================================================
"""
G45-2a (28 Des 2026) — the Excel template of «Isi sekaligus»: writing it (build) and reading it back (read).
What the rows mean and how they are saved is production_bulk.py; the table on screen uses the same.

Sheets: Catatan harian (trip / jam), Isi solar (only when the company has a bagi hasil rate), Komponen gaji (HR only),
Petunjuk, Karyawan, Pilihan. The lists come from the company's own Tarif per satuan, so nothing about one customer is
in here. Titles are found by their words, so columns may be moved; unknown columns and sheets are ignored.
"""
import io
import re
from datetime import date as Date, datetime

from apps.attendance.hr_notes_template import HINT, to_date, to_text
from apps.employees.models import Employee

from . import production as D
from .loans import month_text
from .production_bulk import ENTRY, FUEL, ITEM, KASBON, MAX_ROWS, BulkError, blank_row, clean, key

MAX_BYTES = 5 * 1024 * 1024
FIRST_ROW, LAST_ROW = 3, 802                # the rows with dropdowns and the name formula
SCAN = 20000                                # rows looked at per sheet, whatever Excel says its size is
PROBLEM = "Yang perlu diperbaiki"
NAMES = {ENTRY: "Catatan harian", FUEL: "Isi solar", ITEM: "Komponen gaji"}

COLUMNS = {                                 # (field, title, hint, width)
    ENTRY: [("date", "Tanggal", "DD-MM-YYYY", 13), ("employee_no", "No. Karyawan", "pilih dari daftar", 14),
            ("name", "Nama", "terisi sendiri", 24), ("code", "Jenis", "pilih dari daftar", 24),
            ("route", "Rute", "hanya bagi hasil; pilih dari daftar", 32),
            ("tool", "Alat / kendaraan", "pilih atau tulis", 24), ("quantity", "Jumlah", "trip / jam, mis. 2 atau 7,5", 11),
            ("unit", "Satuan", "terisi sendiri", 9), ("note", "Pekerjaan / catatan", "boleh kosong", 38),
            ("day", "Hitung hari", "kosong = ikut aturan; 1, ½ atau 0 = pengecualian", 14),
            ("reason", "Alasan", "wajib bila Hitung hari diisi", 34)],
    FUEL: [("date", "Tanggal", "DD-MM-YYYY", 13), ("employee_no", "No. Karyawan", "pilih dari daftar", 14),
           ("name", "Nama", "terisi sendiri", 24), ("code", "Jenis", "hanya bila orang itu punya lebih dari satu", 24),
           ("tool", "Alat / kendaraan", "pilih atau tulis", 24), ("quantity", "Liter", "mis. 25 atau 72,5", 11),
           ("price", "Harga per liter (Rp)", "kosong = harga di Pengaturan", 15), ("note", "Pekerjaan / catatan", "boleh kosong", 38)],
    ITEM: [("employee_no", "No. Karyawan", "pilih dari daftar", 14), ("name", "Nama", "terisi sendiri", 24),
           ("code", "Komponen", "pilih dari daftar", 34), ("quantity", "Jumlah (Rp)", "mis. 35.000", 14),
           ("note", "Pekerjaan / catatan", "boleh kosong", 38)],
}
MUST = {ENTRY: {"date", "employee_no", "code", "quantity"}, FUEL: {"date", "employee_no", "quantity"},
        ITEM: {"employee_no", "code", "quantity"}}
OTHER = {"catatan": "note", "pekerjaan": "note", "jumlah": "quantity", "kendaraan": "tool", "namakaryawan": "name"}


# ── reading ─────────────────────────────────────────────────────────────────────────────────────────────────────
def number_text(v):
    """A number cell the way HR would type it: 2.0 -> "2", 7.5 -> "7.5", 0.30000000000000004 -> "0.3"; text stays."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return to_text(v)
    return f"{round(v, 6):f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def day_text(v):
    """Hitung hari. "1/2" typed in Excel turns into a date (1 Feb or 2 Jan): it was a half."""
    if isinstance(v, (datetime, Date)) and (v.day, v.month) in ((1, 2), (2, 1)):
        return "½"
    return "½" if to_text(v) == "1/2" else number_text(v)


def find_header(rows, kind):
    """(row index, {field: column}) within the first 10 rows, or None."""
    wanted = {key(t): f for f, t, _, _ in COLUMNS[kind]}
    for i, r in enumerate(rows[:10]):
        cols = {}
        for j, cell in enumerate(r):
            f = wanted.get(key(cell)) or OTHER.get(key(cell))
            if f and f not in cols:
                cols[f] = j
        if MUST[kind] <= set(cols):
            return i, cols
    return None


def read(data, book):
    """The file -> rows for production_bulk.run. BulkError when it isn't the template."""
    from openpyxl import load_workbook
    if data[:2] != b"PK":
        raise BulkError("File ini bukan Excel .xlsx. Buka di Excel, lalu Save As → Excel Workbook (.xlsx).")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheets = {key(ws.title): (ws.title, [list(r) for r in ws.iter_rows(values_only=True, max_row=SCAN)])
                  for ws in wb.worksheets if key(ws.title) in {key(n) for n in NAMES.values()}}
    except BulkError:
        raise
    except Exception:
        raise BulkError("File Excel tidak bisa dibuka. Pastikan formatnya .xlsx.")
    if not sheets:
        raise BulkError("Sheet «Catatan harian», «Isi solar» atau «Komponen gaji» tidak ditemukan. Gunakan template dari SeeGaji.")
    people = list(Employee.objects.filter(organization=book.org))
    by_no, by_name = {key(e.employee_no): e for e in people}, {}
    for e in people:
        by_name.setdefault(key(e.full_name), []).append(e)
    out = []
    for kind, name in NAMES.items():
        title, rows = sheets.get(key(name), (name, []))
        head = find_header(rows, kind)
        if head is None:
            if any(to_text(c) for r in rows for c in r):
                raise BulkError(f"Baris judul di sheet «{title}» tidak ditemukan. Gunakan template dari SeeGaji.")
            continue
        for n, r in enumerate(rows[head[0] + 1:], start=head[0] + 2):
            x = _row(kind, title, n, r, head[1], book, by_no, by_name)
            if x:
                out.append(x)
    if len(out) > MAX_ROWS:
        raise BulkError(f"Paling banyak {MAX_ROWS} baris sekali unggah. File ini berisi {len(out)}.")
    return out


def _row(kind, title, n, r, cols, book, by_no, by_name):
    cell = lambda f: r[cols[f]] if f in cols and cols[f] < len(r) else None
    if not any(to_text(cell(f)) for f in ("date", "employee_no", "code", "route", "tool", "quantity", "note", "day", "price")):
        return None                                                    # empty, or only the formulas
    if to_text(r[0] if r else "").startswith(HINT):
        return None
    x = blank_row(n, title, kind)
    x["raw"] = {f: cell(f) for f in cols}
    x["employee_no"] = to_text(cell("employee_no"))
    named = by_name.get(key(cell("name")), []) if not x["employee_no"] else []
    x["emp"] = by_no.get(key(x["employee_no"])) if x["employee_no"] else named[0] if len(named) == 1 else None
    x["quantity"], x["price"], x["day"] = number_text(cell("quantity")), number_text(cell("price")), day_text(cell("day"))
    x["tool"], x["note"], x["reason"] = clean(cell("tool")), clean(cell("note")), clean(cell("reason"))
    label = to_text(cell("code"))
    if x["emp"] is None:
        x["name"] = to_text(cell("name"))
        x["error"] = (f"No. Karyawan «{x['employee_no']}» tidak ada di SeeGaji." if x["employee_no"]
                      else "No. Karyawan kosong. Pilih dari daftar.")
    else:
        x["employee_no"], x["name"] = x["emp"].employee_no, x["emp"].full_name
    if kind != ITEM:
        try:
            x["date"] = to_date(cell("date"))
        except ValueError as err:
            x["error"] = x["error"] or ("Tanggal kosong." if to_text(cell("date")) == "" else str(err))
    if isinstance(cell("quantity"), (datetime, Date)):
        x["error"] = x["error"] or "Jumlah terbaca sebagai tanggal oleh Excel. Ketik ulang, pakai koma untuk desimal."
    if kind == ITEM:
        x["code"] = next((c for c, v in book.components.items() if key(v["label"]) == key(label)), "")
        if not x["code"] and re.search(r"pinjaman|kasbon", label.lower()):
            x["error"] = x["error"] or KASBON
        elif label and not x["code"]:
            x["error"] = x["error"] or f"Komponen «{label}» tidak ada di daftar. Pilih dari daftar."
        return x
    rates = book.shared if kind == FUEL else book.rates.values()
    rate = next((v for v in rates if key(v.label) == key(label)), None) if label else None
    x["code"] = rate.code if rate else ""
    if label and rate is None:
        x["error"] = x["error"] or f"Jenis «{label}» tidak ada di Tarif per satuan. Pilih dari daftar."
    route = to_text(cell("route"))
    if route and rate and rate.shared:
        x["route"] = next((c for c, name in rate.route_list() if key(name) == key(route)), "")
        if not x["route"]:
            x["error"] = x["error"] or f"Rute «{route}» tidak ada di {rate.label}. Pilih dari daftar."
    elif route:
        x["route"] = route
    return x


# ── writing ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _cells(x, book):
    """A refused row as the cells HR wrote (Excel) or typed (table)."""
    if "raw" in x:
        return x["raw"]
    r = book.rates.get(x["code"])
    label = book.components.get(x["code"], {}).get("label", "") if x["kind"] == ITEM else r.label if r else ""
    return {**{f: x[f] for f in ("date", "employee_no", "tool", "quantity", "price", "note", "day", "reason")},
            "code": label, "route": dict(r.route_list()).get(x["route"], "") if r else ""}


def build(book, staff, only=None):
    """The .xlsx. only = refused rows (production_bulk): the same sheets with just those, and what is wrong."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    from openpyxl.worksheet.datavalidation import DataValidation
    rates, shared = list(book.rates.values()), book.shared
    if not rates and staff:
        raise BulkError("Belum ada tarif yang dicatat per hari. Diatur HR di Pengaturan payroll → Tarif per satuan.")
    kinds = ([ENTRY] if rates else []) + ([FUEL] if shared else []) + ([] if staff else [ITEM])
    named, paid = book.people()
    people = sorted({e.pk: e for e in named + ([] if staff else paid)}.values(), key=lambda e: e.employee_no)
    routes = list(dict.fromkeys(name for r in shared for _, name in r.route_list()))
    tools, parts = book.tools(), list(book.components.values())
    units = [(r.label, "" if r.counted else r.entry_unit) for r in rates]

    wb = Workbook()
    k = wb.create_sheet("Karyawan")
    k.append(["No. Karyawan", "Nama"])
    for e in people:
        k.append([e.employee_no, e.full_name])
    k.column_dimensions["A"].width, k.column_dimensions["B"].width = 15, 30
    p = wb.create_sheet("Pilihan")
    lists = [("Jenis", [u[0] for u in units]), ("Satuan", [u[1] for u in units]), ("Rute", routes),
             ("Alat / kendaraan", tools), ("Komponen", [c["label"] for c in parts] if not staff else []),
             ("Jenis bagi hasil", [r.label for r in shared]), ("Hitung hari", ["1", "½", "0"] + (["2"] if any(r.extra_over is not None for r in rates) else []))]
    ref = {}
    for i, (title, values) in enumerate(lists, start=1):
        p.cell(row=1, column=i, value=title).font = Font(bold=True)
        for n, v in enumerate(values, start=2):
            p.cell(row=n, column=i, value=v)
        p.column_dimensions[L(i)].width = 30
        if values:
            ref[title] = f"Pilihan!${L(i)}$2:${L(i)}${len(values) + 1}"
    if people:
        ref["Karyawan"] = f"Karyawan!$A$2:$A${len(people) + 1}"

    for kind in kinds:
        ws = wb.create_sheet(NAMES[kind], kinds.index(kind))
        cols = [c for c in COLUMNS[kind] if not (c[0] == "route" and not shared) and not (c[0] == "price" and staff)
                and not (kind == FUEL and c[0] == "code" and len(shared) < 2)]
        if only is not None:
            cols = cols + [("problem", PROBLEM, "", 60)]
        at = {f: L(i) for i, (f, _, _, _) in enumerate(cols, start=1)}
        for i, (f, title, hint, width) in enumerate(cols, start=1):
            c = ws.cell(row=1, column=i, value=title)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="013D5A")
            c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            h = ws.cell(row=2, column=i, value=f"{HINT} {hint}" if i == 1 else hint)
            h.font, h.alignment = Font(italic=True, color="5B6B78", size=9), Alignment(wrap_text=True, vertical="top")
            ws.column_dimensions[L(i)].width = width
        ws.row_dimensions[1].height, ws.row_dimensions[2].height = 30, 40
        ws.freeze_panes = "A3"
        drop = {"employee_no": "Karyawan", "code": {ENTRY: "Jenis", FUEL: "Jenis bagi hasil", ITEM: "Komponen"}[kind],
                "route": "Rute", "tool": "Alat / kendaraan", "day": "Hitung hari"}
        for f, name in drop.items():
            if f not in at or name not in ref:
                continue
            strict = f not in ("tool", "day")                          # a new vehicle, or 0,5 instead of ½, may be typed
            dv = DataValidation(type="list", formula1=ref[name], allow_blank=True, showErrorMessage=strict,
                                errorTitle="Pilih dari daftar", error="Pilih salah satu dari daftar.")
            ws.add_data_validation(dv)
            dv.add(f"{at[f]}{FIRST_ROW}:{at[f]}{LAST_ROW}")
        rows = [x for x in only if x["kind"] == kind] if only is not None else []
        grey = Font(color="5B6B78")
        for r in range(FIRST_ROW, max(LAST_ROW, FIRST_ROW + len(rows)) + 1):
            no = f"{at['employee_no']}{r}"
            ws[f"{at['name']}{r}"] = f'=IF({no}="","",IFERROR(VLOOKUP({no},Karyawan!$A:$B,2,FALSE),"No. karyawan tidak dikenal"))'
            ws[f"{at['name']}{r}"].font = grey
            ws[no].number_format = "@"
            if "date" in at:
                ws[f"{at['date']}{r}"].number_format = "DD-MM-YYYY"
            if "day" in at:
                ws[f"{at['day']}{r}"].number_format = "@"              # "1/2" stays text, not 1 February
            if "unit" in at:
                j = f"{at['code']}{r}"
                ws[f"{at['unit']}{r}"] = f'=IF({j}="","",IFERROR(VLOOKUP({j},Pilihan!$A:$B,2,FALSE)&"",""))'
                ws[f"{at['unit']}{r}"].font = grey
        for r, x in enumerate(rows, start=FIRST_ROW):
            for f, v in _cells(x, book).items():
                if f in at and f not in ("name", "unit"):
                    ws[f"{at[f]}{r}"] = v if v != "" else None
            ws[f"{at['problem']}{r}"] = x["error"]
            ws[f"{at['problem']}{r}"].font = Font(color="B42318")

    g = wb.create_sheet("Petunjuk", len(kinds))
    for r, (text, bold) in enumerate(_guide(book, kinds), start=1):
        c = g.cell(row=r, column=1, value=text)
        c.font = Font(bold=bold, size=13 if r == 1 else 11, color="013D5A" if bold else "1A2733")
    g.column_dimensions["A"].width = 125
    del wb["Sheet"]
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _guide(book, kinds):
    out = [(f"Karyawan tidak tetap · {month_text(book.month)} ({book.start:%d-%m-%Y} s/d {book.end:%d-%m-%Y})", True), ("", False)]
    if ENTRY in kinds:
        out += [("Sheet «Catatan harian»: satu baris = satu pekerjaan satu orang pada satu tanggal.", True)]
        for r in book.rates.values():
            rule = D._rule_words(r)
            how = ("dihitung sendiri dari hari kerja; tulis hanya pengecualian lewat Hitung hari" if r.counted
                   else f"isi jumlah {r.entry_unit}" + (", pilih rutenya" if r.shared else "") + (", tulis alat / kendaraannya" if r.ask_tool else ""))
            a, b = r.span(book.start, book.end)                                                       # G48
            dates = f" Tanggal {a:%d-%m-%Y} s/d {b:%d-%m-%Y}." if r.calendar else ""
            out.append((f"- {r.label}: {how}{f' ({rule})' if rule else ''}.{dates}", False))
        out += [("Dua pekerjaan di tanggal yang sama = dua baris. SeeGaji menjumlahkan harinya.", False),
                ("Hitung hari hanya untuk pengecualian (mis. 1 trip dihitung 1 hari). Alasannya wajib ditulis.", False), ("", False)]
    if FUEL in kinds:
        out += [("Sheet «Isi solar»: setiap kali mengisi solar untuk kendaraan bagi hasil.", True), ("", False)]
    if ITEM in kinds:
        out += [("Sheet «Komponen gaji»: tambahan atau potongan sebulan yang bukan trip / jam, dalam rupiah.", True),
                ("Kasbon tidak di sini: catat di Payroll → Pinjaman & kasbon, supaya tidak terpotong dua kali.", False), ("", False)]
    return out + [
        ("Saat diunggah:", True),
        ("- SeeGaji menampilkan pratinjau dulu. Tidak ada yang tersimpan sebelum tombol Simpan ditekan.", False),
        ("- Baris yang salah dilewati dan bisa diunduh untuk diperbaiki. Baris yang benar tetap bisa disimpan.", False),
        ("- File yang sama boleh diunggah lagi: baris yang sudah ada dilewati, tidak dobel.", False),
        ("- Jumlah, rute atau kendaraan yang berbeda dari SeeGaji ditandai «berubah»: pilih ganti atau tambah.", False),
        ("- Baris yang dihapus dari file tidak terhapus di SeeGaji. Hapus satu per satu di Produksi.", False),
        ("- Payroll yang sudah dikunci tidak berubah.", False)]
