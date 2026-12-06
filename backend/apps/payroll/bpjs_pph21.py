# =============================================================================
# === backend/apps/payroll/bpjs_pph21.py ===
# =============================================================================
"""
G27-2 (6 Des 2026) — Laporan → "BPJS & PPh 21": what one payroll owes BPJS Ketenagakerjaan and the tax office,
per employee and in total. Read from the slips as they were calculated (PayRunLine.result); nothing is calculated
again, so the report always agrees with the slips, the Daftar gaji and the bank file.

  GET /api/hr/payroll/runs/<id>/bpjs-pph21/data/   -> rows as data (the Laporan page)
  GET /api/hr/payroll/runs/<id>/bpjs-pph21/        -> the same rows as .xlsx (built from report(), never different)

BPJS Ketenagakerjaan
  Dari gaji           JHT 2%, JP 1% (taken from the pay)
  Dibayar perusahaan  JHT 3,7%, JKK, JKM, JP 2%, and the employee's JHT 2% / JP 1% when the company pays them
  Setor BPJS TK       all of the above: what goes to BPJS for this payroll
  Upah BPJS           the wage the contributions were counted on. Slips keep it from G27-2 on; an older slip shows
                      "-" until "Hitung ulang" on a draft payroll (a locked payroll never moves).
PPh 21
  Bruto               pph21.bruto_from_slip with the company's PPh 21 settings (the base of TER), plus the
                      Tunjangan PPh 21 when the company grosses up
  Dipotong            PPh 21 taken on the slip (also with gross-up, where the allowance pays for it), or a manual
                      item called PPh / pajak (pph21_year.withheld_from_slip)
  Ditanggung          pph21_company: paid by the company without gross-up (G23-2)
  Dikembalikan        "Pengembalian kelebihan PPh 21" (the December / last-month settlement)
  PPh 21 final        tax on hak akhir (pesangon), only shown when a slip has it
  Setor PPh 21        Dipotong + Ditanggung + final - Dikembalikan
BPJS Kesehatan is not calculated by SeeGaji (DKCB pays an "Insentif BPJS Kesehatan" on the pay; it is in the Daftar
gaji), so it has no column here. No NIK, NPWP, BPJS or bank numbers, like the Daftar gaji.
"""
import io
import re
from datetime import date
from decimal import Decimal

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.permissions import IsCompanyHR

from . import pph21 as P
from . import pph21_year as Y
from .daftar_gaji import natural_key
from .models import PayrollSettings, PayRun

ZERO = Decimal("0")
NOT_ENROLLED = "Belum terdaftar BPJS Ketenagakerjaan."

# (key, title, group). Columns marked optional are shown only when some row has an amount in them.
COLUMNS = [
    ("bpjs_wage", "Upah BPJS", "wage"),
    ("jht_employee", "JHT 2%", "tk_pay"),
    ("jp_employee", "JP 1%", "tk_pay"),
    ("jht_company", "JHT 3,7%", "tk_company"),
    ("jkk", "JKK", "tk_company"),
    ("jkm", "JKM", "tk_company"),
    ("jp_company", "JP 2%", "tk_company"),
    ("jht_employee_company", "JHT 2% karyawan", "tk_company"),
    ("jp_employee_company", "JP 1% karyawan", "tk_company"),
    ("tk_total", "Setor BPJS TK", "tk_total"),
    ("bruto", "Bruto", "pph"),
    ("pph21", "Dipotong dari gaji", "pph"),
    ("pph21_company", "Ditanggung perusahaan", "pph"),
    ("pph21_refund", "Dikembalikan", "pph"),
    ("pph21_final", "PPh 21 final (hak akhir)", "pph"),
    ("pph_total", "Setor PPh 21", "pph_total"),
]
ALWAYS = {"bpjs_wage", "jht_employee", "jht_company", "jkk", "jkm", "tk_total", "bruto", "pph21", "pph_total"}
GROUPS = {"wage": None, "tk_pay": "BPJS TK dari gaji", "tk_company": "BPJS TK dibayar perusahaan", "tk_total": None,
          "pph": "PPh 21", "pph_total": None}                       # None: one column, its title is the header
TK_PAY = [k for k, _, g in COLUMNS if g == "tk_pay"]
TK_COMPANY = [k for k, _, g in COLUMNS if g == "tk_company"]
NOTE = ("Dari slip gaji seperti yang dihitung (tidak dihitung ulang). Setor BPJS TK = iuran dari gaji + iuran "
        "perusahaan. Setor PPh 21 = dipotong + ditanggung perusahaan + final - dikembalikan. BPJS Kesehatan tidak "
        "dihitung SeeGaji (Insentif BPJS Kesehatan ada di Daftar gaji).")


def _dec(value):
    return Decimal(str(value or 0))


