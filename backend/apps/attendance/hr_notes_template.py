# =============================================================================
# === backend/apps/attendance/hr_notes_template.py ===
# =============================================================================
"""
G28-4 (8 Des 2026) — Catatan HR: SeeGaji's own template, the same for every company.

Why: HR's notes about exceptions ("Feny belanja alat", "Mentari sakit, tanpa surat dokter", "UL") already exist when
the month ends; typing them day by day into SeeGaji took DKCB an evening per person. Each company's own Excel is not
adopted (multi-tenant: hundreds of layouts), so SeeGaji offers ONE template with dropdowns:

  Tanggal | No. Karyawan (dropdown) | Nama (filled in by Excel) | Apa yang terjadi (dropdown) | Jam masuk | Jam pulang |
  Lembur (dropdown: Bayar sesuai tap / Tidak dibayar) | Alasan

"Apa yang terjadi" lists the "Apa yang terjadi hari ini?" choices (G28-1) in plain words; each row is exactly one
answer in the day panel, checked by the same rules (day_resolve.apply) and saved the same way (same records, same
audit). One row per person per day; normal days need no row.

  GET  /api/hr/attendance/hr-notes/template/   the .xlsx (sheets: Catatan HR, Petunjuk, Karyawan, Pilihan)
  POST /api/hr/attendance/hr-notes/import/     multipart: file, commit=0|1, checksum
       commit=0: every row is applied inside a transaction that is rolled back: the rupiah before / after per row
                 and per person, and the rows that can't be saved with the reason. Nothing is saved.
       commit=1: the same, kept. checksum (sha256 of the file, from the preview) must match, so what is saved is
                 the file that was previewed. Rows that can't be saved are left out (the preview listed them).
  A row the box would refuse (a locked payroll, a day inside a longer period, a request waiting...) is refused with
  the same words. Two rows for the same person and day are both refused (which one is meant?).
"""
import hashlib
import io
import re
from datetime import date as Date, datetime, time, timedelta

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.organizations.permissions import OWN, IsCompanyStaff, is_staff, own_employee_id
from apps.organizations.money import NoMoneyForStaff                                   # G38-2

from . import day_resolve as R

SHEET = "Catatan HR"
HINT = "Petunjuk:"                       # the hint row under the titles starts with this; it is skipped on import
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 3000
FIRST_ROW, LAST_ROW = 3, 3002            # data rows the dropdowns cover

COLUMNS = [                              # (field, title, hint, width)
    ("date", "Tanggal", "DD-MM-YYYY", 13),
    ("employee_no", "No. Karyawan", "pilih dari daftar", 15),
    ("name", "Nama", "terisi sendiri", 26),
    ("what", "Apa yang terjadi", "pilih dari daftar", 40),
    ("clock_in", "Jam masuk", "HH:MM, hanya untuk «Kerja biasa, jam mesin salah»", 12),
    ("clock_out", "Jam pulang", "HH:MM; lebih awal dari masuk = besok pagi", 12),
    ("lembur", "Lembur", "kosong = bayar sesuai tap", 20),
    ("reason", "Alasan", "wajib, kecuali «Biarkan sesuai aturan»", 44),
]
TITLES = {f: t for f, t, _, _ in COLUMNS}

# "Apa yang terjadi": label -> the day_resolve answer (choice, leave_kind, leave_length, mc)
WHAT = [
    ("Biarkan sesuai aturan", R.RULE, "", R.FULL, ""),
    ("Kerja biasa, jam mesin salah (isi jam)", R.TIMES, "", R.FULL, ""),
    ("Ada alasan, jangan dipotong", R.FORGIVE, "", R.FULL, ""),
    ("Tugas luar", R.AWAY, "", R.FULL, ""),
    ("Cuti tahunan 1 hari", R.LEAVE, R.ANNUAL, R.FULL, ""),
    ("Cuti tahunan ½ hari", R.LEAVE, R.ANNUAL, R.HALF, ""),
    ("Izin tanpa upah (UL) 1 hari", R.LEAVE, R.UNPAID, R.FULL, ""),
    ("Izin tanpa upah (UL) ½ hari", R.LEAVE, R.UNPAID, R.HALF, ""),
    ("Sakit, ada surat dokter", R.LEAVE, R.SICK, R.FULL, R.MC_OK),
    ("Sakit, tanpa surat dokter", R.LEAVE, R.SICK, R.FULL, R.MC_NONE),
    ("Salah tap / bukan dia", R.WRONG, "", R.FULL, ""),
]
LEMBUR_PAY, LEMBUR_NONE = "Bayar sesuai tap", "Tidak dibayar"


