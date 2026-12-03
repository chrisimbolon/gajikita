# =============================================================================
# === backend/apps/payroll/piece_rates.py ===
# =============================================================================
"""
G26-1 (3 Des 2026) — tarif per satuan: pay from a quantity, shown on the slip.

Anthony (rapat 27 Nov): "insentif kubikasi harus muncul kubikasinya". October's Rekapan pays every TM driver
Rp 6.000 per m3 (Syaiful 84,8 m3 = Rp 508.800) and his slip prints "Insentif Kubikasi  84,8 m3  508.800".

  * HR keeps the rates on Pengaturan payroll -> "Tarif per satuan": name on the slip, unit, rupiah per unit.
    Stored as JSON on PayrollSettings.piece_rates:
        [{"code": "kubikasi_tm", "label": "Kubikasi TM", "unit": "m3", "rate": "6000.00"}]
  * In "Item manual" each rate is a column that takes the quantity (84,8), not rupiah. SeeGaji multiplies,
    rounds to whole rupiah, and keeps quantity, unit and the rate used on the item, so the slip shows "84,8 m3"
    and a later change of the rate never moves an amount already entered.
  * The code is made once from the first name and then kept, so renaming a rate keeps its items. Naming a rate
    "Kubikasi" turns the standard Kubikasi column into a quantity column; the codes SeeGaji uses for its own
    slip lines and for the other standard columns cannot be taken.

G26-2 (3 Des 2026): "Diisi lewat" per rate. "manual" (the default) = HR types the quantity in Item manual, as
above. "produksi" = the people in "operators" enter each day's quantity on their phone (Produksi, production.py),
only for the people in "eligible"; payroll adds up the period by itself and Item manual shows it read-only.
    {"code": "bongkar_semen", "label": "Bongkar Semen", "unit": "truk", "rate": "200000.00",
     "source": "produksi", "operators": ["<employee id>"], "eligible": ["<employee id>", ...]}

Pure: no Django.
"""
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_RATES = 10
MAX_PEOPLE = 500
MANUAL, PRODUKSI = "manual", "produksi"                                   # G26-2: "Diisi lewat"
SOURCES = {MANUAL: "Item manual (HR)", PRODUKSI: "Produksi (operator)"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MAX_RATE = Decimal("10000000")
MAX_QUANTITY = Decimal("99999.99")
CENT = Decimal("0.01")
# slip lines SeeGaji makes itself (engine.py) and the other standard "Item manual" columns (item_grid.STANDARD)
RESERVED = frozenset({
    "base", "fixed_allowance", "overtime", "overtime_rest_day", "meal", "breakfast", "attendance_bonus", "thr",
    "late", "unpaid_leave", "jht_employee", "jp_employee", "loan", "maternity_cut", "pph21",
    "insentif_bpjs_kesehatan", "insentif_lainnya", "pinjaman", "potongan_lainnya",
})


class RateError(ValueError):
    """A rate HR cannot save; the message is what HR sees."""


@dataclass(frozen=True)
class PieceRate:
    code: str
    label: str
    unit: str
    rate: Decimal
    source: str = MANUAL                     # G26-2
    operators: tuple = ()                    # employee ids (str) who enter it on the phone
    eligible: tuple = ()                     # employee ids (str) it can be entered for

    @property
    def from_production(self):
        return self.source == PRODUKSI

    def as_json(self):
        return {"code": self.code, "label": self.label, "unit": self.unit, "rate": str(self.rate),
                "source": self.source, "operators": list(self.operators), "eligible": list(self.eligible)}


def _people(raw, label, what):
    """A list of employee ids -> a tuple of lower-case ids, in order, without repeats."""
    if raw in (None, ""):
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_PEOPLE:
        raise RateError(f"{label}: daftar {what} tidak dikenal.")
    out = []
    for x in raw:
        x = str(x or "").strip().lower()
        if not UUID.fullmatch(x):
            raise RateError(f"{label}: daftar {what} berisi karyawan yang tidak dikenal. Muat ulang halaman.")
        if x not in out:
            out.append(x)
    return tuple(out)


def code_of(label):
    """The same rule as item_grid.code_of: "Kubikasi TM" -> "kubikasi_tm"."""
    return (re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_") or "item")[:40]


def _rupiah_number(raw):
    """"6000" / "6.000" / "6000.00" / "Rp 6.000" -> Decimal, anything else -> None."""
    text = str(raw if raw is not None else "").strip().replace("Rp", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        text = text.replace(".", "")
    text = text.replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?", text):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_rates(raw):
    """The settings form's list -> [PieceRate]. Raises RateError."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise RateError("Format tarif per satuan tidak dikenal.")
    if len(raw) > MAX_RATES:
        raise RateError(f"Paling banyak {MAX_RATES} tarif per satuan.")
    out, seen = [], set()
    for i, row in enumerate(raw, 1):
        if not isinstance(row, dict):
            raise RateError("Format tarif per satuan tidak dikenal.")
        label = str(row.get("label") or "").strip()
        if not label:
            raise RateError(f"Tarif ke-{i}: isi nama yang tampil di slip, mis. Kubikasi TM.")
        if len(label) > 80:
            raise RateError(f"{label[:40]}: nama paling panjang 80 huruf.")
        unit = str(row.get("unit") or "").strip()
        if not unit:
            raise RateError(f"{label}: isi satuannya, mis. m3.")
        if len(unit) > 15:
            raise RateError(f"{label}: satuan paling panjang 15 huruf.")
        rate = _rupiah_number(row.get("rate"))
        if rate is None or rate <= 0 or rate > MAX_RATE or rate != rate.quantize(CENT):
            raise RateError(f"{label}: isi tarif per {unit} dalam rupiah, lebih dari 0.")
        code = str(row.get("code") or "").strip() or code_of(label)
        if not re.fullmatch(r"[a-z0-9_]{1,40}", code):
            raise RateError(f"{label}: kode tidak valid. Hapus baris ini lalu tambahkan lagi.")
        if code in RESERVED:
            raise RateError(f"{label}: nama ini sudah dipakai SeeGaji untuk baris lain di slip. Pilih nama lain.")
        if code in seen:
            raise RateError(f"{label}: ada dua tarif dengan nama yang sama.")
        seen.add(code)
        source = str(row.get("source") or MANUAL)
        if source not in SOURCES:
            raise RateError(f"{label}: pilih diisi lewat Item manual atau Produksi.")
        operators = _people(row.get("operators"), label, "operator")
        eligible = _people(row.get("eligible"), label, "yang berhak")
        if source == PRODUKSI and not eligible:
            raise RateError(f"{label}: pilih siapa saja yang berhak menerimanya.")
        out.append(PieceRate(code, label, unit, rate.quantize(CENT), source, operators, eligible))
    return out


def by_code(raw):
    """The saved JSON -> {code: PieceRate}. It was checked when saved; anything unreadable counts as no rate."""
    try:
        return {r.code: r for r in parse_rates(raw)}
    except RateError:
        return {}


def parse_quantity(raw, unit=""):
    """What HR typed or pasted -> Decimal with 2 decimals, "" -> 0, anything else -> None.

    "84,8" and "84,8 m3" and "84.8" -> 84.80;  "1.234,5" -> 1234.50.  A dot followed by exactly three digits
    ("1.234") could be a thousand or a decimal, so it is refused; HR writes 1234 or 1,234. More than 2 decimals,
    a minus or more than 99.999,99 is refused too.
    """
    if raw is None:
        return Decimal("0")
    text = str(raw).strip()
    if unit and text.lower().endswith(unit.lower()):
        text = text[: -len(unit)]
    text = text.replace(" ", "")
    if text == "":
        return Decimal("0")
    if "," in text:
        if not re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+|\d+,\d+", text):
            return None
        text = text.replace(".", "").replace(",", ".")
    elif "." in text and not re.fullmatch(r"\d+\.\d{1,2}", text):
        return None
    if not re.fullmatch(r"\d+(\.\d+)?", text):
        return None
    value = Decimal(text)
    if value > MAX_QUANTITY or value != value.quantize(CENT):
        return None
    return value.quantize(CENT)


def amount(quantity, rate):
    """Quantity x rate, whole rupiah (half up), as the slip rounds every line."""
    return (Decimal(quantity) * Decimal(rate)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def quantity_text(quantity):
    """Decimal("84.80") -> "84,8", Decimal("100.00") -> "100" (for audit lines and messages)."""
    text = f"{Decimal(quantity):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")
