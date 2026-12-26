# =============================================================================
# === backend/apps/payroll/production_book.py ===
# =============================================================================
"""
G43-1b (24 Des 2026) — «Per karyawan» as an Excel file, laid out like DKCB's paper "Rekapan Supir Cadangan":
every entry (date, jenis, pekerjaan, alat / kendaraan, dicatat, dihitung), then "Laporan penghasilan" per rate
(21 trip -> 7,5 hari x 175.000 = 1.312.500), the total, kasbon and what reaches the payroll line.
G43-2a: a bagi hasil rate shows each trip's route, the Isi solar list, and «ongkos - BBM = kotor x 30%» like the
"Laporan Penghasilan dan Pengeluaran" of Ismet's sheet; HR's extra meal days are listed with their reason.

Built from production.person_payload, so the file can never disagree with the screen or the payroll. With money=False
(any staff role) the rupiah parts are left out: quantities only, as on their screen (organizations/money.py).
"""
from datetime import date as Date
from decimal import Decimal
from io import BytesIO

from . import piece_rates as P

MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]


def _day(iso):
    d = Date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def _q(text):
    return P.quantity_text(Decimal(text))


def _rp(text):
    """"175000.00" -> "175.000" (a rate with cents keeps them: "1250,50")."""
    v = Decimal(text)
    whole = f"{int(v):,}".replace(",", ".")
    cents = v - int(v)
    return whole + (f",{str(cents.quantize(Decimal('0.01')))[2:]}" if cents else "")


def filename(person, period):
    safe = "".join(ch if ch.isalnum() else "_" for ch in person["full_name"]).strip("_") or "karyawan"
    return f"Rekapan_{safe}_{period['end'][:7]}.xlsx"


