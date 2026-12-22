# =============================================================================
# === backend/apps/payroll/loan_book.py ===
# =============================================================================
"""
G40-1 (22 Des 2026) — Payroll → Pinjaman & kasbon → "Upload buku pinjaman".

Anthony (DKCB, 22 Des): "bisa tidak buku pinjaman dlm excel kita upload, Pak Chris?" DKCB keeps one sheet per month
("Pinjaman bulanan": Nama | Sisa Pinjaman Lama | Pengajuan | Di Setujui | Total Pinjaman | Total Jumlah di Potong |
Sisa Pinjaman Terbaru | NOTES). Other companies keep other books, so nothing here is DKCB-only:

  1. READ   any .xlsx / .xls / .csv. The sheet and the header row are found by the column titles (FIELDS: several
            names per field, exact after normalising). A title SeeGaji doesn't know is picked once by HR ("Pilih
            kolom") and may be remembered per company (PayrollSettings.loan_book_columns, by title, so moving a
            column doesn't matter). Pay, NIK, bank columns are never read: only the fields below are.
  2. KIND   "monthly" = a book of one month (has Sisa lama + Dipotong): the month comes from the sheet title or the
            file name. Not yet paid (default unless that month's payroll is locked or older than the oldest draft):
            Sisa lama = loans running into that month, Disetujui = that month's new kasbon/loan, Dipotong = that
            month's deduction. Already paid: only Sisa terbaru is carried, from the next month on.
            "balance" = a list of what is still owed (SeeGaji's own template too): Sisa + Potongan per bulan, from
            the month HR picks (default: the oldest draft payroll).
  3. PLAN   per person, compared with what SeeGaji already has at that month (start month M):
            running loans (started before M, still owed at M) and new ones (starting in M). Equal -> "sama". SeeGaji
            has none -> "baru" (a loan is created). Exactly one running loan, different -> "berubah" (its amount is
            set so that what is owed at M is the book's figure; 0 = lunas). Anything SeeGaji can't decide alone
            (two running loans, a different kasbon already there, a locked payroll after M) -> "cek": nothing is
            changed for that person, HR does it on the loan page. A "Pinjaman" item typed by hand in M's draft
            payroll is replaced by the book (it would be deducted twice).
  4. SAVE   only what the preview showed: the same file (checksum) and the same choices. One LoanBookUpload keeps
            every change, so the latest upload can be undone while nothing it touched was locked or changed since.

Everything is for one company: employees and loans are always filtered by the organization.
"""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Sum

from . import loans as L

ZERO = Decimal("0")
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLS = 40
MAX_SHEETS = 60
HEAD_SCAN = 30                    # the header row is looked for in the first rows of a sheet
TEMPLATE_SHEET = "Buku pinjaman"


class BookError(Exception):
    pass


# (key, what HR reads in "Pilih kolom", titles recognised by themselves, most specific first). Exact match after
# norm(): "Sisa" never takes "Sisa Pinjaman Lama".
FIELDS = [
    ("employee_no", "No. karyawan", ["no karyawan", "nomor karyawan", "no induk karyawan", "no induk", "nomor induk",
                                     "id karyawan", "kode karyawan", "employee no", "employee id", "nip"]),
    ("name", "Nama", ["nama", "nama karyawan", "karyawan", "nama pegawai", "pegawai", "name", "employee name"]),
    ("old", "Sisa pinjaman lama (awal bulan buku)", ["sisa pinjaman lama", "sisa lama", "pinjaman lama", "saldo awal",
                                                     "sisa bulan lalu", "saldo bulan lalu"]),
    ("asked", "Pengajuan", ["pengajuan", "diajukan", "jumlah pengajuan", "jumlah diajukan"]),
    ("approved", "Disetujui bulan itu (kasbon / pinjaman baru)", ["di setujui", "disetujui", "jumlah disetujui",
                                                                  "approved", "kasbon bulan ini", "pinjaman baru"]),
    ("deducted", "Dipotong bulan itu", ["total jumlah di potong", "jumlah di potong", "total di potong", "di potong",
                                        "dipotong", "jumlah dipotong", "total dipotong", "potongan bulan ini"]),
    ("remaining", "Sisa yang harus dibayar", ["sisa yang harus dibayar", "sisa pinjaman terbaru", "sisa terbaru",
                                              "sisa pinjaman", "sisa", "saldo", "saldo akhir", "sisa hutang",
                                              "saldo hutang", "sisa kasbon"]),
    ("installment", "Potongan per bulan", ["potongan per bulan", "potong per bulan", "potongan bulanan",
                                           "angsuran per bulan", "cicilan per bulan", "angsuran", "cicilan",
                                           "cicilan bln", "potongan bln", "angsuran bln"]),
    ("note", "Catatan", ["notes", "note", "catatan", "keterangan", "ket"]),
]
FIELD_KEYS = [k for k, _, _ in FIELDS]
MONEY = ("old", "asked", "approved", "deducted", "remaining", "installment")

