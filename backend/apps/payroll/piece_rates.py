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

G43-2a (24 Des 2026) — «Bagi hasil kendaraan» (source "bagi_hasil"; Ismet, supir Fuso BP 9325 TU, and any driver
or tenant later). The driver's trips are entries (ProductionEntry, quantity = trips, `route` = a route code) and the
fuel put into his vehicle is a log (FuelFill: liters x price per fill). His pay for the period:
    (fares of his trips - fuel cost) x share%   (never below 0)
  * share       "30"       the driver's percent of the net
  * fuel_price  "18500"    rupiah per liter offered when a fill is entered (each fill keeps its own price)
  * routes      [{"name": "Angkut Pasir (PT TNI - DKCB)", "fare": "450000", "liters": "15", "from": ""}, ...]
                a route's fare on a date is its row with the latest "from" on or before that date ("" = always), so a
                new fare from a date never changes the trips before it. "liters" (per trip) is only for the fuel check.
Uang makan per day with a trip: a «Hari kerja» rate counting this rate (its from_codes), with HR adding a day.

G43-2b (24 Des 2026) — «Kolom di Daftar gaji» (column) for every rate: where its slip line goes in the Daftar gaji
Excel and Laporan, like the company's own book (DKCB: Basri's Hari Fuso and Ismet's bagi hasil under Gaji Pokok, uang
makan harian under Uang Makan). "" = automatic, as before (kubikasi / semen -> Kubikasi, the rest -> Insentif /
Lainnya). Presentation only: the slip and the net never change; a payroll shows the columns set when it is printed.

Pure: no Django.

G48 (30 Des 2026) — two things a site with its own calendar needs, both off unless HR asks for them:
  * calendar  «Periode»: "calendar" = this rate pays the entries of the 1st to the last day of the month its payroll is
    named after (payroll Desember: 1 - 31 Des), whatever the company's own period is (26 Nov - 25 Des). The person, the
    slip and the pay date stay the same. Only for rates entered per date; a «Hari kerja» rate follows the rates it
    counts, which must share one period. The period of a rate with entries cannot change (payrun_views): a new rate.
  * extra_over  «Tambah 1x bila lebih dari ... jam sehari» on a «Hari kerja» rate: a date with more than that in the
    rates it counts gives 2 (a second meal above 18 hours). HR may set such a date to 0, 1 or 2.
