# =============================================================================
# === backend/apps/payroll/daftar_gaji.py ===
# =============================================================================
"""
G24-1 (29 Nov 2026) — "Daftar gaji (Excel)": a pay run in the layout of the company's own payroll book
(PT DKCB "Data Gaji (Real)"), so HR can lay SeeGaji's sheet next to theirs, row by row.

  GET /api/hr/payroll/runs/<id>/daftar-gaji/        -> .xlsx
  GET /api/hr/payroll/runs/<id>/daftar-gaji/data/   -> the same rows as data, for Laporan (G27-1)

Two sections, like the book:
  1. Karyawan Tetap        PKWTT whose probation ("Lolos magang") ended by the last day of the period, or none set
  2. Karyawan Tidak Tetap  PKWT, harian lepas, borongan, or PKWTT still in probation on the last day of the period
So a PKWTT worker moves to "Tetap" by himself in the first period that ends after his probation date.

Columns use the same grouping as the book comparison (r1_compare.seegaji_amounts with the net), so the
book's columns and these line up: what the company pays for the worker (JHT 2% karyawan, PPh 21 without
gross-up) shows in the JHT / PPh 21 columns, and again as "Ditanggung perusahaan (C)" so the row closes:
Penerimaan = A - B + C. No NIK, NPWP or bank account here on purpose: the sheet is for checking money,
and it is safer to pass around without them (the bank list is "File transfer bank").
"""
import io
import re
from decimal import Decimal

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyHR

from .models import PayrollSettings, PayRun
from .r1_compare import seegaji_amounts

ZERO = Decimal("0")
TETAP, TIDAK_TETAP = "tetap", "tidak_tetap"
SECTION_TITLES = {TETAP: "1. Karyawan Tetap", TIDAK_TETAP: "2. Karyawan Tidak Tetap"}

EARNINGS = [("base", "Gaji Pokok"), ("overtime", "Lembur"), ("overtime_rest_day", "Lembur Hari Libur"),
            ("piece", "Kubikasi / Insentif Kubikasi"), ("meal", "Uang Makan"),
            ("bpjs_incentive", "Insentif BPJS Kesehatan"), ("other_earning", "Insentif / Lainnya"), ("thr", "THR")]
DEDUCTIONS = [("late", "Keterlambatan"), ("unpaid_leave", "Unpaid Leave"), ("jht", "BPJSTK JHT 2%"),
              ("loan", "Pinjaman"), ("other_deduction", "Lainnya"), ("pph21", "PPh21")]
COMPANY_CODES = ("jht_employee_company", "pph21_company")      # paid by the company, shown in B and in C
TOTAL_COLS = [("A", "Total (A)")]
CLOSING_COLS = [("B", "Total (B)"), ("C", "Ditanggung perusahaan (C)"), ("net", "PENERIMAAN (A-B+C)"),
                ("loan_balance", "Sisa Angsuran")]
NOTE = ("Tetap = PKWTT yang sudah lolos magang pada akhir periode. Tidak tetap = PKWT, harian lepas, borongan, atau "
        "masih magang. Ditanggung perusahaan (C) = JHT 2% karyawan dan PPh 21 yang dibayar perusahaan (juga tampil "
        "di kolom B).")


def section_of(employee, period_end):
    """Tetap or Tidak tetap on the last day of the period (see the module note)."""
    if employee.employment_type != Employee.EmploymentType.PKWTT:
        return TIDAK_TETAP
    if employee.probation_end_date and employee.probation_end_date > period_end:
        return TIDAK_TETAP
    return TETAP