def workbook(payload, money=True):
    """payload = production.person_payload(...) with a person. -> xlsx bytes."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    period, person = payload["period"], payload["person"]
    labels = {s["code"]: s["label"] for s in person["summary"]}
    routes = {(s["code"], r["code"]): r["name"] for s in person["summary"] for r in s.get("routes") or []}
    counted = {(d["code"], d["date"]): d for d in person["days"]}
    wb = Workbook()
    ws = wb.active
    ws.title = "Rekapan"
    ws.append([f"REKAPAN {person['full_name'].upper()}" + (f" · {person['position']}" if person.get("position") else "")])
    ws.append([f"Periode {_day(period['start'])} - {_day(period['end'])}"
               + (f" · {period['run']['name']}" if period.get("run") else "")
               + (" · payroll dikunci" if period.get("locked") else "")])
    ws.append([])
    head = ["Tanggal", "Jenis", "Pekerjaan / catatan", "Alat / kendaraan", "Dicatat", "Dihitung", "Diubah HR", "Oleh"]
    ws.append(head)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="013D5A")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws["A1"].font = Font(bold=True, size=13)
    seen = set()
    for x in person["entries"]:
        key = (x["code"], x["date"])
        d = counted.get(key)
        first = key not in seen
        seen.add(key)
        shown = f"{_q(d['value'])} {d['unit']}" if d and first else ""
        fixed = f"{d['fix']['reason']} ({d['fix']['by']}; aturan {_q(d['rule'])})" if d and first and d["fix"] else ""
        ws.append([Date.fromisoformat(x["date"]), labels.get(x["code"], x["code"]),
                   " · ".join(t for t in (routes.get((x["code"], x.get("route") or "")), x["ref"] and f"No. {x['ref']}",
                                          x["note"]) if t),
                   x["tool"], f"{_q(x['quantity'])} {x['unit']}", shown, fixed,
                   f"{x['entered_by']}{' (HR)' if x['source'] == 'hr' else ''}"])
        ws.cell(ws.max_row, 1).number_format = "DD-MM-YYYY"
    extra = [d for d in person["days"] if d["fix"] and not d.get("recorded")]              # G43-2a: «Hari kerja» by HR
    for d in extra:
        ws.append([Date.fromisoformat(d["date"]), labels.get(d["code"], d["code"]), "", "", "",
                   f"{_q(d['value'])} {d['unit']}", f"{d['fix']['reason']} ({d['fix']['by']})", ""])
        ws.cell(ws.max_row, 1).number_format = "DD-MM-YYYY"
    if person.get("fuel"):                                                                # G43-2a: Isi solar
        ws.append([])
        ws.append(["Isi solar"])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
        ws.append(["Tanggal", "Jenis", "Catatan", "Kendaraan", "Liter"] + (["Harga / L", "Jumlah"] if money else []))
        for f in person["fuel"]:
            ws.append([Date.fromisoformat(f["date"]), labels.get(f["code"], f["code"]), f["note"], f["tool"],
                       f"{_q(f['liters'])} L"] + ([Decimal(f["rate"]), Decimal(f["amount"])] if money else []))
            ws.cell(ws.max_row, 1).number_format = "DD-MM-YYYY"
            if money:
                ws.cell(ws.max_row, 6).number_format = ws.cell(ws.max_row, 7).number_format = "#,##0"
    ws.append([])
    ws.append(["Laporan penghasilan" if money else "Ringkasan"])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    for s in person["summary"]:
        if s["source"] == "bagi_hasil":                                                    # G43-2a
            trips = f"{_q(s['quantity'])} {s['unit']}"
            check = f"solar terisi {_q(s['fuel_liters'])} L, menurut rute {_q(s['route_liters'])} L"
            if money:
                for name, value in ((f"Total ongkos ({trips})", s["fares_amount"]),
                                    (f"Total BBM ({_q(s['fuel_liters'])} L)", -Decimal(s["fuel_amount"])),
                                    ("Penghasilan kotor", s["net_amount"])):
                    ws.append([name, "", "", Decimal(value)])
                    ws.cell(ws.max_row, 4).number_format = "#,##0"
                ws.append([s["label"], check, f"{_q(s['share'])}% dari penghasilan kotor", Decimal(s["amount"])])
                ws.cell(ws.max_row, 1).font = ws.cell(ws.max_row, 4).font = Font(bold=True)
                ws.cell(ws.max_row, 4).number_format = "#,##0"
            else:
                ws.append([s["label"], f"{trips} · {check}"])
            continue
        if s["source"] == "hari_kerja":
            how = f"{_q(s['quantity'])} {s['unit']} (hari kerja dari {', '.join(s['from'])})"
        elif s["entry_unit"] != s["unit"]:
            how = f"{_q(s['recorded'])} {s['entry_unit']} = {_q(s['quantity'])} {s['unit']}"
        else:
            how = f"{_q(s['quantity'])} {s['unit']}"
        row = [s["label"], how]
        if money:
            row += [f"× {_rp(s['rate'])}" + (" (tarif sendiri)" if s.get("own_rate") else ""), Decimal(s["amount"])]
        ws.append(row)
        if money:
            ws.cell(ws.max_row, 4).number_format = "#,##0"
    if money:
        ws.append(["Sub total", "", "", Decimal(person["total_amount"])])
        ws.cell(ws.max_row, 1).font = ws.cell(ws.max_row, 4).font = Font(bold=True)
        ws.cell(ws.max_row, 4).number_format = "#,##0"
        pay = person.get("payroll")
        if pay:
            ws.append(["Kasbon / pinjaman (dari payroll)", "", "", -Decimal(pay["loan_deduction"] or 0)])
            ws.cell(ws.max_row, 4).number_format = "#,##0"
            ws.append(["Gaji bersih di payroll (semua baris slip)", "", "", Decimal(pay["net_amount"])])
            ws.cell(ws.max_row, 1).font = ws.cell(ws.max_row, 4).font = Font(bold=True)
            ws.cell(ws.max_row, 4).number_format = "#,##0"
    boxes = payload.get("signatures") or []                                               # G43-3a
    if boxes:
        ws.append([])
        ws.append([])
        cols = [1, 3, 4, 7][:len(boxes)] if len(boxes) > 2 else [1, 4][:len(boxes)]
        for line in ("title", None, None, "name", "role"):
            row = [""] * 8
            for c, b in zip(cols, boxes):
                row[c - 1] = (b[line] or ("(......................)" if line == "name" else "")) if line else ""
            ws.append(row)
            if line == "name":
                for c in cols:
                    ws.cell(ws.max_row, c).font = Font(bold=True)
    for col, w in zip("ABCDEFGH", (13, 20, 40, 20, 12, 12, 34, 22)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