def _sum(lines, code):
    return sum((_dec(x.get("amount")) for x in lines or [] if x.get("code") == code), ZERO)


def amounts(result, cfg):
    """One slip (PayRunLine.result) -> {column key: Decimal or None} plus how its PPh 21 was paid. Pure."""
    res = result or {}
    ded, emp, earn = res.get("deductions", []), res.get("employer", []), res.get("earnings", [])
    out = {k: _sum(ded, k) for k in TK_PAY}
    out.update({k: _sum(emp, k) for k in TK_COMPANY})
    out["tk_total"] = sum((out[k] for k in TK_PAY + TK_COMPANY), ZERO)
    wage = res.get("bpjs_wage")
    out["bpjs_wage"] = _dec(wage) if wage not in (None, "") else None
    company, allowance = _sum(emp, Y.COMPANY_PAID), _sum(earn, "pph21_allowance")
    out["pph21_company"] = company
    out["pph21"] = (Y.withheld_from_slip(res) or ZERO) - company                  # withheld_from_slip counts both
    out["pph21_refund"] = _sum(earn, "pph21_refund")
    out["pph21_final"] = _sum(ded, "pph21_final")
    out["bruto"] = P.bruto_from_slip(res, late_reduces=cfg.pph21_late_reduces_bruto,
                                     company_jht_in_bruto=cfg.pph21_company_jht_in_bruto,
                                     company_jp_in_bruto=cfg.pph21_company_jp_in_bruto).total + allowance
    out["pph_total"] = out["pph21"] + company + out["pph21_final"] - out["pph21_refund"]
    how = "ditanggung" if company else ("gross-up" if allowance else "")
    return out, how


def _text(value):
    return None if value is None else f"{Decimal(value):f}"


def _category(ptkp):
    try:
        return P.ter_category(ptkp)
    except ValueError:
        return "?"


def report(run, cfg=None):
    """The BPJS & PPh 21 report as data (money as strings). The Excel is written from this, so they never differ."""
    cfg = cfg or PayrollSettings.for_org(run.organization)
    rows = []
    lines = sorted(run.lines.select_related("employee"), key=lambda l: natural_key(l.employee.employee_no))
    for line in lines:
        e, res = line.employee, line.result or {}
        values, how = amounts(res, cfg)
        enrolled = NOT_ENROLLED not in (res.get("warnings") or [])
        rows.append({"employee": {"id": str(e.pk), "employee_no": e.employee_no, "full_name": e.full_name,
                                  "position": e.position or ""},
                     "ptkp": e.ptkp_status, "ter": _category(e.ptkp_status), "pph21_how": how,
                     "bpjs_tk": enrolled, "values": values})
    for n, r in enumerate(rows, start=1):
        r["no"] = n
    used = {k for k, _, _ in COLUMNS if k in ALWAYS or any(r["values"].get(k) for r in rows)}
    cols = [{"key": k, "title": t, "group": g} for k, t, g in COLUMNS if k in used]
    total = {c["key"]: sum((r["values"][c["key"]] or ZERO for r in rows), ZERO) for c in cols}
    year, month, frozen = Y.run_masa(run, cfg)
    summary = {"tk_from_pay": sum((total.get(k, ZERO) for k in TK_PAY), ZERO),
               "tk_company": sum((total.get(k, ZERO) for k in TK_COMPANY), ZERO),
               "tk_total": total["tk_total"], "pph_total": total["pph_total"]}
    return {
        "run": {"id": str(run.pk), "name": run.name, "organization": run.organization.name,
                "period_start": run.period_start.isoformat(), "period_end": run.period_end.isoformat(),
                "pay_date": run.pay_date.isoformat() if run.pay_date else None, "is_locked": run.is_locked},
        "masa": Y.masa_long(year, month), "masa_frozen": frozen, "pph21_enabled": cfg.pph21_enabled,
        "groups": GROUPS, "columns": cols,
        "rows": [{**r, "values": {c["key"]: _text(r["values"][c["key"]]) for c in cols}} for r in rows],
        "total": {k: _text(v) for k, v in total.items()},
        "summary": {k: _text(v) for k, v in summary.items()},
        "not_enrolled": sum(1 for r in rows if not r["bpjs_tk"]),
        "missing_wage": sum(1 for r in rows if r["values"]["tk_total"] and r["values"]["bpjs_wage"] is None),
        "note": NOTE,
    }


def _num(value):
    if value is None:
        return None
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else float(value)