class FileError(Exception):
    pass


# ── pure: reading cells (no database) ───────────────────────────────────────────────────────────────────────────

def key(text):
    """'Cuti tahunan ½ hari' == 'cuti tahunan 1/2 hari' == 'CUTI TAHUNAN SETENGAH HARI'."""
    t = str(text or "").lower().replace("½", " setengah ").replace("1/2", " setengah ")
    return re.sub(r"[^a-z0-9]", "", t)


WHAT_BY_KEY = {key(label): (label, choice, kind, length, mc) for label, choice, kind, length, mc in WHAT}
# G33-2: files made with an older template keep working, and so does what HR writes in their own book
OTHER_WORDS = {
    "Izin tanpa upah (UL) 1 hari": ("Izin tanpa upah 1 hari", "UL", "UL 1 hari", "1 hari UL"),
    "Izin tanpa upah (UL) ½ hari": ("Izin tanpa upah ½ hari", "UL ½ hari", "½ hari UL"),
}
for _label, _words in OTHER_WORDS.items():
    WHAT_BY_KEY.update({key(w): WHAT_BY_KEY[key(_label)] for w in _words})


def to_text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def to_date(v):
    """A date cell: an Excel date, a serial number, or DD-MM-YYYY / DD/MM/YYYY / YYYY-MM-DD text."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, Date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:
        return Date(1899, 12, 30) + timedelta(days=int(v))
    text = to_text(v)
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError("Tanggal tidak dikenal (tulis DD-MM-YYYY).")


def to_time(v):
    """A time cell: an Excel time, a fraction of a day, or 'HH:MM' / 'HH.MM' text. None when empty."""
    if v is None or to_text(v) == "":
        return None
    if isinstance(v, datetime):
        return v.time().replace(second=0, microsecond=0)
    if isinstance(v, time):
        return v.replace(second=0, microsecond=0)
    if isinstance(v, (int, float)) and 0 <= v < 1:
        minutes = round(v * 24 * 60)
        return time(minutes // 60 % 24, minutes % 60)
    m = re.match(r"^(\d{1,2})[:.](\d{2})(?::\d{2})?$", to_text(v))
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return time(int(m.group(1)), int(m.group(2)))
    raise ValueError("Jam tidak dikenal (tulis HH:MM, mis. 17:30).")


def to_lembur(v):
    """None = pay what the taps show, 0 = none."""
    k = key(v)
    if not k or k in (key(LEMBUR_PAY), "bayar", "ya"):
        return None
    if k in (key(LEMBUR_NONE), "tidak", "tidakdibayar", "no"):
        return 0
    raise ValueError(f"Lembur: pilih «{LEMBUR_PAY}» atau «{LEMBUR_NONE}» (atau kosongkan).")


def find_header(rows):
    """(header row index, {field: column index}) — the first of the first 10 rows naming the three key columns."""
    wanted = {key(t): f for f, t, _, _ in COLUMNS}
    for i, r in enumerate(rows[:10]):
        cols = {}
        for j, cell in enumerate(r or []):
            f = wanted.get(key(cell))
            if f and f not in cols:
                cols[f] = j
        if {"date", "employee_no", "what"} <= set(cols):
            return i, cols
    raise FileError("Baris judul tidak ditemukan. Gunakan template Catatan HR dari SeeGaji "
                    "(kolom Tanggal, No. Karyawan dan Apa yang terjadi).")


def parse_rows(rows):
    """[{row, date, employee_no, label, choice, leave_kind, leave_length, mc, clock_in, clock_out, overtime, reason,
    error}] — row = the Excel row number; error = what's wrong with the cells (None when they read fine). Empty rows
    and the hint row are skipped; two rows for the same person and day are both marked."""
    h, cols = find_header(rows)

    def cell(r, f):
        j = cols.get(f)
        return r[j] if j is not None and j < len(r) else None

    out = []
    for n, r in enumerate(rows[h + 1:], start=h + 2):
        r = list(r or [])
        if not any(to_text(cell(r, f)) for f in ("date", "employee_no", "what", "reason")):
            continue
        if to_text(cell(r, "date")).startswith(HINT):
            continue
        item = {"row": n, "date": None, "employee_no": to_text(cell(r, "employee_no")), "label": to_text(cell(r, "what")),
                "choice": "", "leave_kind": "", "leave_length": R.FULL, "mc": "", "clock_in": None, "clock_out": None,
                "overtime": None, "reason": to_text(cell(r, "reason"))[:500], "error": None}
        try:
            item["date"] = to_date(cell(r, "date"))
            if not item["employee_no"]:
                raise ValueError("No. Karyawan kosong.")
            what = WHAT_BY_KEY.get(key(item["label"]))
            if what is None:
                raise ValueError("«Apa yang terjadi» kosong atau tidak ada di daftar. Pilih dari daftar.")
            item["label"], item["choice"], item["leave_kind"], item["leave_length"], item["mc"] = what
            item["clock_in"], item["clock_out"] = to_time(cell(r, "clock_in")), to_time(cell(r, "clock_out"))
            item["overtime"] = to_lembur(cell(r, "lembur"))
        except ValueError as err:
            item["error"] = str(err)
        out.append(item)
    seen = {}
    for it in out:
        if it["error"] or it["date"] is None:
            continue
        k = (key(it["employee_no"]), it["date"])
        if k in seen:
            first = seen[k]
            first["error"] = first["error"] or f"Ada baris lain untuk orang dan tanggal yang sama (baris {it['row']})."
            it["error"] = f"Ada baris lain untuk orang dan tanggal yang sama (baris {first['row']})."
        else:
            seen[k] = it
    return out


# ── the file ────────────────────────────────────────────────────────────────────────────────────────────────────

def read_rows(filename, data):
    name = (filename or "").lower()
    if data[:2] != b"PK" and name.endswith((".xls", ".xlsx")):
        raise FileError("File Excel tidak bisa dibuka. Simpan sebagai .xlsx (Excel: Save As → Excel Workbook).")
    if data[:2] == b"PK":                                  # an .xlsx is a zip
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise FileError("File Excel tidak bisa dibuka. Pastikan formatnya .xlsx.")
        ws = wb[SHEET] if SHEET in wb.sheetnames else wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    import csv
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(io.StringIO(text), dialect))


def build_template(org):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from apps.employees.models import Employee

    since = timezone.localdate() - timedelta(days=90)
    people = list(Employee.objects.filter(organization=org).exclude(end_date__lt=since)
                  .order_by("employee_no").values_list("employee_no", "full_name"))

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    col = {f: get_column_letter(i) for i, (f, _, _, _) in enumerate(COLUMNS, start=1)}
    for i, (f, title, hint, width) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=i, value=title)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="013D5A")
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        h = ws.cell(row=2, column=i, value=(HINT + " " + hint) if i == 1 else hint)
        h.font = Font(italic=True, color="5B6B78", size=9)
        h.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[1].height = 30
    ws.row_dimensions[2].height = 40
    ws.freeze_panes = "A3"

    k = wb.create_sheet("Karyawan")
    k.append(["No. Karyawan", "Nama"])
    for no, name in people:
        k.append([no, name])
    k.column_dimensions["A"].width, k.column_dimensions["B"].width = 15, 30
    p = wb.create_sheet("Pilihan")
    p.append(["Apa yang terjadi", "Lembur"])
    for i, (label, *_rest) in enumerate(WHAT, start=2):
        p.cell(row=i, column=1, value=label)
    p.cell(row=2, column=2, value=LEMBUR_PAY)
    p.cell(row=3, column=2, value=LEMBUR_NONE)
    p.column_dimensions["A"].width, p.column_dimensions["B"].width = 40, 20

    last_person = max(2, len(people) + 1)
    lists = {
        "employee_no": f"Karyawan!$A$2:$A${last_person}",
        "what": f"Pilihan!$A$2:$A${len(WHAT) + 1}",
        "lembur": "Pilihan!$B$2:$B$3",
    }
    for f, ref in lists.items():
        dv = DataValidation(type="list", formula1=ref, allow_blank=True, showErrorMessage=True,
                            errorTitle="Pilih dari daftar", error="Pilih salah satu dari daftar.")
        ws.add_data_validation(dv)
        dv.add(f"{col[f]}{FIRST_ROW}:{col[f]}{LAST_ROW}")
    for r in range(FIRST_ROW, LAST_ROW + 1):
        ws[f"{col['date']}{r}"].number_format = "DD-MM-YYYY"
        ws[f"{col['clock_in']}{r}"].number_format = "HH:MM"
        ws[f"{col['clock_out']}{r}"].number_format = "HH:MM"
        ws[f"{col['name']}{r}"] = (f'=IF({col["employee_no"]}{r}="","",IFERROR(VLOOKUP({col["employee_no"]}{r},'
                                   f'Karyawan!$A:$B,2,FALSE),"No. karyawan tidak dikenal"))')
        ws[f"{col['name']}{r}"].font = Font(color="5B6B78")

    g = wb.create_sheet("Petunjuk", 1)
    lines = [
        ("Catatan HR — template SeeGaji", True),
        ("", False),
        ("Untuk apa: hari-hari yang punya alasan (tugas luar, cuti, izin, sakit, lupa finger, terlambat karena tugas).", False),
        ("Hari yang biasa saja TIDAK perlu ditulis: SeeGaji menghitungnya sesuai aturan perusahaan.", False),
        ("", False),
        ("Cara mengisi (sheet «Catatan HR», mulai baris 3):", True),
        ("1. Satu baris = satu orang pada satu tanggal.", False),
        ("2. No. Karyawan dan «Apa yang terjadi» dipilih dari daftar (klik sel, lalu panah kecil). Nama terisi sendiri.", False),
        ("3. Alasan wajib (mis. «Belanja alat TMS», «UL», «Antar orang tua»), kecuali «Biarkan sesuai aturan».", False),
        ("4. Jam masuk / pulang hanya untuk «Kerja biasa, jam mesin salah». Pulang lebih awal dari masuk = besok pagi.", False),
        ("5. Lembur: kosong = dibayar sesuai tap (untuk yang berhak lembur). «Tidak dibayar» = tidak ada lembur hari itu.", False),
        ("", False),
        ("Pilihan «Apa yang terjadi»:", True),
        ("Biarkan sesuai aturan — hari itu dihitung sesuai aturan (tandai sudah ditinjau).", False),
        ("Kerja biasa, jam mesin salah (isi jam) — jam dari HR menggantikan jam mesin.", False),
        ("Ada alasan, jangan dipotong — terlambat / pulang cepat / tap sekali tidak dipotong; lembur dan uang makan tetap.", False),
        ("Tugas luar — dihitung hadir penuh (belanja, antar dokumen); tanpa lembur dan uang makan otomatis.", False),
        ("Cuti tahunan 1 hari / ½ hari — dibayar, memakai sisa cuti.", False),
        ("Izin tanpa upah (UL) 1 hari / ½ hari — dipotong 1 / ½ hari.", False),
        ("Sakit, ada surat dokter — dibayar. Sakit, tanpa surat dokter — tidak dibayar.", False),
        ("Salah tap / bukan dia — tap hari itu diabaikan (tidak hadir).", False),
        ("", False),
        ("Saat diunggah:", True),
        ("- SeeGaji menampilkan pratinjau dulu: rupiah tiap baris sebelum → sesudah, per orang, dan baris yang ditolak beserta alasannya.", False),
        ("- Tidak ada yang tersimpan sebelum HR menekan Simpan. Baris yang ditolak dilewati.", False),
        ("- Mengunggah lagi untuk hari yang sama menggantikan catatan sebelumnya (mis. setelah membetulkan salah isi).", False),
        ("- Payroll yang sudah dikunci tidak berubah.", False),
    ]
    for r, (text, bold) in enumerate(lines, start=1):
        c = g.cell(row=r, column=1, value=text)
        c.font = Font(bold=bold, size=13 if r == 1 else 11, color="013D5A" if bold else "1A2733")
    g.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── checking and saving ─────────────────────────────────────────────────────────────────────────────────────────

class _DryRun(Exception):
    pass


def run(org, user, items, commit, filename="", own_employee=None):
    """Apply every row (each in its own savepoint), read the days before / after from the payroll's own count, and
    roll everything back unless commit. -> the answer's rows / people / counts.
    G38-2: own_employee (a Staf HR's own employee id): their own rows are refused, HR decides those."""
    from apps.employees.models import Employee

    by_no = {key(e.employee_no): e for e in Employee.objects.filter(organization=org).select_related("default_shift")}
    for it in items:
        it["emp"] = None
        if not it["error"]:
            it["emp"] = by_no.get(key(it["employee_no"]))
            if it["emp"] is None:
                it["error"] = f"No. Karyawan «{it['employee_no']}» tidak ada di SeeGaji."
            elif own_employee and str(it["emp"].id) == own_employee:                         # G38-2
                it["error"] = OWN
    todo = sorted((it for it in items if not it["error"]), key=lambda it: (it["date"], it["row"]))

    def periods():
        """{(employee id, period start): (emp, start, end)} for the rows to apply."""
        out = {}
        for it in todo:
            _, start, end = R._period(org, it["date"])
            out[(it["emp"].id, start)] = (it["emp"], start, end)
            it["_period"] = (it["emp"].id, start)
        return out

    def snapshot(groups):
        return {g: R.period_effects(org, emp, start, end) for g, (emp, start, end) in groups.items()}

    result = {}
    try:
        with transaction.atomic():
            groups = periods()
            before = snapshot(groups)
            for it in todo:
                v = {"choice": it["choice"], "reason": it["reason"], "clock_in": it["clock_in"],
                     "clock_out": it["clock_out"], "overtime": it["overtime"], "leave_kind": it["leave_kind"],
                     "leave_length": it["leave_length"], "mc": it["mc"]}
                try:
                    with transaction.atomic():
                        it["notes"] = R.apply(org, user, it["emp"], it["date"], v)
                except R.Refused as err:
                    it["error"] = err.message
            after = snapshot(groups)
            result = _answer(items, before, after)
            if commit:
                record_audit(organization=org, actor=user, action="attendance.hr_notes_import", target=org,
                             summary=f"Catatan HR diimpor: {result['counts']['saved']} baris, "
                                     f"{result['counts']['people']} orang ({filename})",
                             after={"file": filename, **result["counts"]})
            else:
                raise _DryRun()
    except _DryRun:
        pass
    return result


def _answer(items, before, after):
    rows, people = [], {}
    for it in sorted(items, key=lambda it: it["row"]):
        out = {"row": it["row"], "date": it["date"].isoformat() if it["date"] else None,
               "employee_no": it["emp"].employee_no if it.get("emp") else it["employee_no"],
               "name": it["emp"].full_name if it.get("emp") else "",
               "what": it["label"], "reason": it["reason"], "ok": not it["error"], "message": it["error"]}
        if not it["error"]:
            iso = it["date"].isoformat()
            b = before[it["_period"]].get(iso) or R.EMPTY_EFFECT
            a = after[it["_period"]].get(iso) or R.EMPTY_EFFECT
            delta = int(a["rupiah"]) - int(b["rupiah"])
            out.update(before=b["rupiah"], after=a["rupiah"], delta=str(delta), before_label=b["status_label"],
                       after_label=a["status_label"], consequences=R.consequences(b, a) + it.get("notes", []))
            p = people.setdefault(it["emp"].id, {"employee_no": it["emp"].employee_no, "name": it["emp"].full_name,
                                                 "rows": 0, "before": 0, "after": 0})
            p["rows"] += 1
            p["before"] += int(b["rupiah"])
            p["after"] += int(a["rupiah"])
        rows.append(out)
    people_list = sorted(people.values(), key=lambda p: p["employee_no"])
    for p in people_list:
        p["delta"] = str(p["after"] - p["before"])
        p["before"], p["after"] = str(p["before"]), str(p["after"])
    ok = sum(1 for r in rows if r["ok"])
    tb = sum(int(p["before"]) for p in people_list)
    ta = sum(int(p["after"]) for p in people_list)
    return {"rows": rows, "people": people_list,
            "counts": {"rows": len(rows), "saved": ok, "refused": len(rows) - ok, "people": len(people_list)},
            "total_before": str(tb), "total_after": str(ta), "delta": str(ta - tb)}


class HrNotesTemplateView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyStaff]                                      # G38-2: Staf HR too, no money

    def get(self, request):
        resp = HttpResponse(build_template(request.hr_org),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = 'attachment; filename="Template_Catatan_HR_SeeGaji.xlsx"'
        return resp


class HrNotesImportView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyStaff]                                      # G38-2: Staf HR too, no money
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        f = request.FILES.get("file")
        commit = str(request.data.get("commit")) in ("1", "true", "True")
        try:
            if f is None:
                raise FileError("Pilih file Catatan HR (.xlsx).")
            if f.size > MAX_BYTES:
                raise FileError("File terlalu besar (maks. 5 MB).")
            data = f.read()
            checksum = hashlib.sha256(data).hexdigest()
            if commit and request.data.get("checksum") != checksum:
                raise FileError("File ini berbeda dari yang dipratinjau. Unggah ulang dan periksa pratinjaunya dulu.")
            items = parse_rows(read_rows(f.name, data))
        except FileError as err:
            return Response({"success": False, "message": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        if not items:
            return Response({"success": False, "message": "Tidak ada baris yang diisi di sheet «Catatan HR»."},
                            status=status.HTTP_400_BAD_REQUEST)
        if len(items) > MAX_ROWS:
            return Response({"success": False, "message": f"Maksimal {MAX_ROWS} baris per unggahan."},
                            status=status.HTTP_400_BAD_REQUEST)
        result = run(request.hr_org, request.user, items, commit, f.name, own_employee=own_employee_id(request))
        if is_staff(request):             # G38-2: "before" / "after" here are rupiah (their names don't say so)
            for x in result.get("rows", []) + result.get("people", []):
                x.pop("before", None)
                x.pop("after", None)
            result.pop("total_before", None)
            result.pop("total_after", None)
        return Response({"success": True, "file": f.name, "checksum": checksum, "saved": commit, **result})
