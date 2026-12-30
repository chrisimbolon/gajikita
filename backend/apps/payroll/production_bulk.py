# =============================================================================
# === backend/apps/payroll/production_bulk.py ===
# =============================================================================
"""
G45-2a (28 Des 2026) — «Isi sekaligus»: a whole period of karyawan tidak tetap in one go, in a table on screen or
with SeeGaji's Excel template (production_template.py). The same for every company: jenis, routes and people come from
its own Tarif per satuan.

Anthony (GMeet 27 Des): "mass / bulk upload hitungan karyawan tidak tetap, komponen gaji". His field sheets are one
row per date with a job, a vehicle and trips or hours; a driver with bagi hasil has a fuel log beside it.

Three kinds of row, whichever way they arrive:
  entry  a day's trips / hours of one person (ProductionEntry). «Hitung hari» counts that date by hand (1 / ½ / 0,
         with a reason), also for a «Hari kerja» rate (uang makan on a day without a trip)
  fuel   Isi solar of a bagi hasil rate (FuelFill)
  item   Komponen gaji: a monthly extra or deduction in rupiah (an Item manual item of that month's draft payroll).
         Kasbon / pinjaman is refused here: it lives in Pinjaman & kasbon, so it can never be deducted twice.

One rule, one place: rows are saved by the very functions the one-by-one screens use (production.add_entry, add_fill,
set_day_fix), so a row refused there is refused here with the same words.

What a row means against what SeeGaji already has (plan_group), per person, jenis and date:
  new      nothing like it yet: added
  same     exactly there already: skipped, so sending the same file twice adds nothing
  changed  SeeGaji has another number, route or vehicle on that date: nothing happens until HR chooses "replace" (the
           old row takes the new values) or "add" (a second row beside it)
  error    cannot be saved, with the reason; the other rows can still be saved
Nothing is ever deleted: rows only SeeGaji has stay.

Preview = the save itself, inside a transaction that is rolled back: the rupiah shown are payroll's own. The answer
carries a checksum over the month, the rows, the choices, what each row will do and the result. Saving needs that
checksum, so what is saved is exactly what was previewed: another file, or somebody changing an entry or a rate in
between, asks for a new preview.

Every save is kept as a ProductionUpload with its changes, and can be undone as a whole while the payroll is open and
nobody changed those rows since.

  GET  /api/hr/production/bulk/?month=2026-12            what the table needs (people, jenis, routes, vehicles, komponen)
  POST /api/hr/production/bulk/                          JSON {month, rows, choices, commit, checksum} or multipart
                                                         {file, month, choices (JSON), commit, checksum};
                                                         download=errors -> an .xlsx with only the refused rows
  GET  /api/hr/production/bulk/template/?month=2026-12   the .xlsx template
  GET  /api/hr/production/bulk/uploads/                  the last 10 saves
  POST /api/hr/production/bulk/uploads/<id>/undo/
Staf HR with Produksi «Ubah»: entries and fuel, never komponen gaji, never her own rows, no rupiah in any answer.
"""
import difflib
import hashlib
import json
import re
from collections import defaultdict
from datetime import date as Date, timedelta
from decimal import Decimal

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.money import NoMoneyForStaff
from apps.organizations.permissions import OWN, IsCompanyHR, IsCompanyStaffRead, is_staff, own_employee_id

from . import final_pay
from . import item_grid as I
from . import piece_rates as P
from . import production as D
from .loans import month_text
from .models import (FuelFill, PayrollSettings, PayRun, PayRunItem, PayRunLine, ProductionDayFix, ProductionEntry,
                     ProductionUpload)

ENTRY, FUEL, ITEM = "entry", "fuel", "item"
NEW, SAME, CHANGED, ERROR = "new", "same", "changed", "error"
REPLACE, ADD = "replace", "add"
MAX_ROWS = 2000
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
STALE = ("Ada yang berubah sejak pratinjau (file, pilihan, atau data di SeeGaji). Periksa pratinjau yang baru, lalu "
         "simpan lagi.")
KASBON = "Kasbon dan pinjaman dicatat di Payroll → Pinjaman & kasbon, supaya tidak terpotong dua kali."
ITEM_HR_ONLY = "Komponen gaji hanya bisa diisi HR."


class BulkError(Exception):
    """The whole request cannot be read; the message is what HR sees."""


