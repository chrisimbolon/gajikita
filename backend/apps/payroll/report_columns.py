# =============================================================================
# === backend/apps/payroll/report_columns.py ===
# =============================================================================
"""
G45-4a (29 Des 2026) — which columns the Daftar gaji shows. Pure, no Django: daftar_gaji.py draws them (screen and
Excel), report_views.py saves them.

A view («tampilan») = {"id", "name", "columns": [{"key", "title"?}]} in PayrollSettings.report_views. The groups keep
their order (data karyawan, penghasilan, pengurangan, penutup), the columns inside a group the order HR gave them.

Keys
  data karyawan   IDENTITY below. PERSONAL ones start unticked, are masked on the screen and full in the Excel only.
  money           the fixed ones of daftar_gaji (base, overtime, ... net), plus one per item:
                  "a:<code>" an earning, "d:<code>" a deduction (a:kubikasi_tm). Such a column takes its amount OUT of the
                  column it belongs to, so nothing counts twice and an item nobody gave a column stays where it always was.
  Nama and Penerimaan are always there. A column with money that isn't shown is reported (hidden()), never silent.
Only what is shown changes. The payroll, the slip and every total stay as they are.
"""
import re
from decimal import Decimal

ZERO = Decimal("0")
STANDARD, FULL = "standard", "full"
MAX_VIEWS, MAX_COLUMNS, MAX_TITLE, MAX_NAME = 10, 80, 40, 40

IDENTITY = [("name", "Nama"), ("position", "Posisi"), ("nik", "NIK"), ("gender", "Jenis Kelamin"), ("ptkp", "Status PTKP"),
            ("npwp", "NPWP"), ("bank_name", "Nama Bank"), ("bank_account_no", "No. Rekening"),
            ("bank_account_name", "Nama Rekening"), ("join_date", "Tanggal Join"), ("employee_no", "No. Karyawan"),
            ("employment", "Jenis Kontrak")]
PERSONAL = {"nik", "npwp", "bank_account_no", "bank_account_name"}
STANDARD_IDENTITY = ["employee_no", "name", "position"]
ALWAYS = {"name", "net"}
UNWATCHED = {"A", "B", "C", "net", "loan_balance"}             # totals: hiding one hides no amount
ITEM = re.compile(r"[ad]:[^\s:]{1,60}")


class ViewError(ValueError):
    """A view HR cannot save; the message is what HR sees."""


def group_of(key, earnings, deductions):
    if key in dict(IDENTITY):
        return "identity"
    if key.startswith("a:") or key in earnings or key == "A":
        return "A"
    if key.startswith("d:") or key in deductions or key == "B":
        return "B"
    return "closing"


def parse(raw, fixed, earnings, deductions):
    """What the screen sent -> {"name", "columns"} in group order, or ViewError. fixed = every fixed key."""
    raw = raw if isinstance(raw, dict) else {}
    name = " ".join(str(raw.get("name") or "").split())
    if not name:
        raise ViewError("Isi nama tampilan.")
    if len(name) > MAX_NAME:
        raise ViewError(f"Nama tampilan paling panjang {MAX_NAME} huruf.")
    if name.lower() == "standar seegaji":
        raise ViewError("«Standar SeeGaji» sudah ada. Pakai nama lain.")
    given = raw.get("columns")
    if not isinstance(given, list) or not given:
        raise ViewError("Pilih minimal satu kolom.")
    if len(given) > MAX_COLUMNS:
        raise ViewError(f"Paling banyak {MAX_COLUMNS} kolom.")
    known, out, seen = dict(IDENTITY), [], set()
    for c in given:
        key = c.get("key") if isinstance(c, dict) else None
        if not isinstance(key, str) or not (key in known or key in fixed or ITEM.fullmatch(key)):
            raise ViewError("Ada kolom yang tidak dikenal. Muat ulang halaman ini lalu coba lagi.")
        if key in seen:
            continue
        seen.add(key)
        title = " ".join(str(c.get("title") or "").split())
        if len(title) > MAX_TITLE:
            raise ViewError(f"Nama kolom paling panjang {MAX_TITLE} huruf: «{title[:MAX_TITLE]}…».")
        if ITEM.fullmatch(key) and not title:
            raise ViewError("Ada kolom item yang belum punya nama.")
        out.append({"key": key, **({"title": title} if title and title != {**known, **fixed}.get(key) else {})})
    if "name" not in seen:
        out.insert(0, {"key": "name"})
    if "net" not in seen:
        out.append({"key": "net"})
    order = {"identity": 0, "A": 1, "B": 2, "closing": 3}
    out.sort(key=lambda c: order[group_of(c["key"], earnings, deductions)])          # stable: HR's order inside a group
    return {"name": name, "columns": out}


def safe(raw):
    """The saved list, whatever is in it: unreadable views are left out, a screen never breaks over one."""
    return [v for v in (raw if isinstance(raw, list) else [])
            if isinstance(v, dict) and v.get("id") and v.get("name") and isinstance(v.get("columns"), list)
            and all(isinstance(c, dict) and isinstance(c.get("key"), str) for c in v["columns"])]


def mask(key, text):
    """"2101071234560001" -> "2101••••••••0001"; an account keeps 2 and 2. Short ones are hidden whole."""
    text = str(text or "")
    if not text or key not in PERSONAL or key == "bank_account_name":
        return text
    keep = 2 if key == "bank_account_no" else 4
    return text[:keep] + "•" * (len(text) - 2 * keep) + text[-keep:] if len(text) >= keep * 3 else "•" * len(text)


def take_items(row, items, keys):
    """The amounts of the item columns a view shows, moved out of the column each belongs to. items: {key: (parent, amount)}.
    Returns a new row; A, B, C, net and check are untouched."""
    out = dict(row)
    for key in keys:
        parent, amount = items.get(key, (None, ZERO))
        out[key] = amount
        if parent:
            out[parent] = out.get(parent, ZERO) - amount
    return out


def hidden(rows, shown, titles):
    """Money columns that aren't shown but hold something: [{"key", "title", "amount", "people"}]."""
    out = []
    for key, title in titles:
        if key in shown or key in UNWATCHED:
            continue
        amounts = [r[key] for r in rows if r.get(key)]
        if amounts:
            out.append({"key": key, "title": title, "amount": str(sum(amounts, ZERO)), "people": len(amounts)})
    return out


def full_columns(items):
    """The «Buku gaji lengkap» start: everything a payroll book has. items: [(key, title, parent)] of this company."""
    own = lambda *parents: [{"key": k, "title": t} for k, t, p in items if p in parents]
    k = lambda *keys: [{"key": x} for x in keys]
    return (k("name", "position", "nik", "gender", "ptkp", "npwp", "bank_name", "bank_account_no", "bank_account_name", "join_date",
              "base", "overtime", "overtime_rest_day") + own("piece") + k("piece", "meal", "bpjs_incentive", "other_earning",
              "late", "unpaid_leave", "jht", "loan", "other_deduction", "pph21", "net", "loan_balance"))