def workbook(data):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    navy, head = "013D5A", PatternFill("solid", fgColor="DCE6F1")
    thin = Side(style="thin", color="999999")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    money = "#,##0;-#,##0;-"
    run, cols = data["run"], data["columns"]
    wb = Workbook()
    ws = wb.active
    ws.title = "BPJS dan PPh 21"
    ws["B1"] = f"BPJS Ketenagakerjaan dan PPh 21 — {run['organization']}"
    ws["B1"].font = Font(bold=True, size=14, color=navy)
    ws["B2"] = run["name"] + ("" if run["is_locked"] else "  (DRAFT, belum dikunci)")
    ws["B2"].font = Font(bold=True, size=12, color=navy if run["is_locked"] else "B3261E")
    dmy = lambda iso: date.fromisoformat(iso).strftime("%d-%m-%Y")
    ws["B3"] = (f"Periode {dmy(run['period_start'])} s/d {dmy(run['period_end'])} · Masa pajak {data['masa']}"
                + ("" if data["pph21_enabled"] else " · PPh 21 belum dihitung di slip"))
    ident = ["No.", "No. Karyawan", "Nama", "PTKP"]
    r, first = 5, len(ident) + 1
    for i, title in enumerate(ident, start=1):                                   # two header rows
        ws.cell(row=r, column=i, value=title)
        ws.merge_cells(start_row=r, start_column=i, end_row=r + 1, end_column=i)
    j = first
    while j < first + len(cols):
        g = cols[j - first]["group"]
        span = 1
        while j - first + span < len(cols) and cols[j - first + span]["group"] == g:
            span += 1
        if data["groups"].get(g):
            ws.cell(row=r, column=j, value=data["groups"][g])
            ws.merge_cells(start_row=r, start_column=j, end_row=r, end_column=j + span - 1)
            for k in range(span):
                ws.cell(row=r + 1, column=j + k, value=cols[j - first + k]["title"])
        else:
            ws.cell(row=r, column=j, value=cols[j - first]["title"])
            ws.merge_cells(start_row=r, start_column=j, end_row=r + 1, end_column=j)
        j += span
    for rr in (r, r + 1):
        for c in range(1, first + len(cols)):
            cell = ws.cell(row=rr, column=c)
            cell.font, cell.fill, cell.alignment, cell.border = Font(bold=True), head, center, box
    ws.row_dimensions[r + 1].height = 32
    r += 2
    for row in data["rows"]:
        e = row["employee"]
        ptkp = f"{row['ptkp']} ({row['ter']})" + (f" · {row['pph21_how']}" if row["pph21_how"] else "")
        name = e["full_name"] + ("" if row["bpjs_tk"] else " (belum BPJS TK)")
        for i, v in enumerate([row["no"], e["employee_no"], name, ptkp], start=1):
            ws.cell(row=r, column=i, value=v).border = box
        for k, c in enumerate(cols, start=first):
            cell = ws.cell(row=r, column=k, value=_num(row["values"][c["key"]]))
            cell.number_format, cell.border = money, box
            if c["group"] in ("tk_total", "pph_total"):
                cell.font = Font(bold=True)
        r += 1
    ws.cell(row=r, column=3, value="TOTAL").font = Font(bold=True, color=navy)
    for k, c in enumerate(cols, start=first):
        cell = ws.cell(row=r, column=k, value=_num(data["total"][c["key"]]))
        cell.number_format, cell.font, cell.border = money, Font(bold=True), box
        cell.fill = PatternFill("solid", fgColor="F8CBAD")
    r += 2
    s = data["summary"]
    for label, key in (("Iuran BPJS TK dari gaji", "tk_from_pay"), ("Iuran BPJS TK dibayar perusahaan", "tk_company"),
                       ("Setor ke BPJS Ketenagakerjaan", "tk_total"), (f"Setor PPh 21 masa {data['masa']}", "pph_total")):
        ws.cell(row=r, column=3, value=label).font = Font(bold=True)
        cell = ws.cell(row=r, column=4, value=_num(s[key]))
        cell.number_format, cell.font = money, Font(bold=True)
        r += 1
    r += 1
    ws.cell(row=r, column=3, value=data["note"]).font = Font(italic=True, color="555555")
    for i, width in enumerate([5, 12, 28, 18] + [14] * len(cols), start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = ws.cell(row=7, column=first)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _run(request, pk):
    return get_object_or_404(PayRun.objects.filter(organization=request.hr_org).select_related("organization"), pk=pk)


class BpjsPph21DataView(APIView):
    """G27-2: Laporan → BPJS & PPh 21 on the screen."""
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        return Response(report(_run(request, pk)))


class BpjsPph21View(APIView):
    """G27-2: the same report as .xlsx."""
    permission_classes = [IsCompanyHR]

    def get(self, request, pk):
        run = _run(request, pk)
        resp = HttpResponse(workbook(report(run)),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        safe = re.sub(r"[^A-Za-z0-9]+", "_", run.name).strip("_")
        resp["Content-Disposition"] = f'attachment; filename="BPJS_PPh21_{safe}.xlsx"'
        return resp
