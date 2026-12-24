# =============================================================================
# === backend/apps/payroll/production_book.py ===
# =============================================================================
"""
G43-1b (24 Des 2026) — «Per karyawan» as an Excel file, laid out like DKCB's paper "Rekapan Supir Cadangan":
every entry (date, jenis, pekerjaan, alat / kendaraan, dicatat, dihitung), then "Laporan penghasilan" per rate
(21 trip -> 7,5 hari x 175.000 = 1.312.500), the total, kasbon and what reaches the payroll line.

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
                   " · ".join(t for t in (x["ref"] and f"No. {x['ref']}", x["note"]) if t),
                   x["tool"], f"{_q(x['quantity'])} {x['unit']}", shown, fixed,
                   f"{x['entered_by']}{' (HR)' if x['source'] == 'hr' else ''}"])
        ws.cell(ws.max_row, 1).number_format = "DD-MM-YYYY"
    ws.append([])
    ws.append(["Laporan penghasilan" if money else "Ringkasan"])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    for s in person["summary"]:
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
    for col, w in zip("ABCDEFGH", (13, 20, 40, 20, 12, 12, 34, 22)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
