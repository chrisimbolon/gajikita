# =============================================================================
# === backend/apps/payroll/kasbon_export.py ===
# =============================================================================
"""
G37-K (21 Des 2026) — "Unduh Excel" on Payroll → Pinjaman & kasbon: the list HR hands to finance.

Anthony (WA 21 Des): "karyawan ajukan pinjaman maximal tgl 10 kan cair tgl 15 jika disetujui, mau lihat file yg
disetujui siapa saja"; "ini lampiran untuk saya serahkan ke finance".

    GET /api/hr/payroll/kasbon/export/?month=YYYY-MM     the .xlsx of the pay period ending in that month
                                                          (no month = the period holding today)
    GET /api/hr/payroll/kasbon/export/periods/            the last PERIODS periods to pick from, with a count each

What is in it (one row each, oldest first):
    - kasbon / pinjaman asked on the phone IN the period (the day it was asked) and approved ("Belum dicairkan") or
      handed over ("Dicairkan ..."); waiting, rejected and cancelled ones are not;
    - loans HR recorded directly on the loan page in the period ("Dicatat HR"; not the ones a hand-over made, those
      are the phone rows above); stopped ones ("Dihentikan") are not.
Never: gaji, NIK, NPWP, bank or BPJS numbers. Pure reading: nothing is changed, so it may be downloaded any time.
"""
import io
import re
from datetime import date
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.permissions import IsCompanyHR

from . import kasbon_rules as K
from . import loans as L
from .engine import period_for
from .models import EmployeeLoan, KasbonRequest, PayrollSettings

ZERO = Decimal("0")
PERIODS = 6                                           # the current period and the five before it
NOT_PAID, PAID_TEXT, BY_HR = "Belum dicairkan", "Dicairkan", "Dicatat HR"
BY_HR_OLD = "Dicatat HR (sisa pinjaman lama)"
HEAD = ["No", "Nama", "No. Karyawan", "Jabatan", "Jenis", "Diajukan", "Jumlah diajukan (Rp)",
        "Jumlah disetujui (Rp)", "Cicilan", "Dipotong mulai", "Keperluan / catatan", "Disetujui oleh", "Status",
        "Tanda tangan penerima"]
WIDTHS = [5, 26, 13, 16, 16, 11, 15, 15, 24, 15, 30, 18, 22, 22]


def _name(user):
    return (getattr(user, "full_name", "") or getattr(user, "email", "") or "") if user else ""


def _short(d):
    return f"{d.day} {L.month_text(d).split()[0][:3]} {d.year}"


def pick(org, month=None):
    """(year, month, first day, last day) of the period ending in `month` ("YYYY-MM"), else the one holding today."""
    cfg = PayrollSettings.for_org(org)
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(month or "").strip())
    if m and 1 <= int(m.group(2)) <= 12 and 2000 <= int(m.group(1)) <= 2100:
        y, mo = int(m.group(1)), int(m.group(2))
    else:
        end = K.period_end_of(timezone.localdate(), cfg.period_start_day)
        y, mo = end.year, end.month
    start, end = period_for(y, mo, cfg.period_start_day)
    return y, mo, start, end


def label(y, mo, start, end):
    """"Desember 2026 (26 Nov – 25 Des)"."""
    first, last = _short(start).rsplit(" ", 1)[0], _short(end).rsplit(" ", 1)[0]
    return f"{L.month_text(date(y, mo, 1))} ({first} – {last})"


def _requests(org, start, end):
    return (KasbonRequest.objects.filter(organization=org, status__in=(K.APPROVED, K.PAID),
                                         created_at__date__gte=start, created_at__date__lte=end)
            .select_related("employee", "decided_by", "loan"))


def _hr_loans(org, start, end):
    return (EmployeeLoan.objects.filter(organization=org, created_at__date__gte=start, created_at__date__lte=end,
                                        request__isnull=True)
            .exclude(status=EmployeeLoan.Status.CANCELLED).select_related("employee", "created_by"))


def count(org, start, end):
    return _requests(org, start, end).count() + _hr_loans(org, start, end).count()


def rows(org, start, end):
    """The rows, oldest first: dicts with the cells and `group` ("not_paid" | "paid" | "hr")."""
    out = []
    for x in _requests(org, start, end):
        final, loan = x.final_amount, x.loan
        if x.kind == K.KASBON:
            plan = "Sekaligus"
        elif loan is not None:
            plan = L.plan_text(loan.amount, loan.installment, loan.start_month)
        else:
            plan = f"{x.months} bulan, {K.rp(K.installment_for(final, x.months))}/bulan"
        note = x.reason
        if x.above_limit:
            note = (note + " · " if note else "") + "persetujuan khusus (di atas batas)"
        if x.decision_note:
            note = (note + " · " if note else "") + f"HR: {x.decision_note}"
        paid = x.status == K.PAID
        out.append({
            "when": timezone.localtime(x.created_at), "employee": x.employee,
            "kind": K.KIND_TEXT.get(x.kind, x.kind), "asked": x.amount, "approved": final, "plan": plan,
            "month": L.month_text(loan.start_month) if loan is not None else "Setelah dicairkan",
            "note": note, "by": _name(x.decided_by),
            "status": (f"{PAID_TEXT} {_short(x.paid_on)}" + (f", {K.VIA_TEXT.get(x.paid_via, x.paid_via)}"
                                                             if x.paid_via else "")) if paid and x.paid_on
                      else (PAID_TEXT if paid else NOT_PAID),
            "group": "paid" if paid else "not_paid",
        })
    for loan in _hr_loans(org, start, end):
        # a loan that was already running when HR typed it in (what is left < the full amount): no money goes out
        old = loan.original_amount is not None and loan.original_amount > loan.amount
        out.append({
            "when": timezone.localtime(loan.created_at), "employee": loan.employee,
            "kind": "Kasbon" if loan.is_kasbon else "Pinjaman cicilan",
            "asked": loan.original_amount if loan.original_amount is not None else loan.amount,
            "approved": loan.amount,
            "plan": "Sekaligus" if loan.is_kasbon else L.plan_text(loan.amount, loan.installment, loan.start_month),
            "month": L.month_text(loan.start_month), "note": loan.note, "by": _name(loan.created_by),
            "status": BY_HR_OLD if old else BY_HR, "group": "hr",
        })
    out.sort(key=lambda r: (r["when"], r["employee"].full_name))
    return out