_MONTHS = {"januari": 1, "january": 1, "jan": 1, "februari": 2, "february": 2, "feb": 2, "pebruari": 2, "maret": 3,
           "march": 3, "mar": 3, "april": 4, "apr": 4, "mei": 5, "may": 5, "juni": 6, "june": 6, "jun": 6, "juli": 7,
           "july": 7, "jul": 7, "agustus": 8, "august": 8, "agu": 8, "agt": 8, "aug": 8, "agus": 8, "september": 9,
           "sept": 9, "sep": 9, "oktober": 10, "october": 10, "okt": 10, "oct": 10, "november": 11, "nopember": 11,
           "nov": 11, "desember": 12, "december": 12, "des": 12, "dec": 12}
_MONTH_RE = re.compile(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")[\s\-_.']*(20\d\d)\b")


def norm(v):
    s = re.sub(r"[^0-9a-z]+", " ", str(v if v is not None else "").lower())
    return " ".join(s.split())


def letter(i):
    s, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def month_in(text):
    m = _MONTH_RE.search(str(text or "").lower())
    return date(int(m.group(2)), _MONTHS[m.group(1)], 1) if m else None


def money(v):
    """-> (Decimal or None, ok). Excel numbers, "1.500.000", "Rp 1.500.000", "-" (= 0). Negative is not ok."""
    if v is None:
        return None, True
    if isinstance(v, bool):
        return None, False
    if isinstance(v, (int, float, Decimal)):
        d = Decimal(str(v))
    else:
        s = str(v).strip().lower().replace("rp", "").replace(" ", "")
        if s in ("", "-", "--", "—"):
            return (None if s == "" else ZERO), True
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):           # 1.500.000 / 1.500.000,00
            s = s.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):         # 1,500,000
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
        try:
            d = Decimal(s)
        except InvalidOperation:
            return None, False
    if d < 0 or d > Decimal("999999999999"):
        return None, False
    return d.quantize(Decimal("1")), True                         # whole rupiah


# ----------------------------------------------------------------------------------------------- 1. reading

def read_book(filename, data):
    """-> [(sheet name, [row lists])], only the first MAX_ROWS rows and MAX_COLS columns of each sheet."""
    name = (filename or "").lower()
    if len(data) > MAX_BYTES:
        raise BookError("File terlalu besar (maks. 5 MB).")
    if data[:2] == b"PK":                                              # .xlsx
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise BookError("File Excel tidak bisa dibuka. Pastikan formatnya .xlsx atau .xls.")
        out = []
        for ws in wb.worksheets[:MAX_SHEETS]:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            rows = [list(r) for r in ws.iter_rows(max_row=MAX_ROWS + HEAD_SCAN, max_col=MAX_COLS, values_only=True)]
            out.append((ws.title, rows))
        wb.close()
        return out
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":                 # .xls (old Excel)
        import xlrd
        try:
            wb = xlrd.open_workbook(file_contents=data)
        except Exception:
            raise BookError("File Excel tidak bisa dibuka. Simpan sebagai .xlsx (Excel: Save As → Excel Workbook).")
        out = []
        for sh in wb.sheets()[:MAX_SHEETS]:
            if getattr(sh, "visibility", 0) != 0:
                continue
            rows = []
            for r in range(min(sh.nrows, MAX_ROWS + HEAD_SCAN)):
                row = []
                for c in range(min(sh.ncols, MAX_COLS)):
                    cell = sh.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate_as_datetime(cell.value, wb.datemode))
                        except Exception:
                            row.append(cell.value)
                    elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        row.append(None)
                    else:
                        row.append(cell.value)
                rows.append(row)
            out.append((sh.name, rows))
        return out
    if name.endswith((".xls", ".xlsx")):
        raise BookError("File Excel tidak bisa dibuka. Simpan sebagai .xlsx (Excel: Save As → Excel Workbook).")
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
    rows = [r[:MAX_COLS] for r in csv.reader(io.StringIO(text), dialect)][:MAX_ROWS + HEAD_SCAN]
    return [((filename or "CSV")[:100], rows)]


def _titles(row):
    return [norm(v) for v in (row or [])[:MAX_COLS]]


def map_header(row, remembered=None):
    """-> {field: column index} for one candidate header row. Remembered titles (this company's choice) first."""
    titles, used, out = _titles(row), set(), {}
    for key, _, names in FIELDS:
        wanted = ([remembered[key]] if remembered and remembered.get(key) else []) + names
        for t in wanted:
            hit = next((i for i, x in enumerate(titles) if x and x == t and i not in used), None)
            if hit is not None:
                out[key] = hit
                used.add(hit)
                break
    return out


def _score(cols):
    if "name" not in cols and "employee_no" not in cols:
        return 0
    return len(cols) + (3 if any(k in cols for k in ("remaining", "old")) else 0)


def find_header(rows, remembered=None):
    best = (0, None, {})
    for i, row in enumerate(rows[:HEAD_SCAN]):
        cols = map_header(row, remembered)
        s = _score(cols)
        if s > best[0]:
            best = (s, i, cols)
    return best