def natural_key(text):
    """DK2 before DK10, as people number them."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", str(text or ""))]


def row_amounts(result, net, columns=None):
    """One line -> {column key: Decimal}, plus "A", "B", "C" and "net". A - B + C = net, or "check" says by how much
    it does not (a slip with an item the columns don't know). G43-2b: columns = the «Kolom di Daftar gaji» per rate."""
    amounts = seegaji_amounts(result or {}, net=net, columns=columns)
    row = {k: amounts.get(k, ZERO) for k, _ in EARNINGS + DEDUCTIONS}
    row["A"] = sum((row[k] for k, _ in EARNINGS), ZERO)
    row["B"] = sum((row[k] for k, _ in DEDUCTIONS), ZERO)
    row["C"] = sum((Decimal(str(x.get("amount") or 0)) for x in (result or {}).get("employer", [])
                    if x.get("code") in COMPANY_CODES), ZERO)
    row["net"] = Decimal(str(net or 0))
    row["check"] = row["A"] - row["B"] + row["C"] - row["net"]
    return row


def build(run):
    """-> {"tetap": [row...], "tidak_tetap": [row...]} sorted by employee number; each row also has the employee."""
    sections = {TETAP: [], TIDAK_TETAP: []}
    from .piece_rates import daftar_columns                                             # G43-2b
    columns = daftar_columns(PayrollSettings.for_org(run.organization).piece_rates)
    for line in run.lines.select_related("employee"):
        e = line.employee
        row = row_amounts(line.result, line.net, columns)
        row.update(employee=e, loan_balance=line.loan_balance)
        sections[section_of(e, run.period_end)].append(row)
    for rows in sections.values():
        rows.sort(key=lambda r: natural_key(r["employee"].employee_no))
    return sections


def money_columns(sections):
    """(earning columns, every money column in order). THR only when someone has it. The Excel and the Laporan page
    (G27-1) both take their columns from here, so they can never differ."""
    earnings = [c for c in EARNINGS if c[0] != "thr" or any(r["thr"] for rows in sections.values() for r in rows)]
    return earnings, earnings + TOTAL_COLS + DEDUCTIONS + CLOSING_COLS


def _text(value):
    return None if value is None else f"{Decimal(value):f}"


def left_text(e, period_end):
    return f" (keluar {e.end_date:%d/%m/%Y})" if e.end_date and e.end_date <= period_end else ""


def report(run):
    """G27-1: the Daftar gaji as data (money as strings), built from build() and money_columns() like the Excel."""
    sections = build(run)
    earnings, cols = money_columns(sections)
    group = {**{k: "A" for k, _ in earnings}, **{k: "B" for k, _ in DEDUCTIONS}}
    grand = {k: ZERO for k, _ in cols}
    out = []
    for key in (TETAP, TIDAK_TETAP):
        sub, rows = {k: ZERO for k, _ in cols}, []
        for n, row in enumerate(sections[key], start=1):
            e = row["employee"]
            for k, _ in cols:
                if row.get(k) is not None:
                    sub[k] += Decimal(row[k])
            rows.append({"no": n, "employee": {"id": str(e.pk), "employee_no": e.employee_no, "full_name": e.full_name,
                                                "position": e.position or ""},
                         "left": left_text(e, run.period_end).strip(" ()") or None,
                         "values": {k: _text(row.get(k)) for k, _ in cols},
                         "check": _text(row["check"]) if abs(row["check"]) >= 1 else None})
        for k, _ in cols:
            grand[k] += sub[k]
        out.append({"key": key, "title": SECTION_TITLES[key], "short": SECTION_TITLES[key][3:], "rows": rows,
                    "subtotal": {k: _text(v) for k, v in sub.items()}})
    return {"run": {"id": str(run.pk), "name": run.name, "organization": run.organization.name,
                    "period_start": run.period_start.isoformat(), "period_end": run.period_end.isoformat(),
                    "pay_date": run.pay_date.isoformat() if run.pay_date else None, "is_locked": run.is_locked},
            "columns": [{"key": k, "title": t, "group": group.get(k, "total")} for k, t in cols],
            "sections": out, "total": {k: _text(v) for k, v in grand.items()}, "note": NOTE}


def _num(value):
    if value is None:
        return None
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else float(value)


def workbook(run, cfg):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    from .slip_views import long_date

    sections = build(run)
    earnings, money_cols = money_columns(sections)                                      # G27-1: shared with Laporan
    ident = ["No.", "No. Karyawan", "Nama", "Posisi"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Daftar Gaji"
    navy, head_fill, total_fill = "013D5A", PatternFill("solid", fgColor="DCE6F1"), PatternFill("solid", fgColor="D9D9D9")
    thin = Side(style="thin", color="999999")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    money = "#,##0;-#,##0;-"

    ws["B1"] = f"Rekapan Gaji Karyawan {run.organization.name}"
    ws["B1"].font = Font(bold=True, size=14, color=navy)
    ws["B2"] = run.name + ("" if run.is_locked else "  (DRAFT, belum dikunci)")
    ws["B2"].font = Font(bold=True, size=12, color=navy if run.is_locked else "B3261E")
    ws["H1"] = f"Periode: {long_date(run.period_start)} - {long_date(run.period_end)}"
    ws["H2"] = f"Tgl Cair: {cfg.slip_place + ', ' if cfg.slip_place else ''}{long_date(run.pay_date)}"

    r = 4
    grand = {k: ZERO for k, _ in money_cols}
    for key in (TETAP, TIDAK_TETAP):
        rows = sections[key]
        ws.cell(row=r, column=1, value=SECTION_TITLES[key]).font = Font(bold=True, size=12, color=navy)
        r += 1
        # group header (PENGHASILAN / PENGURANGAN), then column titles
        a0, b0 = len(ident) + 1, len(ident) + len(earnings) + 2
        ws.cell(row=r, column=a0, value="PENGHASILAN (A)")
        ws.merge_cells(start_row=r, start_column=a0, end_row=r, end_column=a0 + len(earnings))
        ws.cell(row=r, column=b0, value="PENGURANGAN (B)")
        ws.merge_cells(start_row=r, start_column=b0, end_row=r, end_column=b0 + len(DEDUCTIONS))
        for c in (a0, b0):
            ws.cell(row=r, column=c).font = Font(bold=True)
            ws.cell(row=r, column=c).alignment = center
        r += 1
        for i, title in enumerate(ident + [t for _, t in money_cols], start=1):
            cell = ws.cell(row=r, column=i, value=title)
            cell.font, cell.fill, cell.alignment, cell.border = Font(bold=True), head_fill, center, box
        ws.row_dimensions[r].height = 42
        r += 1
        subtotal = {k: ZERO for k, _ in money_cols}
        if not rows:
            ws.cell(row=r, column=3, value="Tidak ada karyawan di bagian ini.").font = Font(italic=True, color="777777")
            r += 1
        for n, row in enumerate(rows, start=1):
            e = row["employee"]
            name = e.full_name + left_text(e, run.period_end)
            for i, v in enumerate([n, e.employee_no, name, e.position or ""], start=1):
                ws.cell(row=r, column=i, value=v).border = box
            for j, (k, _) in enumerate(money_cols, start=len(ident) + 1):
                v = row.get(k)
                cell = ws.cell(row=r, column=j, value=_num(v))
                cell.number_format, cell.border = money, box
                if k == "net":
                    cell.font = Font(bold=True)
                if v is not None:
                    subtotal[k] += Decimal(v)
            if abs(row["check"]) >= 1:                                       # never silent
                note = ws.cell(row=r, column=len(ident) + len(money_cols) + 1,
                               value=f"Cek: A-B+C beda {_num(row['check']):,} dari Penerimaan")
                note.font = Font(color="B3261E", italic=True)
            r += 1
        ws.cell(row=r, column=3, value=f"Jumlah {SECTION_TITLES[key][3:]}").font = Font(bold=True)
        for j, (k, _) in enumerate(money_cols, start=len(ident) + 1):
            cell = ws.cell(row=r, column=j, value=_num(subtotal[k]))
            cell.number_format, cell.font, cell.fill, cell.border = money, Font(bold=True), total_fill, box
            grand[k] += subtotal[k]
        for i in range(1, len(ident) + 1):
            ws.cell(row=r, column=i).fill = total_fill
        r += 3
    ws.cell(row=r, column=3, value="TOTAL Karyawan Tetap + Tidak Tetap").font = Font(bold=True, color=navy)
    for j, (k, _) in enumerate(money_cols, start=len(ident) + 1):
        cell = ws.cell(row=r, column=j, value=_num(grand[k]))
        cell.number_format, cell.font, cell.fill, cell.border = money, Font(bold=True), PatternFill("solid", fgColor="F8CBAD"), box
    r += 2
    ws.cell(row=r, column=3, value=NOTE).font = Font(italic=True, color="555555")
    for i, width in enumerate([5, 12, 28, 20] + [14] * len(money_cols), start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = ws.cell(row=7, column=len(ident) + 1)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class DaftarGajiDataView(APIView):
    """G27-1: Laporan → Daftar gaji on the screen."""
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        run = get_object_or_404(PayRun.objects.filter(organization=request.hr_org).select_related("organization"), pk=pk)
        return Response(report(run))


class DaftarGajiView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        run = get_object_or_404(PayRun.objects.filter(organization=request.hr_org).select_related("organization"), pk=pk)
        data = workbook(run, PayrollSettings.for_org(run.organization))
        resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        safe = re.sub(r"[^A-Za-z0-9]+", "_", run.name).strip("_")
        resp["Content-Disposition"] = f'attachment; filename="Daftar_Gaji_{safe}.xlsx"'
        return resp