def clean(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def key(v):
    """'Fuso BP 9325-TU' == 'fuso bp 9325 tu'."""
    return re.sub(r"[^a-z0-9]", "", clean(v).lower())


def blank_row(row, sheet, kind):
    """One row, whichever way it came. date .. reason are what was written; the rest is worked out here."""
    return {"row": row, "sheet": sheet, "kind": kind, "date": None, "employee_no": "", "name": "", "emp": None,
            "code": "", "label": "", "route": "", "tool": "", "quantity": "", "price": "", "note": "", "day": "",
            "reason": "", "error": None, "warnings": [], "status": None, "match": None, "choice": None, "saved": False}


# ── planning: what each row means (pure) ────────────────────────────────────────────────────────────────────────
def plan_group(have, rows):
    """One person, one jenis, one date. have = [(id, (value, ...))] in SeeGaji; rows = [(value, ...)] from HR; a value
    tuple starts with the quantity. -> [(status, id or None)] in the order of rows.
    First the exact ones; what is left on both sides is paired (most alike first) as "changed": a corrected number,
    route or vehicle must never quietly become a second trip."""
    left, out = list(have), [None] * len(rows)
    for i, r in enumerate(rows):
        hit = next((h for h in left if h[1] == r), None)
        if hit:
            left.remove(hit)
            out[i] = (SAME, hit[0])
    pairs = sorted(((sum(a == b for a, b in zip(h[1], r)), -i, -j) for i, r in enumerate(rows) if out[i] is None
                    for j, h in enumerate(left)), reverse=True)
    used = set()
    for _, i, j in pairs:
        if out[-i] is None and -j not in used:
            used.add(-j)
            out[-i] = (CHANGED, left[-j][0])
    return [x or (NEW, None) for x in out]


def tool_hint(tool, known):
    """A vehicle nobody used before that looks like a known one: "BP 9325 BU" next to "BP 9325 TU". Pure."""
    names = {key(k): k for k in known if key(k)}
    k = key(tool)
    if not k or k in names:
        return None
    near = difflib.get_close_matches(k, list(names), n=1, cutoff=0.85)
    return names[near[0]] if near else None


# ── what the company has ────────────────────────────────────────────────────────────────────────────────────────
class Book:
    """Everything the rows of one month are checked against."""

    def __init__(self, org, month):
        self.org, self.month = org, month
        self.cfg = PayrollSettings.for_org(org)
        self.start, self.end = D.engine.period_for(month.year, month.month, self.cfg.period_start_day)
        self.rates = D.made_rates(self.cfg)
        self.run = PayRun.objects.filter(organization=org, period_start=self.start).first()
        self.components = components(self.run, P.by_code(self.cfg.piece_rates))

    @property
    def shared(self):
        return [r for r in self.rates.values() if r.shared]

    def tools(self):
        """The vehicles / machines written in the last year, most used first."""
        since, count, name = self.end - timedelta(days=365), defaultdict(int), {}
        for m in (ProductionEntry, FuelFill):
            for t in m.objects.filter(organization=self.org, date__gte=since).exclude(tool="").values_list("tool", flat=True):
                count[key(t)] += 1
                name.setdefault(key(t), t)
        return [name[k] for k in sorted(count, key=lambda k: (-count[k], name[k]))][:200]

    def people(self):
        """Who a row can be for: everyone entitled to a rate; for komponen gaji also everyone in that payroll."""
        ids = {i for r in self.rates.values() for i in r.eligible}
        qs = Employee.objects.filter(organization=self.org)
        named = [e for e in qs.filter(pk__in=ids).order_by("full_name") if not (e.end_date and e.end_date < self.start)]
        paid = list(qs.filter(pay_lines__run=self.run).order_by("full_name")) if self.run else []
        return named, paid


def components(run, rates):
    """{code: column} HR may fill in rupiah: the Item manual columns, without the rates, loans and hak akhir."""
    if run is not None:
        cols = I.columns_of(run, rates)
    else:
        cols = [{"code": c, "label": l, "kind": k, "recurring": False} for c, l, k in I.STANDARD]
        if rates:
            cols = [c for c in cols if c["code"] != "kubikasi"]
    loans = set(PayRunItem.objects.filter(line__run=run, loan__isnull=False).values_list("code", flat=True)) if run else set()
    return {c["code"]: c for c in cols
            if c["code"] not in rates and c["code"] != "pinjaman" and c["code"] not in loans
            and not c["code"].startswith(final_pay.PREFIX) and c["code"] != final_pay.TAX_CODE}


# ── reading the table's JSON (the Excel is read in production_template.py) ─────────────────────────────────────
def table_rows(raw, book):
    """[{type, date, employee, code, route, tool, quantity, price, note, day, reason}] -> rows."""
    if not isinstance(raw, list):
        raise BulkError("Tidak ada baris yang diisi.")
    if len(raw) > MAX_ROWS:
        raise BulkError(f"Paling banyak {MAX_ROWS} baris sekali simpan.")
    ids = {str((r or {}).get("employee") or "").lower() for r in raw if isinstance(r, dict)}
    people = {str(e.pk): e for e in Employee.objects.filter(organization=book.org,
                                                            pk__in=[i for i in ids if P.UUID.fullmatch(i)])}
    out = []
    for n, r in enumerate(raw, start=1):
        if not isinstance(r, dict) or r.get("type") not in (ENTRY, FUEL, ITEM):
            raise BulkError("Ada baris yang tidak dikenal. Muat ulang halaman.")
        x = blank_row(n, "Tabel", r["type"])
        for f in ("route", "tool", "quantity", "price", "note", "day", "reason", "code"):
            x[f] = clean(r.get(f))
        x["emp"] = people.get(str(r.get("employee") or "").lower())
        if x["emp"] is None:
            x["error"] = "Pilih karyawannya."
        else:
            x["employee_no"], x["name"] = x["emp"].employee_no, x["emp"].full_name
        if x["kind"] != ITEM:
            try:
                x["date"] = Date.fromisoformat(clean(r.get("date")))
            except ValueError:
                x["error"] = x["error"] or "Pilih tanggalnya."
        out.append(x)
    return out


def out_of_period(book, x):
    """Why this row's date is not paid in this payroll, or None. G48: by the dates of its own rate."""
    r = book.rates.get(x["code"])
    if r is None and x["kind"] == FUEL and x["emp"]:                                     # jenis left empty: his only one
        r = next((s for s in book.shared if str(x["emp"].pk) in s.eligible), None)
    a, b = r.span(book.start, book.end) if r else (book.start, book.end)
    if a <= x["date"] <= b:
        return None
    return (f"Tanggal {x['date']:%d-%m-%Y} di luar periode {month_text(book.month)}"
            f"{f' untuk {r.label}' if r and r.calendar else ''} ({a:%d-%m-%Y} s/d {b:%d-%m-%Y}).")


# ── checking one row against the settings, before looking at what is there ──────────────────────────────────────
def check(book, x, own_employee, staff, today):
    """Fill in label / rate / value; the reason in x["error"] when the row can't be used."""
    if x["error"]:
        return
    if own_employee and str(x["emp"].pk) == own_employee:
        x["error"] = OWN
    elif x["kind"] == ITEM:
        _check_item(book, x, staff)
    elif out_of_period(book, x):
        x["error"] = out_of_period(book, x)
    elif x["date"] > today:
        x["error"] = "Tanggalnya belum lewat."
    elif x["kind"] == FUEL:
        _check_fuel(book, x)
    else:
        _check_entry(book, x)


def _check_entry(book, x):
    r = book.rates.get(x["code"])
    if r is None:
        x["error"] = "Jenis kosong atau tidak ada di Tarif per satuan. Pilih dari daftar."
        return
    x["rate"], x["label"] = r, r.label
    if str(x["emp"].pk) not in r.eligible:
        x["error"] = D.entry_problem(r, x["emp"].pk, book.start, book.end, False)
        return
    x["value"] = None
    if x["route"] and not r.shared:
        x["warnings"].append(f"Rute tidak dipakai untuk {r.label}.")
        x["route"] = ""
    if x["day"]:
        two = r.extra_over is not None                                                   # G48
        v = D.parse_day_value(x["day"], two)
        if v is False or (r.counted and v == P.HALF_DAY):
            x["error"] = f"Hitung hari: isi {'2, 1 atau 0' if two else '1 atau 0' if r.counted else '1, ½ atau 0'}, atau kosongkan."
        elif r.per_day is None and not r.counted:
            x["error"] = f"Hitung hari tidak dipakai untuk {r.label}: dihitung apa adanya. Kosongkan."
        elif not x["reason"]:
            x["error"] = "Hitung hari diisi: tulis juga alasannya."
        else:
            x["value"] = v
    if x["error"]:
        return
    if r.counted:
        if x["quantity"]:
            x["error"] = f"{r.label} dihitung sendiri dari catatan harian. Untuk mengubah satu hari, isi Hitung hari (1 / 0), bukan Jumlah."
        elif x["value"] is None:
            x["error"] = f"{r.label}: isi Hitung hari (1 = dihitung, 0 = tidak) dan alasannya."
        return
    q = P.parse_quantity(x["quantity"], r.entry_unit)
    if not q:
        x["error"] = f"Isi jumlah {r.entry_unit}, lebih dari 0 (pakai koma untuk desimal, mis. 7,5)."
    else:
        x["q"] = q


def _check_fuel(book, x):
    mine = [r for r in book.shared if str(x["emp"].pk) in r.eligible]
    r = next((r for r in mine if r.code == x["code"]), None) if x["code"] else (mine[0] if len(mine) == 1 else None)
    if r is None:
        x["error"] = ("Pilih jenis bagi hasilnya: orang ini punya lebih dari satu." if len(mine) > 1 and not x["code"]
                      else f"{x['emp'].full_name} tidak punya tarif bagi hasil kendaraan itu. Diatur di Pengaturan payroll.")
        return
    x["rate"], x["label"], x["code"] = r, f"Isi solar · {r.label}", r.code
    x["q"] = P.parse_quantity(x["quantity"], "L")
    price = r.fuel_price if x["price"] == "" else P._rupiah_number(x["price"])
    if not x["q"]:
        x["error"] = "Isi jumlah liter, lebih dari 0 (pakai koma untuk desimal, mis. 72,5)."
    elif not price:
        x["error"] = "Isi harga solar per liter dalam rupiah, mis. 18.500."
    else:
        x["p"] = price


def _check_item(book, x, staff):
    if staff:
        x["error"] = ITEM_HR_ONLY
        return
    c = book.components.get(x["code"])
    if c is None:
        x["error"] = KASBON if x["code"] == "pinjaman" else "Komponen kosong atau tidak ada di daftar. Pilih dari daftar."
        return
    x["label"], x["column"] = c["label"], c
    amount = I._amount(x["quantity"])
    if not amount or amount != amount.to_integral_value():
        x["error"] = "Isi jumlah rupiah, lebih dari 0, mis. 35.000."
    elif book.run is None:
        x["error"] = f"Payroll {month_text(book.month)} belum dibuat. Buat dulu di Payroll, lalu unggah lagi."
    elif book.run.is_locked:
        x["error"] = I.LOCKED
    else:
        x["q"] = amount
        x["line"] = PayRunLine.objects.filter(run=book.run, employee=x["emp"]).first()
        if x["line"] is None:
            x["error"] = f"{x['emp'].full_name} belum ada di Payroll {month_text(book.month)}. Klik Hitung ulang di payroll itu dulu."


# ── comparing with what SeeGaji has ─────────────────────────────────────────────────────────────────────────────
def compare(book, rows):
    """Set status / match (the row in SeeGaji it is about) / was on every row without an error."""
    groups = defaultdict(list)
    for x in rows:
        if not x["error"]:
            groups[(x["kind"], x["emp"].pk, x["code"], x["date"])].append(x)
    for (kind, emp, code, d), xs in groups.items():
        if kind == ITEM:
            _compare_item(xs)
        else:
            days = {x["value"] for x in xs if x.get("value") is not None}
            if len(days) > 1:
                for x in xs:
                    x["error"] = "Hitung hari berbeda-beda untuk orang, jenis dan tanggal yang sama. Isi satu angka saja."
                continue
            if kind == FUEL:
                have = list(FuelFill.objects.filter(organization=book.org, employee=emp, code=code, date=d).order_by("created_at"))
                shape = lambda o: (o.liters, key(o.tool), o.price)
                mine = [(x["q"], key(x["tool"]), x["p"].quantize(P.CENT)) for x in xs]
            elif xs[0]["rate"].counted:
                _compare_day(book, xs, None)
                continue
            else:
                have = list(ProductionEntry.objects.filter(organization=book.org, employee=emp, code=code, date=d).order_by("created_at"))
                shape = lambda o: (o.quantity, key(o.tool), o.route)
                mine = [(x["q"], key(x["tool"]), x["route"]) for x in xs]
            by_id = {o.pk: o for o in have}
            for x, (st, pk) in zip(xs, plan_group([(o.pk, shape(o)) for o in have], mine)):
                x["status"], x["match"] = st, by_id.get(pk)
            if kind == ENTRY:
                _compare_day(book, [x for x in xs if x.get("value") is not None], sum((o.quantity for o in have), Decimal("0")))
    seen = {}
    for x in rows:                                                                       # the same line written twice
        if x["error"] or x["kind"] == ITEM or x["status"] != NEW:
            continue
        k = (x["kind"], x["emp"].pk, x["code"], x["date"], x["route"], key(x["tool"]), x.get("q"), key(x["note"]))
        if k in seen:
            x["warnings"].append(f"Sama persis dengan baris {seen[k]}. Hapus bila tertulis dua kali.")
        seen.setdefault(k, x["row"])


def _fix_of(book, x):
    return ProductionDayFix.objects.filter(organization=book.org, employee=x["emp"], code=x["code"], date=x["date"]).first()


def _compare_day(book, xs, recorded):
    """Hitung hari: recorded = what SeeGaji has entered that date (None for a «Hari kerja» rate)."""
    for n, x in enumerate(xs):
        fix = _fix_of(book, x)
        if recorded is None:
            x["status"] = SAME if n or (fix and fix.value == x["value"]) else CHANGED if fix else NEW
            x["match"] = fix
        elif x["status"] == SAME and not n:
            now = fix.value if fix else x["rate"].per_day.value(recorded)
            if now != x["value"]:
                x["status"], x["day_only"], x["now"] = CHANGED, True, now


def _compare_item(xs):
    if len(xs) > 1:
        for x in xs:
            x["error"] = "Komponen yang sama ditulis lebih dari sekali untuk orang ini. Jumlahkan dalam satu baris."
        return
    x = xs[0]
    items = list(PayRunItem.objects.filter(line=x["line"], code=x["code"]))
    if len(items) > 1:
        x["error"] = "Sudah ada lebih dari satu item ini di slipnya. Ubah di rincian karyawan."
    elif items:
        x["match"], x["status"] = items[0], SAME if items[0].amount == x["q"] else CHANGED
    else:
        x["status"] = NEW


def was_text(x):
    """What SeeGaji has now, for a changed row; the rupiah part apart (stripped for staff)."""
    o = x["match"]
    if x.get("day_only"):
        return f"dihitung {P.quantity_text(x['now'])} {x['rate'].unit}", None
    if x["kind"] == ITEM:
        return "", whole(o.amount)
    if isinstance(o, ProductionDayFix):
        return f"dihitung {P.quantity_text(o.value)} {x['rate'].unit}", None
    if x["kind"] == FUEL:
        return " · ".join(t for t in (f"{P.quantity_text(o.liters)} L", o.tool) if t), str(o.price)
    names = dict(x["rate"].route_list())
    return " · ".join(t for t in (f"{P.quantity_text(o.quantity)} {o.unit}", names.get(o.route, o.route), o.tool,
                                  f"No. {o.ref}" if o.ref else "") if t), None


# ── applying (inside the caller's transaction) ──────────────────────────────────────────────────────────────────
class _Refuse(Exception):
    pass


def _ok(result):
    value, problem = result
    if problem:
        raise _Refuse(problem)
    return value


FIELDS = {ProductionEntry: ("quantity", "route", "tool", "note"), FuelFill: ("liters", "price", "tool", "note")}


def state(o):
    return {f: str(getattr(o, f)) for f in FIELDS[type(o)]}


def _change(book, user, by, x):
    """"replace": the row in SeeGaji takes the new values (a note only when HR wrote one)."""
    o = type(x["match"]).objects.select_for_update().get(pk=x["match"].pk)
    if D.date_locked(book.org.id, o.date, D.is_calendar(book.rates, o.code)):            # G48
        raise _Refuse(D.LOCKED)
    if x["kind"] == ENTRY:                                              # the same checks as a new one: route, vehicle
        r = x["rate"]
        if r.ask_tool and not x["tool"]:
            raise _Refuse(f"Isi alat / kendaraan untuk {r.label}, mis. Fuso BP 8850 BU.")
        if r.shared and r.route_on(x["route"], x["date"]) is None:
            raise _Refuse(f"Pilih rutenya (ongkos per trip diatur di Pengaturan payroll → {r.label}).")
    elif x["q"] > D.MAX_FUEL_LITERS or x["p"] > P.MAX_RATE:
        raise _Refuse("Liter atau harga solar terlalu besar.")
    if len(x["tool"]) > D.MAX_TOOL or len(x["note"]) > D.MAX_NOTE:
        raise _Refuse(f"Alat / kendaraan paling panjang {D.MAX_TOOL} huruf, catatan {D.MAX_NOTE} huruf.")
    before = state(o)
    if x["kind"] == FUEL:
        o.liters, o.price = x["q"], x["p"].quantize(P.CENT)
    else:
        o.quantity, o.route = x["q"], x["route"]
    o.tool, o.note = x["tool"], x["note"] or o.note
    o.save(update_fields=list(FIELDS[type(o)]))
    o.refresh_from_db()
    unit = "L" if x["kind"] == FUEL else o.unit
    old = before.get("quantity") or before.get("liters")
    record_audit(organization=book.org, actor=user, target=o,
                 action="payroll.fuel_change" if x["kind"] == FUEL else "payroll.production_change",
                 summary=f"{x['label']} {x['emp'].full_name} {o.date:%d-%m-%Y}: {P.quantity_text(old)} {unit} -> "
                         f"{P.quantity_text(x['q'])} {unit}, diubah {by} (isi sekaligus)", before=before, after=state(o))
    return {"t": "change", "m": x["kind"], "id": str(o.pk), "date": o.date.isoformat(), "before": before, "after": state(o)}


def _apply_day(book, user, by, x):
    fix = _fix_of(book, x)
    before = {"value": str(fix.value), "reason": fix.reason, "by": fix.set_by_name} if fix else None
    _ok(D.set_day_fix(org=book.org, user=user, by_name=by, rate=x["rate"], recalc=False,
                      body={"employee": str(x["emp"].pk), "date": x["date"].isoformat(), "value": x["day"],
                            "reason": x["reason"]}))
    fix = _fix_of(book, x)
    after = {"value": str(fix.value.quantize(P.CENT)), "reason": fix.reason, "by": fix.set_by_name} if fix else None
    if before == after:
        return []
    return [{"t": "day", "employee": str(x["emp"].pk), "code": x["code"], "date": x["date"].isoformat(),
             "before": before, "after": after}]


def _apply_item(book, user, x):
    col, item, line = x["column"], x["match"], x["line"]
    before = str(item.amount) if item else None
    if item is None:
        item = PayRunItem.objects.create(organization=book.org, line=line, kind=col["kind"], code=x["code"],
                                         label=col["label"], amount=x["q"], recurring=bool(col.get("recurring")),
                                         note=x["note"][:255])
    else:
        item.amount = x["q"]
        item.save(update_fields=["amount"])
    record_audit(organization=book.org, actor=user, action="payroll.item_grid", target=line,
                 summary=f"{book.run.name} · {x['emp'].full_name}: {col['label']} "
                         f"{D.rp(before) + ' -> ' if before else ''}{D.rp(x['q'])} (isi sekaligus)",
                 before={"code": x["code"], "amount": before}, after={"code": x["code"], "amount": str(x["q"])})
    return [{"t": "change" if before else "add", "m": ITEM, "id": str(item.pk), "date": book.start.isoformat(),
             "before": {"amount": before} if before else None, "after": {"amount": str(x["q"].quantize(P.CENT))}}]


def _apply_row(book, user, by, x, today):
    """-> [changes]; _Refuse with the reason when the row can't be saved (the caller rolls the row back)."""
    if x["kind"] == ITEM:
        return _apply_item(book, user, x)
    out = []
    body = {"date": x["date"].isoformat(), "employee": str(x["emp"].pk), "tool": x["tool"], "note": x["note"]}
    if x["kind"] == FUEL:
        if x["status"] == CHANGED and x["choice"] == REPLACE:
            return [_change(book, user, by, x)]
        o = _ok(D.add_fill(org=book.org, user=user, by_name=by, rate=x["rate"], today=today, recalc=False,
                           body={**body, "liters": x["quantity"], "price": x["price"]}))
        o.refresh_from_db()
        return [{"t": "add", "m": FUEL, "id": str(o.pk), "date": o.date.isoformat(), "after": state(o)}]
    if not x["rate"].counted and not x.get("day_only"):
        if x["status"] == CHANGED and x["choice"] == REPLACE:
            out.append(_change(book, user, by, x))
        else:
            o = _ok(D.add_entry(org=book.org, user=user, by_name=by, source=ProductionEntry.Source.HR, rate=x["rate"],
                                body={**body, "quantity": x["quantity"], "route": x["route"]}, today=today,
                                by_operator=False, recalc=False))
            o.refresh_from_db()
            out.append({"t": "add", "m": ENTRY, "id": str(o.pk), "date": o.date.isoformat(), "after": state(o)})
    if x.get("value") is not None:
        out += _apply_day(book, user, by, x)
    return out


def wanted(x):
    return not x["error"] and (x["status"] == NEW or (x["status"] == CHANGED and x["choice"] is not None))


def choices_of(x):
    if x["error"] or x["status"] != CHANGED:
        return []
    return [REPLACE] if x["kind"] == ITEM or x.get("day_only") or x["rate"].counted else [REPLACE, ADD]


# ── the whole run ───────────────────────────────────────────────────────────────────────────────────────────────
def money_of(book, rows):
    """{employee id: {"pay", "net", "warnings"}}: what the made rates and komponen of the rows give each person, and
    his net in that payroll (None when he isn't in it)."""
    ids = {x["emp"].pk for x in rows if x["emp"]}
    pay = D.period_pay(book.org.id, book.rates, list(ids), book.start, book.end) if ids and book.rates else {}
    codes = {x["code"] for x in rows if x["kind"] == ITEM}
    out = {i: {"pay": Decimal("0"), "net": None, "warnings": []} for i in ids}
    for (emp, code), p in pay.items():
        for i in ids:
            if str(i) == emp:
                out[i]["pay"] += p.amount
                if p.share is not None:
                    out[i]["warnings"] += D.share_warnings(book.rates[code], p.share)
    if book.run:
        for i in PayRunItem.objects.filter(line__run=book.run, line__employee__in=ids, code__in=codes).select_related("line"):
            out[i.line.employee_id]["pay"] += i.amount if i.kind == PayRunItem.Kind.EARNING else -i.amount
        for line in PayRunLine.objects.filter(run=book.run, employee__in=ids):
            out[line.employee_id]["net"] = line.net
    return out


def effect(book, rows):
    """What each saved row gives, for the screen: ("1 hari", rupiah). A «Jadi hari» date counts once: on its first
    row; the others of that date say so."""
    first = {}
    for x in rows:
        if not x["saved"] or x["kind"] == ITEM:
            continue
        r, emp = x["rate"], str(x["emp"].pk)
        if x["kind"] == FUEL:
            x["counted"], x["worth"] = f"{P.quantity_text(x['q'])} L", -(x["q"] * x["p"])
        elif r.shared:
            x["counted"] = f"{P.quantity_text(x['q'])} trip"
            x["worth"] = x["q"] * r.route_on(x["route"], x["date"]).fare
        elif r.per_day or r.counted:
            k = (emp, x["code"], x["date"])
            if k in first:
                x["counted"] = f"dihitung di baris {first[k]}"
                continue
            first[k] = x["row"]
            p = D.paid_quantities(book.org.id, book.rates, [emp], x["date"], x["date"]).get((emp, x["code"]))
            q = p.quantity if p else Decimal("0")
            x["counted"], x["worth"] = f"{P.quantity_text(q)} {r.unit}".replace("0,5 ", "½ "), q * r.rate_for(emp)
        else:
            x["counted"], x["worth"] = f"{P.quantity_text(x['q'])} {r.unit}", P.amount(x["q"], r.rate_for(emp))


def hints(book, rows):
    """Soft remarks: an unknown vehicle that looks like a known one, fuel for another vehicle than the trips, more hours
    than a day has (G45-2b: 30 typed for 3,0)."""
    known = book.tools()
    hours = defaultdict(Decimal)
    timed = [x for x in rows if x["kind"] == ENTRY and not x["error"] and x.get("q") and key(x["rate"].entry_unit) == "jam"]
    for x in timed:
        hours[(x["emp"].pk, x["date"])] += x["q"]
    for x in timed:
        total = hours[(x["emp"].pk, x["date"])]
        if total > 24:
            x["warnings"].append(f"{P.quantity_text(total)} jam dalam satu hari. Salah ketik?")
    trips = defaultdict(set)
    for x in rows:
        if x["kind"] == ENTRY and not x["error"] and x["rate"].shared and x["tool"]:
            trips[(x["emp"].pk, x["code"])].add(x["tool"])
    for x in rows:
        if x["error"] or x["kind"] == ITEM or not x["tool"]:
            continue
        like = tool_hint(x["tool"], known)
        if like is None and x["kind"] == FUEL:
            mine = trips[(x["emp"].pk, x["code"])]
            if mine and key(x["tool"]) not in {key(t) for t in mine}:
                like = sorted(mine)[0]
        if like:
            x["warnings"].append(f"Kendaraan «{x['tool']}» tidak sama dengan «{like}». Salah ketik?")


class _Preview(Exception):
    pass


def run(org, user, by, month, rows, *, choices=None, commit=False, expected="", source="table", file_name="",
        own_employee=None, staff=False):
    """Check, compare, apply; roll back unless commit. -> the answer. BulkError when nothing can be saved or when what
    would be saved is not what was previewed."""
    choices, today, answer = choices or {}, timezone.localdate(), {}
    try:
        with transaction.atomic():
            if commit:                                                       # one save at a time per company
                PayrollSettings.objects.select_for_update().filter(organization=org).first()
            book = Book(org, month)
            for x in rows:
                check(book, x, own_employee, staff, today)
            compare(book, rows)
            for x in rows:
                c = choices.get(f"{x['sheet']}:{x['row']}")
                x["choice"] = c if c in choices_of(x) else None
            hints(book, rows)
            before, changes = money_of(book, rows), []
            # rows with Hitung hari last within their date: they count the day as it ends up
            order = sorted((x for x in rows if wanted(x)),
                           key=lambda x: (x["kind"], str(x["emp"].pk), x["code"], x["date"] or book.start,
                                          x.get("value") is not None, x["row"]))
            for x in order:
                try:
                    with transaction.atomic():
                        changes += _apply_row(book, user, by, x, today)
                        x["saved"] = True
                except _Refuse as err:
                    x["error"], x["status"] = str(err), ERROR
            touched = defaultdict(lambda: (set(), set()))                    # G48: (payroll period, calendar month)
            for x in rows:
                if x["saved"]:
                    touched[x["emp"].pk][x["kind"] != ITEM and x["rate"].calendar].add(x["date"] or book.start)
            for emp, days in touched.items():
                D.recalc_lines(org, emp, *days)
            effect(book, rows)
            answer = describe(book, rows, before, money_of(book, rows))
            answer["checksum"] = fingerprint(month, rows, answer)
            if not commit:
                raise _Preview()
            if not answer["counts"]["will_save"]:
                raise BulkError("Belum ada yang bisa disimpan: semua baris sudah ada di SeeGaji, perlu dipilih, atau "
                                "perlu diperbaiki.")
            if expected != answer["checksum"]:
                raise BulkError(STALE)
            up = ProductionUpload.objects.create(
                organization=org, source=source, file_name=file_name[:200], period_start=book.start,
                period_end=book.end, changes=changes, uploaded_by=user, uploaded_by_name=by[:120],
                summary={"rows": answer["counts"]["will_save"], "people": len(touched),
                         "names": sorted({x["emp"].full_name for x in rows if x["saved"]})[:50]})
            record_audit(organization=org, actor=user, action="payroll.production_upload", target=up,
                         summary=f"Isi sekaligus {month_text(month)} ({file_name or 'tabel'}): "
                                 f"{answer['counts']['will_save']} baris, {len(touched)} orang, oleh {by}",
                         after={"upload": str(up.pk), **answer["counts"]})
            answer.update(saved=True, upload=upload_payload(up, user, staff),
                          message=f"{answer['counts']['will_save']} baris disimpan untuk {len(touched)} orang."
                                  + (" Payroll yang masih draft sudah dihitung ulang." if book.run else ""))
    except _Preview:
        pass
    return answer


def describe(book, rows, before, after):
    out, people = [], {}
    for x in rows:
        was, was_amount = was_text(x) if x["status"] == CHANGED else ("", None)
        rate = x.get("rate")
        out.append({
            "id": f"{x['sheet']}:{x['row']}", "sheet": x["sheet"], "row": x["row"], "type": x["kind"],
            "status": ERROR if x["error"] else x["status"], "message": x["error"], "warnings": x["warnings"],
            "will_save": x["saved"], "choice": x["choice"], "choices": choices_of(x), "was": was, "was_amount": was_amount,
            "date": x["date"].isoformat() if x["date"] else None,
            "employee": D._emp(x["emp"]) if x["emp"] else None, "employee_no": x["employee_no"], "name": x["name"],
            "code": x["code"], "label": x["label"], "tool": x["tool"], "note": x["note"], "day": x["day"],
            "reason": x["reason"], "route": x["route"],
            "route_name": dict(rate.route_list()).get(x["route"], "") if rate and rate.shared else "",
            "unit": "" if x["kind"] == ITEM else "L" if x["kind"] == FUEL else rate.entry_unit if rate else "",
            "quantity": "" if x["kind"] == ITEM else x["quantity"], "item_amount": x["quantity"] if x["kind"] == ITEM else None,
            "price_rate": str(x["p"]) if x.get("p") else None,
            "counted": x.get("counted", ""),
            "worth_amount": str(Decimal(x["worth"]).quantize(Decimal("1"))) if x.get("worth") is not None else None})
        if x["emp"]:
            i = x["emp"].pk
            p = people.setdefault(i, {"employee": D._emp(x["emp"]), "rows": 0, "will_save": 0})
            p["rows"] += 1
            p["will_save"] += x["saved"]
    listed = []
    for i, p in people.items():
        b, a = before[i], after[i]
        listed.append({**p, "before_amount": whole(b["pay"]), "after_amount": whole(a["pay"]),
                       "before_net": str(b["net"]) if b["net"] is not None else None,
                       "after_net": str(a["net"]) if a["net"] is not None else None, "amount_warnings": a["warnings"]})
    listed.sort(key=lambda p: p["employee"]["full_name"])
    n = lambda st: sum(1 for r in out if r["status"] == st)
    total = lambda f: whole(sum((Decimal(p[f]) for p in listed), Decimal("0")))
    return {"success": True, "saved": False, "period": period_payload(book), "rows": out, "people": listed,
            "counts": {"rows": len(out), "new": n(NEW), "same": n(SAME), "changed": n(CHANGED), "error": n(ERROR),
                       "undecided": sum(1 for r in out if r["status"] == CHANGED and not r["choice"]),
                       "will_save": sum(1 for r in out if r["will_save"])},
            "total_before_amount": total("before_amount"), "total_after_amount": total("after_amount")}


def whole(v):
    """Decimal -> "2257500" (or "1500.50" when an old item has cents)."""
    v = Decimal(v).quantize(P.CENT)
    return str(v.quantize(Decimal("1"))) if v == v.to_integral_value() else str(v)


def fingerprint(month, rows, answer):
    seen = [[r[k] for k in ("id", "type", "status", "message", "choice", "will_save", "was", "was_amount", "date",
                            "employee_no", "code", "route", "tool", "note", "day", "reason", "quantity", "item_amount",
                            "price_rate", "counted", "worth_amount")] for r in answer["rows"]]
    people = [[p["employee"]["id"], p["before_amount"], p["after_amount"], p["before_net"], p["after_net"]]
              for p in answer["people"]]
    return hashlib.sha256(json.dumps([month.isoformat(), seen, people], sort_keys=True).encode()).hexdigest()


def period_payload(book):
    return {"month": book.month.strftime("%Y-%m"), "label": month_text(book.month), "start": book.start.isoformat(),
            "end": book.end.isoformat(), "locked": bool(book.run and book.run.is_locked),
            "run": {"id": str(book.run.id), "name": book.run.name} if book.run else None}


# ── the history and Urungkan ────────────────────────────────────────────────────────────────────────────────────
MODELS = {ENTRY: ProductionEntry, FUEL: FuelFill, ITEM: PayRunItem}


def undo_problem(up):
    """Why this save can't be taken back, or None. All or nothing: half an undo would be worse than none."""
    if up.undone_at:
        return "Sudah diurungkan."
    if D._locked_ranges(up.organization_id, up.period_start, up.period_end):
        return "Payroll periode itu sudah dikunci."
    org = up.organization_id
    ours = {(c["employee"], c["code"], c["date"]) for c in up.changes if c["t"] == "day"}
    rows = {m: {str(o.pk): o for o in model.objects.filter(
        organization_id=org, pk__in=[c["id"] for c in up.changes if c["t"] != "day" and c["m"] == m])}
        for m, model in MODELS.items()}                                                 # one query per kind, not per row
    in_period = {"organization_id": org, "date__gte": up.period_start, "date__lte": P.month_end(up.period_end)}    # G48
    fixes = {(str(f.employee_id), f.code, f.date.isoformat()): f for f in ProductionDayFix.objects.filter(**in_period)}
    gone = defaultdict(set)
    for c in up.changes:
        if c["t"] == "day":
            f = fixes.get((c["employee"], c["code"], c["date"]))
            now = {"value": str(f.value), "reason": f.reason, "by": f.set_by_name} if f else None
            if now != c["after"]:
                return f"Hitungan hari {_dmy(c['date'])} sudah diubah sesudahnya."
            continue
        o = rows[c["m"]].get(c["id"])
        now = None if o is None else {"amount": str(o.amount)} if c["m"] == ITEM else state(o)
        if now != c["after"]:
            what = "Komponen gaji" if c["m"] == ITEM else f"Catatan {_dmy(c['date'])}"
            return f"{what} dari simpanan ini sudah {'dihapus' if o is None else 'diubah'} sesudahnya."
        if c["m"] == ENTRY and c["t"] == "add":
            gone[(str(o.employee_id), o.code, c["date"])].add(o.pk)
    at_risk = {k for k in gone if k in fixes and k not in ours}                          # HR counted that day by hand
    if at_risk:
        left = defaultdict(set)
        for pk, emp, code, d in ProductionEntry.objects.filter(**in_period).values_list("pk", "employee_id", "code", "date"):
            left[(str(emp), code, d.isoformat())].add(pk)
        for k in at_risk:
            if not left[k] - gone[k]:                                        # the entry goes, his count would hang loose
                return f"Hitungan hari {_dmy(k[2])} sudah diubah sesudahnya."
    return None


def _dmy(iso):
    return f"{Date.fromisoformat(iso):%d-%m-%Y}"


def undo(up, user, by):
    """Everything back as it was before the save (undo_problem said yes)."""
    rates = D.made_rates(PayrollSettings.for_org(up.organization))
    touched = defaultdict(lambda: (set(), set()))                                        # G48: as in run()
    for c in reversed(up.changes):
        d = Date.fromisoformat(c["date"])
        if c["t"] == "day":
            qs = ProductionDayFix.objects.filter(organization_id=up.organization_id, employee_id=c["employee"],
                                                 code=c["code"], date=d)
            if c["before"] is None:
                qs.delete()
            else:
                f = qs.first() or ProductionDayFix(organization_id=up.organization_id, employee_id=c["employee"],
                                                   code=c["code"], date=d)
                f.value, f.reason, f.set_by_name = Decimal(c["before"]["value"]), c["before"]["reason"], c["before"]["by"]
                f.save()
            touched[c["employee"]][D.is_calendar(rates, c["code"])].add(d)
            continue
        o = MODELS[c["m"]].objects.get(organization_id=up.organization_id, pk=c["id"])
        touched[str(o.line.employee_id if c["m"] == ITEM else o.employee_id)][
            c["m"] != ITEM and D.is_calendar(rates, o.code)].add(d)
        if c["t"] == "add":
            o.delete()
            continue
        for f, v in c["before"].items():
            setattr(o, f, Decimal(v) if f in ("quantity", "liters", "price", "amount") else v)
        o.save(update_fields=list(c["before"]))
    for emp, days in touched.items():
        D.recalc_lines(up.organization, emp, *days)
    up.undone_at, up.undone_by = timezone.now(), user
    up.save(update_fields=["undone_at", "undone_by"])
    record_audit(organization=up.organization, actor=user, action="payroll.production_upload_undo", target=up,
                 summary=f"Isi sekaligus {up.file_name or 'tabel'} ({up.summary.get('rows', 0)} baris) diurungkan oleh {by}",
                 before={"changes": up.changes})


def upload_payload(up, user, staff):
    why = undo_problem(up)
    if why is None and staff and up.uploaded_by_id != user.pk:                         # as G38-2: only her own
        why = "Hanya HR yang bisa mengurungkan simpanan orang lain."
    return {"id": str(up.pk), "source": up.source, "file": up.file_name, "by": up.uploaded_by_name,
            "at": up.uploaded_at.isoformat(), "start": up.period_start.isoformat(), "end": up.period_end.isoformat(),
            "rows": up.summary.get("rows", 0), "names": up.summary.get("names", []), "undone": bool(up.undone_at),
            "can_undo": why is None, "why_not": None if up.undone_at else why}


# ── what the table on screen needs ──────────────────────────────────────────────────────────────────────────────
def options(book, staff):
    named, paid = book.people()
    jenis = []
    for r in book.rates.values():
        row = {"code": r.code, "label": r.label, "unit": r.unit, "entry_unit": r.entry_unit, "ask_tool": r.ask_tool,
               "shared": r.shared, "counted": r.counted, "rule": D._rule_words(r), "eligible": list(r.eligible),
               **D._span_json(r, book.start, book.end), "extra_over": str(r.extra_over or ""),            # G48
               "per_day": ({"full_from": str(r.per_day.full_from), "short": r.per_day.short} if r.per_day else None),
               "rate": str(r.rate), "own_rates": {i: str(v) for i, v in r.own_rates}, "fuel_rate": str(r.fuel_price or ""),
               "routes": [{"code": x.code, "name": x.name, "from": x.start.isoformat() if x.start else "",
                           "fare_amount": str(x.fare)} for x in r.routes]}
        jenis.append(row)
    return {"success": True, "period": period_payload(book), "jenis": jenis, "tools": book.tools(),
            "people": [D._emp(e) for e in named], "item_people": [] if staff else [D._emp(e) for e in paid],
            "components": [] if staff else [{"code": c["code"], "label": c["label"], "kind": c["kind"]}
                                            for c in book.components.values()], "max_rows": MAX_ROWS}


# ── views ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _month(raw, cfg):
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(raw or ""))
    if m and 2000 <= int(m.group(1)) <= 2100 and 1 <= int(m.group(2)) <= 12:
        return Date(int(m.group(1)), int(m.group(2)), 1)
    if raw:
        raise BulkError("Bulan tidak dikenal.")
    return D.period_containing(timezone.localdate(), cfg.period_start_day)[1].replace(day=1)