def pick_sheet(sheets, remembered=None):
    """-> index of the sheet whose header is recognised best (a name with pinjam/kasbon/hutang wins a tie)."""
    best, best_i = (-1, -1), 0
    for i, (title, rows) in enumerate(sheets):
        s = find_header(rows, remembered)[0]
        hint = 1 if re.search(r"pinjam|kasbon|hutang|utang|loan|angsur|cicil", title.lower()) else 0
        if (s, hint) > best:
            best, best_i = (s, hint), i
    return best_i


def kind_of(cols):
    if "old" in cols and "deducted" in cols:
        return "monthly"
    if "remaining" in cols:
        return "balance"
    return None


def detect_month(rows, header_row, filename):
    for row in rows[:max(header_row or 0, 1)][:HEAD_SCAN]:
        for v in row or []:
            if isinstance(v, (datetime, date)):
                return date(v.year, v.month, 1)
            d = month_in(v)
            if d:
                return d
    return month_in(re.sub(r"[_\-.]+", " ", filename or ""))


def data_rows(rows, header_row, cols):
    """-> [{"row": excel row number, field: raw value...}]; empty rows, total rows (no name) and the template's hint
    row are left out."""
    out = []
    for i in range(header_row + 1, min(len(rows), header_row + 1 + MAX_ROWS)):
        r = rows[i] or []
        get = (lambda k: r[cols[k]] if k in cols and cols[k] < len(r) else None)
        name = str(get("name") or "").strip()
        no = str(get("employee_no") or "").strip()
        if isinstance(get("employee_no"), float) and get("employee_no").is_integer():
            no = str(int(get("employee_no")))
        if not name and not no:
            continue                                                   # an empty row or the SUM row
        if name.lower().startswith(("petunjuk", "total", "jumlah")) and not no:
            continue
        x = {"row": i + 1, "name": name, "employee_no": no}
        for k in MONEY + ("note",):
            x[k] = get(k)
        out.append(x)
    return out


# ----------------------------------------------------------------------------------------------- matching people

def _tokens(s):
    return [t for t in norm(s).split() if t]


def _near(a, b):
    """One letter typed differently in a long word: "Hutasoid" = "Hutasoit"."""
    if len(a) < 5 or len(b) < 5 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return any(s == l[:i] + l[i + 1:] for i in range(len(l)))


def _same_person(book, emp):
    """Every word of the shorter name is in the longer one; one letter = an initial ("M" = "Muhammad"); a long word
    may differ by one letter."""
    a, b = _tokens(book), _tokens(emp)
    if not a or not b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if not any(len(t) >= 3 for t in short):
        return False
    return all(any(t == u or (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)) or _near(t, u)
                   for u in long_) for t in short)


class People:
    def __init__(self, org):
        from apps.employees.models import Employee
        self.all = list(Employee.objects.filter(organization=org).only("id", "employee_no", "full_name", "end_date")
                        .order_by("full_name"))
        self.by_id = {str(e.id): e for e in self.all}
        self.by_no, self.by_name = {}, {}
        for e in self.all:
            self.by_no.setdefault(norm(e.employee_no), []).append(e)
            self.by_name.setdefault(norm(e.full_name), []).append(e)

    @staticmethod
    def _prefer_active(found):
        if len(found) > 1:
            active = [e for e in found if e.end_date is None or e.end_date >= date.today()]
            if len(active) == 1:
                return active
        return found

    def match(self, no, name):
        """-> (employee or None, how: "no" | "exact" | "mirip" | "ambiguous" | "none", candidates)"""
        if no:
            found = self.by_no.get(norm(no), [])
            if len(found) == 1:
                return found[0], "no", []
        if name:
            found = self._prefer_active(self.by_name.get(norm(name), []))
            if len(found) == 1:
                return found[0], "exact", []
            if len(found) > 1:
                return None, "ambiguous", found
            found = self._prefer_active([e for e in self.all if _same_person(name, e.full_name)])
            if len(found) == 1:
                return found[0], "mirip", []
            if found:
                return None, "ambiguous", found[:8]
        return None, "none", []


def person(e):
    return {"id": str(e.id), "employee_no": e.employee_no, "full_name": e.full_name}


# ----------------------------------------------------------------------------------------------- SeeGaji today

def paid_before_month(loan, month):
    from .models import PayRunItem
    return (PayRunItem.objects.filter(loan=loan, line__run__period_end__lt=month)
            .aggregate(s=Sum("amount"))["s"] or ZERO)


class Existing:
    """One employee's active loans seen from pay month M."""
    def __init__(self, org, employee, month):
        from .models import EmployeeLoan, PayRunItem
        self.running, self.new, self.later = [], [], []
        for loan in EmployeeLoan.objects.filter(organization=org, employee=employee,
                                                status=EmployeeLoan.Status.ACTIVE).order_by("start_month", "created_at"):
            if loan.start_month > month:
                self.later.append(loan)
            elif loan.start_month == month:
                self.new.append(loan)
            else:
                paid = paid_before_month(loan, month)
                if loan.amount - paid > 0:
                    self.running.append((loan, loan.amount - paid, paid))
        self.owed_running = sum((b for _, b, _ in self.running), ZERO)
        self.owed_new = sum((l.amount for l in self.new), ZERO)
        self.typed = list(PayRunItem.objects.filter(
            organization=org, line__employee=employee, code=L.CODE, loan__isnull=True,
            line__run__period_end__year=month.year, line__run__period_end__month=month.month,
            line__run__status="draft").select_related("line__run"))

    def deduction(self):
        """What SeeGaji would deduct in M from these loans (the usual instalment, at most what is owed)."""
        d = sum((min(l.installment, b) for l, b, _ in self.running), ZERO)
        return d + sum((min(l.installment, l.amount) for l in self.new), ZERO)


