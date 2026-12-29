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
Penerimaan = A - B + C. The standard sheet has no NIK, NPWP or bank account on purpose: it is for checking money,
and it is safer to pass around without them (the bank list is "File transfer bank").

G45-4a (29 Des 2026): ?view=<id> draws the columns HR chose (report_columns.py, report_views.py): other columns, order and
titles, items in a column of their own, and data karyawan. NIK, NPWP and account numbers are masked on the screen and full
in the Excel; downloading them is written in the Riwayat. The numbers and the totals are the same in every view. Data
karyawan is as it is today, also for an old payroll. Without view: exactly the sheet as it was.
"""
import io
import re
from dataclasses import dataclass
from decimal import Decimal

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyHR

from . import report_columns as C
from .models import PayrollSettings, PayRun
from .r1_compare import item_amounts, seegaji_amounts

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
TITLES = dict(EARNINGS + TOTAL_COLS + DEDUCTIONS + CLOSING_COLS)                            # every fixed money column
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


def build(run, view=None):
    """-> {"tetap": [row...], "tidak_tetap": [row...]} sorted by employee number; each row also has the employee.
    G45-4a: with a view, the items it gives a column are taken out of the column they belong to."""
    own = [c["key"] for c in view["columns"] if C.ITEM.fullmatch(c["key"])] if view else []
    sections = {TETAP: [], TIDAK_TETAP: []}
    from .piece_rates import daftar_columns                                             # G43-2b
    columns = daftar_columns(PayrollSettings.for_org(run.organization).piece_rates)
    for line in run.lines.select_related("employee"):
        e = line.employee
        row = row_amounts(line.result, line.net, columns)
        if own:
            row = C.take_items(row, {k: v[:2] for k, v in item_amounts(line.result, columns).items()}, own)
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


@dataclass(frozen=True)
class Layout:
    """G45-4a: what one Daftar gaji shows: identity and money are [(key, title)] in order, band(key) = "A", "B" or "closing"."""
    name: str
    identity: list
    money: list
    hidden: list
    standard: bool

    def band(self, key):
        return C.group_of(key, dict(EARNINGS), dict(DEDUCTIONS))

    @property
    def personal(self):
        return [title for key, title in self.identity if key in C.PERSONAL]


def layout(sections, view=None):
    known, rows = dict(C.IDENTITY), [r for rows in sections.values() for r in rows]
    if view is None:
        return Layout("Standar SeeGaji", [(k, known[k]) for k in C.STANDARD_IDENTITY], money_columns(sections)[1], [], True)
    cols = [(c["key"], c.get("title") or known.get(c["key"]) or TITLES.get(c["key"], c["key"][2:])) for c in view["columns"]]
    identity, money = [c for c in cols if c[0] in known], [c for c in cols if c[0] in TITLES or C.ITEM.fullmatch(c[0])]
    if "thr" not in dict(money) and any(r["thr"] for r in rows):             # THR month: never forgotten
        band = lambda k: C.group_of(k, dict(EARNINGS), dict(DEDUCTIONS))
        money.insert(max((i + 1 for i, (k, _) in enumerate(money) if band(k) == "A" and k != "A"), default=0), ("thr", TITLES["thr"]))
    return Layout(view["name"], identity, money, C.hidden(rows, dict(money), list(TITLES.items())), False)


def identity_value(e, key):
    """One field of data karyawan as the Excel writes it: text, or a date."""
    if key == "join_date":
        return e.join_date
    if key == "employment":
        return e.get_employment_type_display()
    return {"name": e.full_name, "ptkp": e.ptkp_status}.get(key) or str(getattr(e, key, "") or "")


def report(run, view=None):
    """G27-1: the Daftar gaji as data (money as strings), built from build() and layout() like the Excel."""
    sections = build(run, view)
    lay = layout(sections, view)
    cols = lay.money
    group = {k: lay.band(k) for k, _ in cols if k not in ("A", "B") and lay.band(k) != "closing"}
    shown = [] if lay.standard else [c for c in lay.identity if c[0] != "name"]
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
                         "identity": {k: (f"{e.join_date:%d/%m/%Y}" if k == "join_date" else C.mask(k, identity_value(e, k)))
                                      for k, _ in shown},                                          # G45-4a: masked
                         "values": {k: _text(row.get(k)) for k, _ in cols},
                         "check": _text(row["check"]) if abs(row["check"]) >= 1 else None})
        for k, _ in cols:
            grand[k] += sub[k]
        out.append({"key": key, "title": SECTION_TITLES[key], "short": SECTION_TITLES[key][3:], "rows": rows,
                    "subtotal": {k: _text(v) for k, v in sub.items()}})
    return {"run": {"id": str(run.pk), "name": run.name, "organization": run.organization.name,
                    "period_start": run.period_start.isoformat(), "period_end": run.period_end.isoformat(),
                    "pay_date": run.pay_date.isoformat() if run.pay_date else None, "is_locked": run.is_locked},
            "view": {"id": view["id"] if view else C.STANDARD, "name": lay.name},
            "identity": [{"key": k, "title": t, "personal": k in C.PERSONAL} for k, t in shown],
            "columns": [{"key": k, "title": t, "group": group.get(k, "total"), "band": lay.band(k)} for k, t in cols],
            "hidden": lay.hidden,
            "sections": out, "total": {k: _text(v) for k, v in grand.items()}, "note": NOTE}


def _num(value):
    if value is None:
        return None
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else float(value)


WIDTHS = {"employee_no": 12, "name": 28, "position": 20, "nik": 20, "gender": 9, "ptkp": 9, "npwp": 23, "bank_name": 12,
          "bank_account_no": 19, "bank_account_name": 26, "join_date": 13, "employment": 17}


def workbook(run, cfg, view=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    from .slip_views import long_date

    sections = build(run, view)
    lay = layout(sections, view)                                                         # shared with Laporan
    ident, money_cols = lay.identity, lay.money
    first = len(ident) + 2                                                               # the first money column
    name_col = [k for k, _ in ident].index("name") + 2
    wb = Workbook()
    ws = wb.active
    ws.title = "Daftar Gaji"
    navy, head_fill, total_fill = "013D5A", PatternFill("solid", fgColor="DCE6F1"), PatternFill("solid", fgColor="D9D9D9")
    thin = Side(style="thin", color="999999")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    money = "#,##0;-#,##0;-"

    def text(row, column, value):
        """Always text: a NIK keeps its 16 digits and leading zeros, and a name or title starting with = is no formula."""
        cell = ws.cell(row=row, column=column, value=str(value))
        cell.data_type, cell.number_format = "s", "@"
        return cell

    text(1, 2, f"Rekapan Gaji Karyawan {run.organization.name}").font = Font(bold=True, size=14, color=navy)
    ws["B2"] = run.name + ("" if run.is_locked else "  (DRAFT, belum dikunci)")
    ws["B2"].font = Font(bold=True, size=12, color=navy if run.is_locked else "B3261E")
    ws["H1"] = f"Periode: {long_date(run.period_start)} - {long_date(run.period_end)}"
    ws["H2"] = f"Tgl Cair: {cfg.slip_place + ', ' if cfg.slip_place else ''}{long_date(run.pay_date)}"

    r = 4
    grand = {k: ZERO for k, _ in money_cols}
    bands = [(b, [i for i, (k, _) in enumerate(money_cols, start=first) if lay.band(k) == b]) for b in ("A", "B")]
    for key in (TETAP, TIDAK_TETAP):
        rows = sections[key]
        ws.cell(row=r, column=1, value=SECTION_TITLES[key]).font = Font(bold=True, size=12, color=navy)
        r += 1
        # group header (PENGHASILAN / PENGURANGAN), then column titles
        for band, at in bands:
            if not at:
                continue
            cell = ws.cell(row=r, column=at[0], value={"A": "PENGHASILAN (A)", "B": "PENGURANGAN (B)"}[band])
            cell.font, cell.alignment = Font(bold=True), center
            if len(at) > 1:
                ws.merge_cells(start_row=r, start_column=at[0], end_row=r, end_column=at[-1])
        r += 1
        for i, title in enumerate(["No."] + [t for _, t in ident + money_cols], start=1):
            cell = text(r, i, title)
            cell.font, cell.fill, cell.alignment, cell.border = Font(bold=True), head_fill, center, box
        if not lay.standard:                                    # like the payroll book: one tall cell beside the two groups
            grouped = {i for _, at in bands for i in at}
            for i in range(1, first + len(money_cols)):
                top = ws.cell(row=r - 1, column=i)
                top.fill, top.border = head_fill, box
                if i not in grouped:
                    title = text(r - 1, i, ws.cell(row=r, column=i).value)
                    title.font, title.alignment = Font(bold=True), center
                    ws.merge_cells(start_row=r - 1, start_column=i, end_row=r, end_column=i)
        ws.row_dimensions[r].height = 42
        r += 1
        subtotal = {k: ZERO for k, _ in money_cols}
        if not rows:
            ws.cell(row=r, column=name_col, value="Tidak ada karyawan di bagian ini.").font = Font(italic=True, color="777777")
            r += 1
        for n, row in enumerate(rows, start=1):
            e = row["employee"]
            ws.cell(row=r, column=1, value=n).border = box
            for i, (k, _) in enumerate(ident, start=2):
                v = identity_value(e, k)
                if k == "join_date":
                    cell = ws.cell(row=r, column=i, value=v)
                    cell.number_format = "dd/mm/yyyy"
                else:
                    cell = text(r, i, v + left_text(e, run.period_end) if k == "name" else v)
                cell.border = box
            for j, (k, _) in enumerate(money_cols, start=first):
                v = row.get(k)
                cell = ws.cell(row=r, column=j, value=_num(v))
                cell.number_format, cell.border = money, box
                if k == "net":
                    cell.font = Font(bold=True)
                if v is not None:
                    subtotal[k] += Decimal(v)
            if abs(row["check"]) >= 1:                                       # never silent
                note = ws.cell(row=r, column=first + len(money_cols),
                               value=f"Cek: A-B+C beda {_num(row['check']):,} dari Penerimaan")
                note.font = Font(color="B3261E", italic=True)
            r += 1
        for i in range(1, first):
            ws.cell(row=r, column=i).fill = total_fill
        ws.cell(row=r, column=name_col, value=f"Jumlah {SECTION_TITLES[key][3:]}").font = Font(bold=True)
        for j, (k, _) in enumerate(money_cols, start=first):
            cell = ws.cell(row=r, column=j, value=_num(subtotal[k]))
            cell.number_format, cell.font, cell.fill, cell.border = money, Font(bold=True), total_fill, box
            grand[k] += subtotal[k]
        r += 3
    ws.cell(row=r, column=name_col, value="TOTAL Karyawan Tetap + Tidak Tetap").font = Font(bold=True, color=navy)
    for j, (k, _) in enumerate(money_cols, start=first):
        cell = ws.cell(row=r, column=j, value=_num(grand[k]))
        cell.number_format, cell.font, cell.fill, cell.border = money, Font(bold=True), PatternFill("solid", fgColor="F8CBAD"), box
    r += 2
    ws.cell(row=r, column=name_col, value=NOTE).font = Font(italic=True, color="555555")
    for x in lay.hidden:                                                                 # G45-4a: never silent
        r += 1
        text(r, name_col, f"Kolom «{x['title']}» tidak ditampilkan, tetapi ada isinya: Rp {_dots(x['amount'])} "
                          f"({x['people']} karyawan).").font = Font(italic=True, color="B3261E")
    for i, width in enumerate([5] + [WIDTHS[k] for k, _ in ident] + [15] * len(money_cols), start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = ws.cell(row=7, column=first if lay.standard else name_col + 1)
    ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), lay


def _dots(value):
    return f"{Decimal(value):,.0f}".replace(",", ".")


def chosen_view(request, cfg):
    """?view=<id> -> the saved view; none or "standard" -> None. 404 when it was deleted meanwhile."""
    key = request.query_params.get("view") or C.STANDARD
    if key == C.STANDARD:
        return None
    view = next((v for v in C.safe(cfg.report_views) if v["id"] == key), None)
    if view is None:
        raise NotFound("Tampilan ini sudah dihapus. Pilih tampilan lain.")
    return view


class DaftarGajiDataView(APIView):
    """G27-1: Laporan → Daftar gaji on the screen."""
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        run = get_object_or_404(PayRun.objects.filter(organization=request.hr_org).select_related("organization"), pk=pk)
        return Response(report(run, chosen_view(request, PayrollSettings.for_org(run.organization))))


class DaftarGajiView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        run = get_object_or_404(PayRun.objects.filter(organization=request.hr_org).select_related("organization"), pk=pk)
        cfg = PayrollSettings.for_org(run.organization)
        view = chosen_view(request, cfg)
        data, lay = workbook(run, cfg, view)
        if lay.personal:                                                                 # G45-4a: who took them out, and when
            record_audit(organization=run.organization, actor=request.user, action="payroll.report_download", target=run,
                         summary=f"Daftar gaji {run.name} diunduh dengan data pribadi: {', '.join(lay.personal)}")
        resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        safe = re.sub(r"[^A-Za-z0-9]+", "_", run.name + (f" {lay.name}" if view else "")).strip("_")
        resp["Content-Disposition"] = f'attachment; filename="Daftar_Gaji_{safe}.xlsx"'
        return resp