"""
import re
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date as Date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_RATES = 10
MAX_PEOPLE = 500
MANUAL, PRODUKSI = "manual", "produksi"                                   # G26-2: "Diisi lewat"
HARI_KERJA = "hari_kerja"                                                  # G43-1a: counted, never typed
BAGI_HASIL = "bagi_hasil"                                                  # G43-2a: (fares - fuel) x share%
SOURCES = {MANUAL: "Item manual (HR)", PRODUKSI: "Dicatat per hari", HARI_KERJA: "Hari kerja dari catatan harian",
           BAGI_HASIL: "Bagi hasil kendaraan"}
MAX_ROUTES = 40
COLUMNS = {"base": "Gaji Pokok", "piece": "Kubikasi / Insentif Kubikasi", "meal": "Uang Makan",     # G43-2b
           "other_earning": "Insentif / Lainnya"}
MAX_FARE, MAX_LITERS = Decimal("100000000"), Decimal("9999.99")
HALF, NONE = "half", "none"                                                # G43-1a: per_day "short"
SHORTS = {HALF: "½ hari", NONE: "tidak dihitung"}
DAY_VALUES = (Decimal("0"), Decimal("0.5"), Decimal("1"))                  # what HR may set one date to
ONE, HALF_DAY, ZERO = Decimal("1"), Decimal("0.5"), Decimal("0")
TWO = Decimal("2")                                                         # G48: HARI_KERJA above extra_over
CALENDAR = "calendar"                                                      # G48: «Periode»: bulan kalender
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


def month_end(d):
    """G48: the last day of d's month."""
    return d.replace(day=monthrange(d.year, d.month)[1])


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
class Route:
    """G43-2a: one fare of one route, from a date (None = always)."""
    code: str
    name: str
    fare: Decimal
    liters: Decimal
    start: Date = None

    def as_json(self):
        return {"code": self.code, "name": self.name, "fare": str(self.fare), "liters": str(self.liters),
                "from": self.start.isoformat() if self.start else ""}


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
    share: Decimal = None                    # G43-2a: BAGI_HASIL, the driver's percent of the net
    fuel_price: Decimal = None               # G43-2a: rupiah per liter offered for a new fill
    routes: tuple = ()                       # G43-2a: (Route, ...)
    column: str = ""                         # G43-2b: Daftar gaji column ("" = automatic)
    calendar: bool = False                   # G48: pays the 1st - last day of the payroll's month
    extra_over: Decimal = None               # G48: HARI_KERJA, above this much on a date = 2

    @property
    def from_production(self):
        """Entered per date (by HR or an operator): ProductionEntry rows. G43-2a: also the trips of a bagi hasil."""
        return self.source in (PRODUKSI, BAGI_HASIL)

    @property
    def shared(self):
        """G43-2a: paid as (fares - fuel) x share%, not quantity x rate."""
        return self.source == BAGI_HASIL

    def route_on(self, code, d):
        """The Route (its fare) for a trip on date d, or None: the row with the latest start on or before d."""
        rows = [r for r in self.routes if r.code == code and (r.start is None or r.start <= d)]
        return max(rows, key=lambda r: r.start or Date.min) if rows else None

    def route_list(self):
        """[(code, name)] once per route, in the order HR wrote them (the latest name of each)."""
        names = {}
        for r in self.routes:
            names[r.code] = r.name
        return list(names.items())

    def share_of(self, net):
        """The driver's part of a period's net, whole rupiah (half up); 0 when the net is not above 0."""
        net = Decimal(net)
        if net <= 0:
            return Decimal("0")
        return (net * self.share / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    @property
    def counted(self):
        """G43-1a: HARI_KERJA, worked out from other rates' entries; nothing is typed for it."""
        return self.source == HARI_KERJA

    @property
    def made(self):
        """Paid by payroll from the entries by itself: Item manual shows it read-only, typed items are ignored."""
        return self.from_production or self.counted

    def span(self, start, end):
        """G48: the dates this rate pays in the payroll with period start..end."""
        return (end.replace(day=1), month_end(end)) if self.calendar else (start, end)

    def workday(self, total):
        """G48: HARI_KERJA, what a working date gives before HR's own count: 1, or 2 above extra_over."""
        return TWO if self.extra_over is not None and Decimal(total) > self.extra_over else ONE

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
        if self.column:                                                                   # G43-2b
            out["column"] = self.column
        if self.calendar and not self.counted:                                            # G48 (a counted one follows)
            out["period"] = CALENDAR
        if self.extra_over is not None:
            out["extra_over"] = str(self.extra_over)
        if self.shared:                                                                   # G43-2a
            out.update(share=str(self.share), fuel_price=str(self.fuel_price),
                       routes=[r.as_json() for r in self.routes])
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


def _routes(raw, label):
    """G43-2a: the route rows -> (Route, ...). Raises RateError."""
    if not isinstance(raw, list) or not raw:
        raise RateError(f"{label}: isi paling sedikit satu rute dengan ongkos per trip.")
    if len(raw) > MAX_ROUTES:
        raise RateError(f"{label}: paling banyak {MAX_ROUTES} baris rute.")
    out, seen = [], set()
    for n, row in enumerate(raw, 1):
        if not isinstance(row, dict):
            raise RateError(f"{label}: daftar rute tidak dikenal. Muat ulang halaman.")
        name = re.sub(r"\s+", " ", str(row.get("name") or "")).strip()
        if not name:
            raise RateError(f"{label}: rute ke-{n} belum diberi nama, mis. Angkut Pasir (PT TNI - DKCB).")
        if len(name) > 80:
            raise RateError(f"{label}: nama rute paling panjang 80 huruf ({name[:30]}...).")
        fare = _rupiah_number(row.get("fare"))
        if fare is None or fare <= 0 or fare > MAX_FARE or fare != fare.quantize(CENT):
            raise RateError(f"{label}: isi ongkos per trip untuk {name}, dalam rupiah, lebih dari 0.")
        liters = parse_quantity(row.get("liters"))
        if liters is None or liters > MAX_LITERS:
            raise RateError(f"{label}: solar per trip untuk {name} harus angka liter (boleh kosong), mis. 15.")
        start_text = str(row.get("from") or "").strip()
        try:
            start = Date.fromisoformat(start_text) if start_text else None
        except ValueError:
            raise RateError(f"{label}: tanggal «berlaku mulai» untuk {name} tidak dikenal.")
        code = code_of(name)
        if (code, start) in seen:
            raise RateError(f"{label}: rute {name} ada dua kali dengan «berlaku mulai» yang sama.")
        seen.add((code, start))
        out.append(Route(code, name, fare.quantize(CENT), liters, start))
    return tuple(out)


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
        if str(row.get("source") or "") == BAGI_HASIL:                                    # G43-2a: no rate per trip
            rate = Decimal("0")
        elif rate is None or rate <= 0 or rate > MAX_RATE or rate != rate.quantize(CENT):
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
        if source in (PRODUKSI, HARI_KERJA, BAGI_HASIL) and not eligible:
            raise RateError(f"{label}: pilih siapa saja yang berhak menerimanya.")
        per_day = _per_day(row.get("per_day"), label, source, unit)                       # G43-1a
        ask_tool = bool(row.get("ask_tool"))
        if ask_tool and source not in (PRODUKSI, BAGI_HASIL):
            raise RateError(f"{label}: «Tanya alat / kendaraan» hanya untuk tarif yang dicatat per hari.")
        own = _own_rates(row.get("own_rates"), label, eligible, unit)
        share = fuel_price = None
        routes = ()
        if source == BAGI_HASIL:                                                           # G43-2a
            if own:
                raise RateError(f"{label}: bagi hasil tidak memakai tarif sendiri; atur persennya.")
            share = parse_quantity(row.get("share"))
            if not share or share > 100:
                raise RateError(f"{label}: isi bagian karyawan dalam persen, lebih dari 0 sampai 100, mis. 30.")
            fuel_price = _rupiah_number(row.get("fuel_price"))
            if fuel_price is None or fuel_price <= 0 or fuel_price > MAX_RATE or fuel_price != fuel_price.quantize(CENT):
                raise RateError(f"{label}: isi harga solar per liter dalam rupiah, mis. 18.500.")
            routes = _routes(row.get("routes"), label)
            fuel_price = fuel_price.quantize(CENT)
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
        period = str(row.get("period") or "")                                             # G48
        if period not in ("", "payroll", CALENDAR):
            raise RateError(f"{label}: pilih periodenya dari daftar.")
        calendar = period == CALENDAR
        if calendar and source not in (PRODUKSI, BAGI_HASIL):
            raise RateError(f"{label}: periode «Bulan kalender» hanya untuk tarif yang dicatat per hari. Hari kerja "
                            f"mengikuti tarif yang dihitungnya.")
        extra = None
        if str(row.get("extra_over") if row.get("extra_over") is not None else "").strip():
            extra = parse_quantity(row.get("extra_over"))
            if source != HARI_KERJA:
                raise RateError(f"{label}: «Tambah 1x» hanya untuk Hari kerja dari catatan harian.")
            if not extra:
                raise RateError(f"{label}: isi lebih dari berapa sehari ditambah 1x, mis. 18, atau kosongkan.")
        column = str(row.get("column") or "")                                             # G43-2b
        if column and column not in COLUMNS:
            raise RateError(f"{label}: pilih kolom di Daftar gaji dari daftar.")
        out.append(PieceRate(code, label, unit, rate.quantize(CENT), source, operators, eligible,
                             per_day, ask_tool, own, from_codes, share, fuel_price, routes, column, calendar, extra))
    daily = {r.code: r for r in out if r.from_production}                                 # G43-1a
    for r in out:
        for c in r.from_codes:
            if c not in daily:
                raise RateError(f"{r.label}: hari kerja hanya bisa dihitung dari tarif yang dicatat per hari "
                                f"(tarif «{c}» tidak ada atau tidak dicatat per hari).")
    return [_follow(r, [daily[c] for c in r.from_codes]) if r.from_codes else r for r in out]


def _follow(r, sources):
    """G48: a «Hari kerja» rate pays the period of the rates it counts; they must agree on it (and, for extra_over, on
    what is counted: hours with hours)."""
    if len({s.calendar for s in sources}) > 1:
        a, b = (next(s.label for s in sources if s.calendar is c) for c in (True, False))
        raise RateError(f"{r.label}: «{a}» memakai bulan kalender dan «{b}» periode payroll. Buat satu tarif hari kerja "
                        f"untuk masing-masing.")
    if r.extra_over is not None and len({s.entry_unit.lower() for s in sources}) > 1:
        raise RateError(f"{r.label}: «Tambah 1x» butuh catatan dengan satuan yang sama "
                        f"({', '.join(sorted({s.entry_unit for s in sources}))}).")
    return replace(r, calendar=sources[0].calendar)


def daftar_columns(raw):
    """G43-2b: {code: Daftar gaji column} of the rates where HR chose one (the others stay automatic)."""
    return {code: r.column for code, r in by_code(raw).items() if r.column}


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