def workbook(org, y, mo, start, end, made_by, now=None):
    """The .xlsx as bytes. -> (bytes, filename)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, PatternFill, Side
    from openpyxl.styles import Font as _Font
    from openpyxl.utils import get_column_letter

    Font = lambda **kw: _Font(name="Calibri", **kw)              # one font everywhere (prints the same)
    now = timezone.localtime(now or timezone.now())
    data = rows(org, start, end)
    wb = Workbook()
    ws = wb.active
    ws.title = "Kasbon & pinjaman"
    navy, thin = "013D5A", Side(style="thin", color="C9D3DA")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(vertical="top", wrap_text=True)
    n_cols = len(HEAD)
    period_text = f"Periode {L.month_text(date(y, mo, 1))} ({_short(start)} – {_short(end)})"

    ws["A1"] = f"{org.name} — Kasbon & Pinjaman Disetujui"
    ws["A1"].font = Font(bold=True, size=14, color=navy)
    ws["A2"] = (f"{period_text} · dibuat {_short(now)}, {now:%H.%M}" + (f" oleh {made_by}" if made_by else ""))
    ws["A2"].font = Font(color="4F6372")
    for c, h in enumerate(HEAD, start=1):
        cell = ws.cell(row=4, column=c, value=h)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=navy)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = box
    ws.row_dimensions[4].height = 32

    r = 5
    hr_fill = PatternFill("solid", fgColor="FFF6E0")
    for i, x in enumerate(data, start=1):
        e = x["employee"]
        values = [i, e.full_name, e.employee_no, e.position, x["kind"], _short(x["when"]), int(x["asked"]),
                  int(x["approved"]), x["plan"], x["month"], x["note"], x["by"], x["status"], ""]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.alignment = wrap
            cell.border = box
            if c in (7, 8):
                cell.number_format = "#,##0"
            if x["group"] == "hr":
                cell.fill = hr_fill
        ws.row_dimensions[r].height = 30                          # room to sign
        r += 1
    if not data:
        ws.cell(row=r, column=1, value="Tidak ada kasbon atau pinjaman yang disetujui di periode ini.").font = \
            Font(italic=True, color="4F6372")
        r += 1

    total = lambda key, group=None: sum((x[key] for x in data if group is None or x["group"] == group), ZERO)
    people = len({x["employee"].pk for x in data})
    bold = Font(bold=True)
    grey = PatternFill("solid", fgColor="EEF3F7")
    ws.cell(row=r, column=1, value=f"TOTAL ({len(data)} baris, {people} orang)")
    ws.cell(row=r, column=7, value=int(total("asked"))).number_format = "#,##0"
    ws.cell(row=r, column=8, value=int(total("approved"))).number_format = "#,##0"
    for c in range(1, n_cols + 1):
        cell = ws.cell(row=r, column=c)
        cell.font, cell.fill, cell.border = bold, grey, box
    r += 1
    ws.cell(row=r, column=1, value=(f"Belum dicairkan: {K.rp(total('approved', 'not_paid'))}   ·   "
                                    f"Sudah dicairkan: {K.rp(total('approved', 'paid'))}   ·   "
                                    f"Dicatat HR: {K.rp(total('approved', 'hr'))}"))
    r += 1
    ws.cell(row=r, column=1, value="Tanpa gaji, NIK, atau nomor rekening. Dibuat oleh SeeGaji.").font = \
        Font(size=9, color="8A9BA8")

    r += 2                                                        # signatures: three boxes across
    for col, text in ((2, "Dibuat (HR)"), (7, "Diperiksa (HR Manager)"), (12, "Diterima (Finance)")):
        ws.cell(row=r, column=col, value=text).font = bold
        ws.cell(row=r + 4, column=col, value="_" * 30)
    for k, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(k)].width = w
    ws.freeze_panes = "C5"
    ws.print_title_rows = "4:4"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"Kasbon_Pinjaman_{L.month_text(date(y, mo, 1)).replace(' ', '_')}.xlsx"


class KasbonExportView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        org = request.hr_org
        y, mo, start, end = pick(org, request.query_params.get("month"))
        body, filename = workbook(org, y, mo, start, end, _name(request.user))
        resp = HttpResponse(body, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp


class KasbonExportPeriodsView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        org = request.hr_org
        y, mo, _, _ = pick(org)
        out = []
        for back in range(PERIODS):
            first = K.add_months(date(y, mo, 1), -back)
            yy, mm, start, end = pick(org, f"{first.year}-{first.month:02d}")
            out.append({"month": f"{yy}-{mm:02d}", "label": label(yy, mm, start, end),
                        "count": count(org, start, end)})
        return Response({"success": True, "current": out[0]["month"], "periods": out})
