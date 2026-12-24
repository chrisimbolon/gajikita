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

G43-1a (24 Des 2026) — "Dicatat per hari" for everyone (DKCB's supir cadangan and operators, any tenant later).
Every option is off by default, so a rate saved before G43 behaves exactly as before:
  * per_day   {"unit": "trip", "full_from": "2", "short": "half"|"none"}: the entries are counted in `unit` per
              person per date, and each date pays 1 (the rate's own unit, e.g. "hari") from `full_from` up, ½ or
              nothing below. Basri: 2 trip = 1 hari, 1 trip = ½ hari. HR may set one date by hand (a reason, audited:
              ProductionDayFix). Another company: {"unit": "jam", "full_from": "6"} = "mulai 6 jam = 1 hari".
  * ask_tool  every entry names the vehicle or machine (ProductionEntry.tool), e.g. "Fuso BP 8850 BU".
  * own_rates {"<employee id>": "20000"}: one person paid at another rate (Nurohmat 20.000/jam). Only for people in
              "eligible"; empty = the rate above. Used when the line is calculated, like the rate itself.
  * source "hari_kerja" with from_codes ["jam_alat_berat"]: nothing is entered; the quantity is the number of dates
              the person has a counted day in those "Dicatat per hari" rates (uang makan 25.000 per hari kerja).

Pure: no Django.
"""
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_RATES = 10
MAX_PEOPLE = 500
MANUAL, PRODUKSI = "manual", "produksi"                                   # G26-2: "Diisi lewat"
HARI_KERJA = "hari_kerja"                                                  # G43-1a: counted, never typed
SOURCES = {MANUAL: "Item manual (HR)", PRODUKSI: "Dicatat per hari", HARI_KERJA: "Hari kerja dari catatan harian"}
HALF, NONE = "half", "none"                                                # G43-1a: per_day "short"
SHORTS = {HALF: "½ hari", NONE: "tidak dihitung"}
DAY_VALUES = (Decimal("0"), Decimal("0.5"), Decimal("1"))                  # what HR may set one date to
ONE, HALF_DAY, ZERO = Decimal("1"), Decimal("0.5"), Decimal("0")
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
class PerDay:
    """G43-1a: how one date's entries become paid days. Pure."""
    unit: str                    # what is entered: "trip", "jam", "rit"
    full_from: Decimal           # from this much on a date = 1
    short: str = HALF            # below it (but more than 0): HALF = ½, NONE = 0

    def value(self, total):
        """One person's entries on one date (in `unit`) -> the days paid for it: 1, ½ or 0."""
        total = Decimal(total or 0)
        if total <= 0:
            return ZERO
        if total >= self.full_from:
            return ONE
        return HALF_DAY if self.short == HALF else ZERO

    def words(self, paid_unit):
        below = f"kurang = ½ {paid_unit}" if self.short == HALF else "kurang = tidak dihitung"
        return f"mulai {quantity_text(self.full_from)} {self.unit} = 1 {paid_unit} · {below}"

    def as_json(self):
        return {"unit": self.unit, "full_from": str(self.full_from), "short": self.short}


@dataclass(frozen=True)
class PieceRate:
    code: str
    label: str
    unit: str
    rate: Decimal
    source: str = MANUAL                     # G26-2
    operators: tuple = ()                    # employee ids (str) who enter it on the phone
    eligible: tuple = ()                     # employee ids (str) it can be entered for
    per_day: PerDay = None                   # G43-1a: entries in per_day.unit -> 1 / ½ / 0 per date
    ask_tool: bool = False                   # G43-1a: every entry names the vehicle or machine
    own_rates: tuple = ()                    # G43-1a: ((employee id, Decimal), ...) for people paid differently
    from_codes: tuple = ()                   # G43-1a: HARI_KERJA counts the days of these rates

    @property
    def from_production(self):
        """Entered per date (by HR or an operator): ProductionEntry rows."""
        return self.source == PRODUKSI

    @property
    def counted(self):
        """G43-1a: HARI_KERJA, worked out from other rates' entries; nothing is typed for it."""
        return self.source == HARI_KERJA

    @property
    def made(self):
        """Paid by payroll from the entries by itself: Item manual shows it read-only, typed items are ignored."""
        return self.from_production or self.counted

    @property
    def entry_unit(self):
        """What one entry is counted in: "trip" for Hari Fuso, the rate's own unit otherwise."""
        return self.per_day.unit if self.per_day else self.unit

    def rate_for(self, employee_id):
        """The rupiah per unit for this person: his own rate when HR set one, else the rate."""
        return dict(self.own_rates).get(str(employee_id).lower(), self.rate)

    def as_json(self):
        out = {"code": self.code, "label": self.label, "unit": self.unit, "rate": str(self.rate),
               "source": self.source, "operators": list(self.operators), "eligible": list(self.eligible)}
        # G43-1a: written only when used, so a rate without them is saved exactly as before
        if self.per_day:
            out["per_day"] = self.per_day.as_json()
        if self.ask_tool:
            out["ask_tool"] = True
        if self.own_rates:
            out["own_rates"] = {i: str(r) for i, r in self.own_rates}
        if self.from_codes:
            out["from_codes"] = list(self.from_codes)
        return out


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


def _per_day(raw, label, source, paid_unit):
    """G43-1a: the form's "Cara hitung per hari" -> PerDay or None ("Apa adanya"). Raises RateError."""
    if raw in (None, "", {}, False):
        return None
    if source != PRODUKSI:
        raise RateError(f"{label}: «Jadi hari» hanya untuk tarif yang dicatat per hari.")
    if not isinstance(raw, dict):
        raise RateError(f"{label}: cara hitung per hari tidak dikenal. Muat ulang halaman.")
    unit = str(raw.get("unit") or "").strip()
    if not unit:
        raise RateError(f"{label}: isi satuan yang dicatat, mis. trip.")
    if len(unit) > 15:
        raise RateError(f"{label}: satuan yang dicatat paling panjang 15 huruf.")
    if unit.lower() == paid_unit.lower():
        raise RateError(f"{label}: satuan yang dicatat ({unit}) harus beda dengan satuan yang dibayar ({paid_unit}). "
                        f"Untuk «{unit} = {unit}», pilih «Apa adanya».")
    full = parse_quantity(raw.get("full_from"))
    if not full:
        raise RateError(f"{label}: isi mulai berapa {unit} dihitung 1 {paid_unit}, lebih dari 0.")
    short = str(raw.get("short") or HALF)
    if short not in SHORTS:
        raise RateError(f"{label}: pilih «½ {paid_unit}» atau «tidak dihitung» untuk yang kurang dari {quantity_text(full)} {unit}.")
    return PerDay(unit, full, short)


def _own_rates(raw, label, eligible, unit):
    """G43-1a: {"<employee id>": "20000"} -> ((id, Decimal), ...) in the order of `eligible`. Empty values = none."""
    if raw in (None, "", {}):
        return ()
    if not isinstance(raw, dict) or len(raw) > MAX_PEOPLE:
        raise RateError(f"{label}: tarif sendiri tidak dikenal. Muat ulang halaman.")
    found = {}
    for k, v in raw.items():
        k = str(k or "").strip().lower()
        if not UUID.fullmatch(k):
            raise RateError(f"{label}: tarif sendiri untuk karyawan yang tidak dikenal. Muat ulang halaman.")
        if str(v if v is not None else "").strip() == "":
            continue
        if k not in eligible:
            raise RateError(f"{label}: tarif sendiri hanya untuk orang di daftar yang berhak menerima.")
        r = _rupiah_number(v)
        if r is None or r <= 0 or r > MAX_RATE or r != r.quantize(CENT):
            raise RateError(f"{label}: tarif sendiri harus rupiah per {unit}, lebih dari 0.")
        found[k] = r.quantize(CENT)
    return tuple((i, found[i]) for i in eligible if i in found)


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
            raise RateError(f"{label}: pilih diisi lewat Item manual, Dicatat per hari, atau Hari kerja.")
        operators = _people(row.get("operators"), label, "operator")
        eligible = _people(row.get("eligible"), label, "yang berhak")
        if source in (PRODUKSI, HARI_KERJA) and not eligible:
            raise RateError(f"{label}: pilih siapa saja yang berhak menerimanya.")
        per_day = _per_day(row.get("per_day"), label, source, unit)                       # G43-1a
        ask_tool = bool(row.get("ask_tool"))
        if ask_tool and source != PRODUKSI:
            raise RateError(f"{label}: «Tanya alat / kendaraan» hanya untuk tarif yang dicatat per hari.")
        own = _own_rates(row.get("own_rates"), label, eligible, unit)
        from_codes = ()
        if source == HARI_KERJA:
            if operators:
                raise RateError(f"{label}: hari kerja dihitung sendiri, tanpa operator.")
            codes = row.get("from_codes")
            if not isinstance(codes, list) or not codes or len(codes) > MAX_RATES:
                raise RateError(f"{label}: pilih dari catatan harian mana hari kerjanya dihitung.")
            from_codes = tuple(dict.fromkeys(str(c or "").strip() for c in codes))
        elif row.get("from_codes"):
            raise RateError(f"{label}: «dihitung dari» hanya untuk Hari kerja dari catatan harian.")
        out.append(PieceRate(code, label, unit, rate.quantize(CENT), source, operators, eligible,
                             per_day, ask_tool, own, from_codes))
    daily = {r.code: r for r in out if r.from_production}                                 # G43-1a
    for r in out:
        for c in r.from_codes:
            if c not in daily:
                raise RateError(f"{r.label}: hari kerja hanya bisa dihitung dari tarif yang dicatat per hari "
                                f"(tarif «{c}» tidak ada atau tidak dicatat per hari).")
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