def _file(data, name):
    r = HttpResponse(data, content_type=XLSX)
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    return r


class ProductionBulkView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyStaffRead]                    # writing: HR, or a staff role with Produksi «Ubah»
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        try:
            month = _month(request.query_params.get("month"), PayrollSettings.for_org(request.hr_org))
        except BulkError as err:
            return D._bad(str(err))
        return Response(options(Book(request.hr_org, month), is_staff(request)))

    def post(self, request):
        from . import production_template as T
        org, body, staff = request.hr_org, request.data, is_staff(request)
        commit = str(body.get("commit")).lower() in ("1", "true")
        f = request.FILES.get("file")
        try:
            month = _month(body.get("month"), PayrollSettings.for_org(org))
            choices = body.get("choices") or {}
            if isinstance(choices, str):
                try:
                    choices = json.loads(choices)
                except ValueError:
                    choices = None
            if not isinstance(choices, dict):
                raise BulkError("Pilihan tidak dikenal. Muat ulang halaman.")
            book = Book(org, month)
            if f is not None:
                if f.size > T.MAX_BYTES:
                    raise BulkError("File terlalu besar (maks. 5 MB).")
                rows = T.read(f.read(), book)
            else:
                rows = table_rows(body.get("rows"), book)
            if not rows:
                raise BulkError("Tidak ada baris yang diisi.")
            data = run(org, request.user, D._user_name(request.user), month, rows, choices=choices, commit=commit,
                       expected=str(body.get("checksum") or ""), source="excel" if f else "table",
                       file_name=f.name if f else "", own_employee=own_employee_id(request), staff=staff)
        except BulkError as err:
            return Response({"success": False, "message": str(err), "stale": str(err) == STALE},
                            status=status.HTTP_400_BAD_REQUEST)
        if not commit and body.get("download") == "errors":
            bad = [x for x in rows if x["error"]]
            if not bad:
                return D._bad("Tidak ada baris yang salah.")
            return _file(T.build(book, staff, bad), f"Baris_perlu_diperbaiki_{month:%Y-%m}.xlsx")
        data["file"] = f.name if f else ""
        return Response(data, status=status.HTTP_201_CREATED if commit else status.HTTP_200_OK)