# ----------------------------------------------------------------------------------------------- 3. planning

def rp(v):
    return L.rp(v)


class Settings:
    """What the upload is about: kind, the book's month, paid or not, and M (the first pay month that changes)."""
    def __init__(self, kind, book_month, paid, start_month, origin=None):
        self.kind, self.book_month, self.paid, self.start = kind, book_month, paid, start_month
        self.origin = origin            # {loan id: "phone" | "book_running" | "book_new"}; others = typed by HR


def origins(org):
    """Where the company's loans came from, for telling a running loan from a month's new kasbon."""
    from .models import KasbonRequest, LoanBookUpload
    out = {str(i): "phone" for i in KasbonRequest.objects.filter(organization=org, loan__isnull=False)
           .values_list("loan_id", flat=True)}
    for u in LoanBookUpload.objects.filter(organization=org, undone_at__isnull=True).only("changes"):
        for c in u.changes or []:
            if c.get("t") == "create":
                out[c["loan"]] = "book_running" if c.get("kind") == "running" else "book_new"
    return out


def plan_row(x, s, people, org, choice):
    """-> dict for the preview, with "do": the changes to make (empty unless status is baru / berubah)."""
    out = {"row": x["row"], "file": {"name": x["name"], "employee_no": x["employee_no"],
                                       "note": str(x.get("note") or "").strip()[:200]},
           "employee": None, "match": "none", "candidates": [], "status": "", "text": "", "warnings": [],
           "needs": [], "do": [], "seegaji": None, "book": None}
    vals, bad = {}, []
    for k in MONEY:
        v, ok = money(x.get(k))
        vals[k] = v
        out["file"][k] = str(v) if v is not None else None
        if not ok:
            bad.append(k)
    choice = choice or {}

    # who
    emp, how, cands = people.match(x["employee_no"], x["name"])
    picked = str(choice.get("employee") or "")
    if picked == "skip":
        out.update(status="lewati", text="Dilewati (dipilih HR).")
        return out
    if picked and picked in people.by_id:
        emp, how, cands = people.by_id[picked], "chosen", []
    out["match"], out["candidates"] = how, [person(e) for e in cands]
    if emp is not None:
        out["employee"] = person(emp)

    if bad:
        labels = ", ".join(dict((k, t) for k, t, _ in FIELDS)[k] for k in bad)
        out.update(status="error", text=f"Angka tidak terbaca: {labels}.")
        return out

    # what the book says about month M
    g = lambda k: vals.get(k) or ZERO
    guessed = False                                   # the instalment was taken from what the book deducted
    if s.kind == "monthly":
        old, new, ded = g("old"), g("approved"), vals.get("deducted")
        rem = vals.get("remaining")
        if ded is None:
            ded = max(ZERO, old + new - rem) if rem is not None else ZERO
        if rem is not None and old + new - ded != rem:
            out.update(status="cek", text=(f"Angka baris ini tidak cocok: sisa lama {rp(old)} + disetujui {rp(new)} − "
                                           f"dipotong {rp(ded)} ≠ sisa terbaru {rp(rem)}. Periksa bukunya."))
            return out
        if ded > old + new:
            out.update(status="error", text="Dipotong lebih besar dari sisa lama + disetujui.")
            return out
        if s.paid:                                            # carried to the next month
            running, newloan, ded_new = (rem if rem is not None else old + new - ded), ZERO, ZERO
            guess = ded - min(new, ded)
            inst_run = guess if guess > 0 else None
            guessed = inst_run is not None
            book_deduct = None
        else:
            ded_new = min(new, ded)
            inst_run = ded - ded_new if ded - ded_new > 0 else None
            running, newloan, book_deduct = old, new, ded
            if running > 0 and inst_run is None:
                out["warnings"].append("Buku: pinjaman lama tidak dipotong bulan ini.")
    else:
        running, newloan, ded_new, book_deduct = g("remaining"), ZERO, ZERO, None
        inst_run = vals.get("installment") or None
    # a monthly book not yet paid that deducts nothing this month: what HR types starts next month
    skip_run = s.kind == "monthly" and not s.paid and running > 0 and not inst_run
    skip_new = s.kind == "monthly" and not s.paid and newloan > 0 and ded_new <= 0

    for key, var in (("installment", "run"), ("installment_new", "new")):
        if choice.get(key) not in (None, ""):
            guessed = guessed and var != "run"
            v, ok = money(choice.get(key))
            if not ok or not v:
                out.update(status="error", text="Potongan per bulan yang diketik tidak valid.")
                return out
            if var == "run":
                inst_run = v
            else:
                ded_new = v
    out["book"] = {"owed": str(running + newloan), "running": str(running), "new": str(newloan),
                   "deduct": str(book_deduct) if book_deduct is not None else None}

    if emp is None:
        if running == 0 and newloan == 0:
            out.update(status="kosong", text="Nama tidak dikenal, tapi tidak ada pinjaman: dilewati.")
        else:
            out.update(status="nama", text="Nama tidak dikenal. Pilih karyawannya atau lewati baris ini.")
        return out

    ex = Existing(org, emp, s.start)
    unpaid = s.kind == "monthly" and not s.paid
    M, nxt = s.start, L.add_months(s.start, 1)
    # SeeGaji's loans at M in two pools: "pool" = what the book's Sisa (lama) is about, "fresh" = M's new ones.
    #  - a list of balances (template): every loan owed at M is in the pool;
    #  - a monthly book: loans started before M, plus the ones starting in M that a book upload made as running.
    #    Phone kasbon and a book's new ones are fresh. One HR typed on the loan page starting in M may be either:
    #    for a book not yet paid it is fresh (that book lists M's new ones; equal totals still mean "sama"); for a
    #    book of a month already paid it is whichever makes the figures agree, and HR decides when neither does.
    origin = s.origin or {}
    pool, fresh, unsure = list(ex.running), [], []
    for loan in ex.new:
        o = origin.get(str(loan.id), "hr")
        if s.kind == "balance" or o == "book_running":
            pool.append((loan, loan.amount, ZERO))
        elif o == "hr" and s.kind == "monthly" and s.paid:
            unsure.append(loan)
        else:
            fresh.append(loan)
    if unsure:
        base = sum((b for _, b, _ in pool), ZERO)
        extra = sum((l.amount for l in unsure), ZERO)
        if running == base + extra:
            pool += [(l, l.amount, ZERO) for l in unsure]
        elif running == base:
            fresh += unsure
        else:
            out.update(status="cek", text=(f"Di SeeGaji ada pinjaman mulai {L.month_text(s.start)} yang dicatat HR "
                                           f"({rp(extra)}); buku: sisa {rp(running)}. Periksa di halaman Pinjaman."),
                       seegaji={"owed": str(base + extra), "deduct": str(ex.deduction())})
            return out
    owed_pool = sum((b for _, b, _ in pool), ZERO)
    owed_fresh = sum((l.amount for l in fresh), ZERO)
    book_total = running + newloan
    sg_total = owed_pool + (owed_fresh if unpaid else ZERO)
    out["seegaji"] = {"owed": str(sg_total), "deduct": str(ex.deduction())}
    for loan in ex.later:
        out["warnings"].append(f"Di SeeGaji ada pinjaman mulai {L.month_text(loan.start_month)} ({rp(loan.amount)}); "
                               "tidak diubah.")
    if fresh and not unpaid:
        out["warnings"].append(f"Di SeeGaji ada kasbon/pinjaman {L.month_text(M)} {rp(owed_fresh)}; buku bulan "
                               "lalu tidak memuatnya, tetap.")
    do, says, cek = [], [], []

    def create_running():
        if running <= 0:
            return
        if inst_run is None:
            out["needs"].append("installment")
            return
        start = nxt if skip_run else M
        do.append({"t": "create", "employee": str(emp.id), "amount": str(running),
                   "installment": str(min(inst_run, running)), "start": start.isoformat(), "kind": "running"})
        says.append(f"pinjaman berjalan {rp(running)}, " + (f"dipotong sekaligus di {L.month_text(start)}"
                    if inst_run >= running else f"potong {rp(inst_run)}/bulan mulai {L.month_text(start)}"))

    def create_new():
        if not unpaid or newloan <= 0:
            return
        if ded_new <= 0:
            out["needs"].append("installment_new")
            return
        start_new = nxt if skip_new else M
        asked = vals.get("asked")
        kasbon = ded_new >= newloan
        do.append({"t": "create", "employee": str(emp.id), "amount": str(newloan),
                   "installment": str(min(ded_new, newloan)), "start": start_new.isoformat(), "kind": "new",
                   "original": str(asked) if asked and asked >= newloan and asked != newloan else None})
        says.append(("kasbon " if kasbon else "pinjaman baru ") + rp(newloan)
                    + ("" if kasbon else f", potong {rp(ded_new)}/bulan") + f" mulai {L.month_text(start_new)}")

    def same_installment():
        """The amounts agree: only the instalment per month may differ (not for a book's own month: that column is
        what was deducted that month, so a different figure is only shown)."""
        if unpaid:
            if book_deduct is not None and book_deduct != ex.deduction():
                out["warnings"].append(f"Potongan {L.month_text(M)}: buku {rp(book_deduct)}, SeeGaji "
                                       f"{rp(ex.deduction())}. Ubah di kolom «Bulan ini» di halaman Pinjaman bila perlu.")
            return
        if running <= 0 or not inst_run:
            return
        if len(pool) == 1:
            loan, owed = pool[0][0], pool[0][1]
            if inst_run != min(loan.installment, owed) and not loan.is_kasbon:
                do.append({"t": "update", "loan": str(loan.id), "set": {"installment": str(inst_run)}})
                says.append(f"potongan per bulan {rp(loan.installment)} → {rp(inst_run)}")
        elif inst_run != sum((min(l.installment, b) for l, b, _ in pool), ZERO):
            cek.append(f"Ada {len(pool)} pinjaman berjalan di SeeGaji; potongan per bulannya diubah di halaman Pinjaman.")

    if sg_total == 0:                                  # SeeGaji has nothing: the book's loans are made
        create_running()
        create_new()
    elif book_total == sg_total:                       # the same money (perhaps split differently): never twice
        same_installment()
    elif unpaid and fresh:
        cek.append(f"Di SeeGaji sudah ada kasbon/pinjaman {L.month_text(M)} {rp(owed_fresh)}; buku: sisa lama "
                   f"{rp(running)} + baru {rp(newloan)}. Periksa di halaman Pinjaman.")
    else:
        if running != owed_pool:
            if not pool:
                create_running()
            elif len(pool) == 1:
                loan, owed, paid = pool[0]
                from .models import PayRunItem
                if PayRunItem.objects.filter(loan=loan, line__run__status="locked",
                                             line__run__period_end__gte=M).exists():
                    cek.append("Pinjaman ini sudah dipotong di payroll yang dikunci sesudah bulan ini.")
                elif paid + running <= 0:              # nothing was ever deducted and the book says 0: stop it
                    do.append({"t": "update", "loan": str(loan.id), "set": {"status": "cancelled"}})
                    says.append(f"pinjaman {rp(owed)} dihentikan (buku: tidak ada sisa)")
                else:
                    st = {"amount": str(paid + running)}
                    if inst_run:
                        st["installment"] = str(inst_run)
                    do.append({"t": "update", "loan": str(loan.id), "set": st})
                    says.append(f"sisa di awal {L.month_text(M)}: {rp(owed)} → {rp(running)}"
                                + (" (lunas)" if running == 0 else "")
                                + (f", potong {rp(inst_run)}/bulan" if inst_run and inst_run != loan.installment
                                   else ""))
            else:
                cek.append(f"Ada {len(pool)} pinjaman berjalan di SeeGaji (sisa {rp(owed_pool)}), buku: "
                           f"{rp(running)}. Ubah di halaman Pinjaman.")
        else:
            same_installment()
        create_new()

    # a Pinjaman typed by hand in M's draft payroll would be deducted twice. A monthly book not yet paid holds all
    # of M's deductions, so it replaces them; any other book doesn't know them (a kasbon typed for M?): HR decides.
    if ex.typed and (running > 0 or newloan > 0) and not cek:
        total = sum((i.amount for i in ex.typed), ZERO)
        where = ex.typed[0].line.run.name
        if s.kind == "monthly" and not s.paid:
            do.append({"t": "typed", "items": [str(i.id) for i in ex.typed]})
            says.append(f"potongan pinjaman yang diketik manual di {where} ({rp(total)}) diganti")
        elif do:
            cek.append(f"Di {where} ada potongan pinjaman yang diketik manual ({rp(total)}). Hapus dulu di payroll "
                       "itu bila sama dengan buku ini, supaya tidak terpotong dua kali.")

    if guessed and any("installment" in d.get("set", d) for d in do if d["t"] in ("create", "update")):
        out["warnings"].append(f"Potongan per bulan diambil dari yang dipotong di buku bulan itu ({rp(inst_run)}). "
                               "Benar? Bila tidak, ketik yang benar.")
        out["needs_optional"] = ["installment"]
    if cek:
        out.update(status="cek", text=" ".join(cek), do=[])
        return out
    if out["needs"]:
        out.update(status="isi", text="Isi potongan per bulan" + (" untuk pinjaman lama" if "installment" in out["needs"]
                                                                   and "installment_new" in out["needs"] else "") + ".",
                   do=[])
        return out
    if do:
        status = "baru" if all(d["t"] in ("create", "typed") for d in do) and any(d["t"] == "create" for d in do) \
            else "berubah"
        text = "; ".join(says)
        out.update(status=status, text=text[:1].upper() + text[1:] + ".", do=do)
    elif running + newloan > 0:
        out.update(status="sama", text="Sama dengan SeeGaji.")
    elif s.kind == "monthly" and (g("old") > 0 or g("approved") > 0):
        out.update(status="lunas", text=f"Lunas di bulan buku; tidak ada sisa untuk {L.month_text(M)}." if s.paid
                   else "Tidak ada sisa.")
    else:
        out.update(status="kosong", text="Tidak ada pinjaman.")
    return out