class ProductionBulkTemplateView(APIView):
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        from . import production_template as T
        try:
            month = _month(request.query_params.get("month"), PayrollSettings.for_org(request.hr_org))
            data = T.build(Book(request.hr_org, month), is_staff(request))
        except BulkError as err:
            return D._bad(str(err))
        return _file(data, f"Karyawan_tidak_tetap_{month:%Y-%m}.xlsx")


class ProductionUploadsView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyStaffRead]

    def get(self, request):
        ups = ProductionUpload.objects.filter(organization=request.hr_org).order_by("-uploaded_at")[:10]
        return Response({"success": True, "uploads": [upload_payload(u, request.user, is_staff(request)) for u in ups]})


class ProductionUploadUndoView(NoMoneyForStaff, APIView):
    permission_classes = [IsCompanyHR]                           # + a staff role with Produksi «Ubah»: her own saves

    def post(self, request, pk):
        with transaction.atomic():
            PayrollSettings.objects.select_for_update().filter(organization=request.hr_org).first()
            up = get_object_or_404(ProductionUpload, organization=request.hr_org, pk=pk)
            p = upload_payload(up, request.user, is_staff(request))
            if not p["can_undo"]:
                return D._bad(p["why_not"] or "Sudah diurungkan.")
            undo(up, request.user, D._user_name(request.user))
        return Response({"success": True, "upload": upload_payload(up, request.user, is_staff(request)),
                         "message": f"Diurungkan: {p['rows']} baris kembali seperti sebelum disimpan."})