SAVES = ("baru", "berubah")


def after_save(row):
    """What SeeGaji will hold for this person at M once saved (for the totals check)."""
    if row["status"] in SAVES or row["status"] == "sama":
        return Decimal(row["book"]["owed"])
    if row.get("seegaji"):
        return Decimal(row["seegaji"]["owed"])
    return ZERO


def plan(org, rows, s, choices):
    """-> (rows, counts, totals). Two rows for one person: both "cek" (which one is meant?)."""
    people = People(org)
    if s.origin is None:
        s.origin = origins(org)
    out = [plan_row(x, s, people, org, (choices or {}).get(str(x["row"]))) for x in rows]
    seen = {}
    for r in out:
        if r["employee"] and r["status"] not in ("lewati",):
            seen.setdefault(r["employee"]["id"], []).append(r)
    for same in seen.values():
        if len(same) > 1:
            for r in same:
                r.update(status="cek", do=[], text=f"{r['employee']['full_name']} ada di {len(same)} baris "
                                                   f"(baris {', '.join(str(x['row']) for x in same)}). Lewati salah satunya.")
    counts = {}
    for r in out:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    in_file = {r["employee"]["id"] for r in out if r["employee"] and r["status"] != "lewati"}
    others = []                                        # loans in SeeGaji for people the file doesn't list: kept
    for emp_id, (owed, _, n) in owed_now(org, s.start, include_new=not (s.kind == "monthly" and s.paid)).items():
        if str(emp_id) not in in_file and str(emp_id) in people.by_id:
            others.append({**person(people.by_id[str(emp_id)]), "owed": str(owed), "loans": n})
    file_owed = sum((Decimal(r["book"]["owed"]) for r in out if r["book"]), ZERO)
    seegaji_owed = sum((after_save(r) for r in out if r["status"] not in ("kosong", "lewati")), ZERO) \
        + sum((Decimal(o["owed"]) for o in others), ZERO)
    return out, counts, {"owed_file": str(file_owed), "owed_seegaji": str(seegaji_owed),
                         "match": file_owed == seegaji_owed, "others": others}


# ----------------------------------------------------------------------------------------------- 4. saving / undo

def _rp2(v):
    return str(Decimal(v).quantize(Decimal("0.01"))) if v is not None else None


def _loan_state(loan):
    """Compared before an undo: the same text whether the loan was just saved or read back from the database."""
    return {"amount": _rp2(loan.amount), "installment": _rp2(loan.installment), "status": loan.status,
            "start": loan.start_month.isoformat(), "note": loan.note, "original": _rp2(loan.original_amount)}


def apply(org, user, rows, s, upload):
    """Make the changes of the rows that are baru / berubah. -> (changes, touched employee ids). In a transaction."""
    from .models import EmployeeLoan, PayRunItem
    changes, touched = [], set()
    for r in rows:
        if r["status"] not in SAVES:
            continue
        note = r["file"]["note"][:120]
        for d in r["do"]:
            if d["t"] == "create":
                loan = EmployeeLoan.objects.create(
                    organization=org, employee_id=d["employee"], amount=Decimal(d["amount"]),
                    installment=Decimal(d["installment"]), start_month=date.fromisoformat(d["start"]),
                    note=note or "Dari buku pinjaman", created_by=user, book_upload=upload,
                    original_amount=Decimal(d["original"]) if d.get("original") else None)
                changes.append({"t": "create", "loan": str(loan.id), "kind": d["kind"], "after": _loan_state(loan)})
                touched.add(d["employee"])
            elif d["t"] == "update":
                loan = EmployeeLoan.objects.select_for_update().get(organization=org, pk=d["loan"])
                before = _loan_state(loan)
                for k, v in d["set"].items():
                    setattr(loan, k, Decimal(v) if k in ("amount", "installment") else v)
                if loan.installment > loan.amount:
                    loan.installment = loan.amount
                loan.save(update_fields=["amount", "installment", "status"])
                if before["installment"] != str(loan.installment):            # drafts that took the old amount follow
                    (PayRunItem.objects.filter(loan=loan, amount=Decimal(before["installment"]))
                     .exclude(line__run__status="locked").update(amount=loan.installment))
                changes.append({"t": "update", "loan": str(loan.id), "before": before, "after": _loan_state(loan)})
                touched.add(str(loan.employee_id))
            elif d["t"] == "typed":
                for item in PayRunItem.objects.filter(organization=org, pk__in=d["items"], loan__isnull=True) \
                        .exclude(line__run__status="locked").select_related("line"):
                    changes.append({"t": "typed", "line": str(item.line_id), "kind": item.kind, "code": item.code,
                                    "label": item.label, "amount": str(item.amount), "note": item.note,
                                    "recurring": item.recurring, "employee": str(item.line.employee_id)})
                    touched.add(str(item.line.employee_id))
                    item.delete()
    return changes, touched


def undo_problem(upload):
    """-> None if the upload may be undone, else why not (in words for HR)."""
    from .models import EmployeeLoan, LoanBookUpload, PayRunItem, PayRunLine
    if upload.undone_at:
        return "Upload ini sudah diurungkan."
    newer = LoanBookUpload.objects.filter(organization=upload.organization, undone_at__isnull=True,
                                          uploaded_at__gt=upload.uploaded_at).exists()
    if newer:
        return "Ada upload yang lebih baru. Urungkan yang terbaru dulu."
    for c in upload.changes:
        if c["t"] in ("create", "update"):
            loan = EmployeeLoan.objects.filter(organization=upload.organization, pk=c["loan"]).first()
            if loan is None:
                continue
            if _loan_state(loan) != c["after"]:
                return f"Pinjaman {loan.employee.full_name} sudah diubah sesudah upload ini."
            locked = PayRunItem.objects.filter(loan=loan, line__run__status="locked")
            if c["t"] == "update":
                locked = locked.filter(line__run__period_end__gte=upload.start_month)
            if locked.exists():
                return f"Pinjaman {loan.employee.full_name} sudah dipotong di payroll yang dikunci."
        elif c["t"] == "typed":
            line = PayRunLine.objects.filter(pk=c["line"]).select_related("run").first()
            if line is not None and line.run.is_locked:
                return f"{line.run.name} sudah dikunci."
    return None


def undo(upload):
    """Put back what the upload changed. -> touched employee ids. Call inside a transaction after undo_problem."""
    from .models import EmployeeLoan, PayRunItem, PayRunLine
    touched = set()
    for c in reversed(upload.changes):
        if c["t"] == "create":
            loan = EmployeeLoan.objects.filter(organization=upload.organization, pk=c["loan"]).first()
            if loan is not None:
                touched.add(str(loan.employee_id))
                PayRunItem.objects.filter(loan=loan).exclude(line__run__status="locked").delete()
                loan.delete()
        elif c["t"] == "update":
            loan = EmployeeLoan.objects.filter(organization=upload.organization, pk=c["loan"]).first()
            if loan is not None:
                b = c["before"]
                old_inst = loan.installment
                loan.amount, loan.installment, loan.status = Decimal(b["amount"]), Decimal(b["installment"]), b["status"]
                loan.save(update_fields=["amount", "installment", "status"])
                if old_inst != loan.installment:
                    (PayRunItem.objects.filter(loan=loan, amount=old_inst)
                     .exclude(line__run__status="locked").update(amount=loan.installment))
                touched.add(str(loan.employee_id))
        elif c["t"] == "typed":
            line = PayRunLine.objects.filter(pk=c["line"]).select_related("run").first()
            if line is not None and not line.run.is_locked:
                PayRunItem.objects.create(organization=line.organization, line=line, kind=c["kind"], code=c["code"],
                                          label=c["label"], amount=Decimal(c["amount"]), note=c.get("note") or "",
                                          recurring=bool(c.get("recurring")))
                touched.add(c["employee"])
    return touched


# ----------------------------------------------------------------------------------------------- template

def owed_now(org, month, include_new=True):
    """{employee id: (owed at month, instalment per month, how many loans)} from SeeGaji's active loans (started by
    that month; include_new=False: only the ones started before it)."""
    from .models import EmployeeLoan
    out = {}
    qs = EmployeeLoan.objects.filter(organization=org, status=EmployeeLoan.Status.ACTIVE)
    qs = qs.filter(start_month__lte=month) if include_new else qs.filter(start_month__lt=month)
    for loan in qs:
        owed = loan.amount - (paid_before_month(loan, month) if loan.start_month < month else ZERO)
        if owed <= 0:
            continue
        o, i, n = out.get(loan.employee_id, (ZERO, ZERO, 0))
        out[loan.employee_id] = (o + owed, i + min(loan.installment, owed), n + 1)
    return out


def build_template(org, month):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from apps.employees.models import Employee

    today = date.today()
    people = [e for e in Employee.objects.filter(organization=org).order_by("employee_no")
              if e.end_date is None or e.end_date >= today]
    owed = owed_now(org, month)
    wb = Workbook()
    ws = wb.active
    ws.title = TEMPLATE_SHEET
    ws["A1"] = f"Buku pinjaman {org.name} — sisa di awal {L.month_text(month)}"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = ("Petunjuk: isi Sisa yang harus dibayar (di awal bulan itu, sebelum dipotong) dan Potongan per bulan. "
                "Kosong / 0 = tidak punya pinjaman. Jangan ubah judul kolom. Tanpa gaji, NIK, atau rekening.")
    ws["A2"].font = Font(italic=True, size=10, color="555555")
    head = ["No. Karyawan", "Nama", "Sisa yang harus dibayar", "Potongan per bulan", "Catatan"]
    fill = PatternFill("solid", fgColor="013D5A")
    for c, h in enumerate(head, start=1):
        cell = ws.cell(row=3, column=c, value=h)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r, e in enumerate(people, start=4):
        o, i, n = owed.get(e.id, (None, None, 0))
        ws.cell(row=r, column=1, value=e.employee_no)
        ws.cell(row=r, column=2, value=e.full_name)
        for c, v in ((3, o), (4, i)):
            cell = ws.cell(row=r, column=c, value=int(v) if v else None)
            cell.number_format = "#,##0"
        if n > 1:
            ws.cell(row=r, column=5, value=f"{n} pinjaman di SeeGaji")
    for col, w in zip("ABCDE", (15, 32, 22, 20, 36)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "C4"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
