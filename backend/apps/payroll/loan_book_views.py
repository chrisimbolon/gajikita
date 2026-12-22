# =============================================================================
# === backend/apps/payroll/loan_book_views.py ===
# =============================================================================
"""
G40-1 (22 Des 2026) — Payroll → Pinjaman & kasbon → "Upload buku pinjaman" (the rules are in loan_book.py).

POST /api/hr/payroll/loans/book/            multipart: file, commit=0|1, checksum (commit), options (JSON):
     {"sheet": "Pinjaman bulanan", "header_row": 5, "columns": {"name": 1, "remaining": 11, ...} (0-based),
      "month": "2026-12", "paid": true|false, "rows": {"25": {"employee": "<id>"|"skip", "installment": "300000",
      "installment_new": "..."}}, "remember": true}
     Everything in options is optional: without it SeeGaji finds the sheet, the header and the month itself.
     commit=0 = preview, nothing is saved. commit=1 = the same plan, saved; the checksum must be the previewed
     file's. -> sheets, sheet, header_row, headers, columns, fields, kind, month / paid / start_month, rows, counts,
     totals, problem (a message when SeeGaji needs HR's help before it can plan: columns, a locked month).
GET  /api/hr/payroll/loans/book/template/?month=YYYY-MM   SeeGaji's own template, filled with today's loans
GET  /api/hr/payroll/loans/book/uploads/                  the last uploads (newest first), with can_undo / why_not
POST /api/hr/payroll/loans/book/uploads/<id>/undo/        put back what that upload changed
Pemilik, Admin and HR only (it's money: Staf HR never).
"""
import hashlib
import json
from datetime import date

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.organizations.permissions import IsCompanyHR

from . import loan_book as B
from . import loans as L
from .kasbon_rules import pay_month as pay_month_of
from .loan_views import resync
from .models import LoanBookUpload, PayrollSettings, PayRun


def _err(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "message": message}, status=code)


def _month(raw):
    try:
        y, m = (int(x) for x in str(raw).split("-")[:2])
        return date(y, m, 1)
    except (ValueError, TypeError):
        return None


def months_of(org, with_all=False):
    """-> (open month = the oldest draft payroll's month or the period holding today, {locked months})
    with_all: + {every payroll month}"""
    runs = list(PayRun.objects.filter(organization=org).only("period_start", "period_end", "status"))
    drafts = [L.pay_month(r) for r in runs if not r.is_locked]
    locked = {L.pay_month(r) for r in runs if r.is_locked}
    every = {L.pay_month(r) for r in runs}
    if drafts:
        return (min(drafts), locked, every) if with_all else (min(drafts), locked)
    if with_all:
        cfg = PayrollSettings.for_org(org)
        return pay_month_of(timezone.localdate(), cfg.period_start_day), locked, every
    cfg = PayrollSettings.for_org(org)
    return pay_month_of(timezone.localdate(), cfg.period_start_day), locked


def _options(raw):
    if not raw:
        return {}
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


class LoanBookView(APIView):
    permission_classes = [IsCompanyHR]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        org = request.hr_org
        f = request.FILES.get("file")
        commit = str(request.data.get("commit")) in ("1", "true", "True")
        opt = _options(request.data.get("options"))
        if f is None:
            return _err("Pilih file buku pinjaman (.xlsx, .xls atau .csv).")
        if f.size > B.MAX_BYTES:
            return _err("File terlalu besar (maks. 5 MB).")
        data = f.read()
        checksum = hashlib.sha256(data).hexdigest()
        if commit and request.data.get("checksum") != checksum:
            return _err("File ini berbeda dari yang dipratinjau. Unggah ulang dan periksa pratinjaunya dulu.")
        try:
            sheets = B.read_book(f.name, data)
        except B.BookError as e:
            return _err(str(e))
        if not sheets:
            return _err("Tidak ada sheet yang bisa dibaca di file ini.")
        cfg = PayrollSettings.for_org(org)
        remembered = cfg.loan_book_columns if isinstance(cfg.loan_book_columns, dict) else {}

        names = [t for t, _ in sheets]
        si = names.index(opt["sheet"]) if opt.get("sheet") in names else B.pick_sheet(sheets, remembered)
        title, rows = sheets[si]
        _, found_row, found_cols = B.find_header(rows, remembered)
        header_row = found_row
        if isinstance(opt.get("header_row"), int) and 1 <= opt["header_row"] <= min(len(rows), B.HEAD_SCAN):
            header_row = opt["header_row"] - 1
            if header_row != found_row:
                found_cols = B.map_header(rows[header_row], remembered)
        cols = dict(found_cols)
        picked = opt.get("columns")
        if isinstance(picked, dict):                       # HR's own choice ("Pilih kolom") wins; null = no column
            cols = {}
            for k in B.FIELD_KEYS:
                v = picked.get(k)
                if isinstance(v, int) and 0 <= v < B.MAX_COLS:
                    cols[k] = v
        head_cells = rows[header_row] if header_row is not None and header_row < len(rows) else []
        headers = [{"index": i, "letter": B.letter(i), "title": v.strip()}          # titles are words: a figure in
                   for i, v in enumerate(head_cells[:B.MAX_COLS])                    # a wrongly picked row is never
                   if isinstance(v, str) and v.strip() and B.money(v)[0] is None]    # sent back
        if isinstance(picked, dict):
            valid, seen = {h["index"] for h in headers}, set()
            for k in list(cols):
                if cols[k] not in valid or cols[k] in seen:
                    cols.pop(k)
                else:
                    seen.add(cols[k])
        kind = B.kind_of(cols)
        head_rows = []                     # for "Baris judul" when HR has to point at it: words only, never figures
        for i, row in enumerate(rows[:B.HEAD_SCAN]):
            cells = [v.strip() for v in (row or []) if isinstance(v, str) and v.strip() and B.money(v)[0] is None
                     and not any(ch.isdigit() for ch in v)]
            if cells:
                head_rows.append({"row": i + 1, "text": " · ".join(c[:24] for c in cells[:8])})
        resp = {"success": True, "file": f.name, "checksum": checksum, "saved": False,
                "sheets": names, "sheet": title, "header_row": header_row + 1 if header_row is not None else None,
                "headers": headers, "columns": cols, "recognised": dict(found_cols),
                "fields": [{"key": k, "label": t} for k, t, _ in B.FIELDS], "kind": kind, "head_rows": head_rows,
                "remembered": bool(remembered),
                "rows": [], "counts": {}, "totals": None, "problem": None}
        if header_row is None or ("name" not in cols and "employee_no" not in cols) or kind is None:
            resp["problem"] = ("Kolom belum dikenali. Pilih kolom Nama (atau No. karyawan) dan kolom Sisa "
                               "(atau Sisa lama + Dipotong untuk buku bulanan).")
            return Response(resp)

        open_month, locked, every = months_of(org, with_all=True)
        detected = B.detect_month(rows, header_row, f.name)
        chosen = _month(opt.get("month"))
        if kind == "monthly":
            book_month = chosen or detected or open_month
            suggested = book_month in locked or book_month < open_month
            paid = opt["paid"] if isinstance(opt.get("paid"), bool) else suggested
            start = L.add_months(book_month, 1) if paid else book_month
        else:
            book_month, suggested, paid = None, False, False
            start = chosen or detected or open_month
        resp.update({"detected_month": detected.strftime("%Y-%m") if detected else None,
                     "month": (book_month or start).strftime("%Y-%m"),
                     "month_label": L.month_text(book_month or start), "paid": paid, "paid_suggested": suggested,
                     "start_month": start.strftime("%Y-%m"), "start_label": L.month_text(start),
                     "open_month": open_month.strftime("%Y-%m"),
                     "locked_months": sorted(m.strftime("%Y-%m") for m in locked)})
        if start in locked:
            resp["problem"] = (f"Payroll {L.month_text(start)} sudah dikunci, jadi buku ini tidak bisa mengubahnya. "
                               + ("Pilih «Sudah» bila gaji bulan itu sudah ditransfer."
                                  if kind == "monthly" and not paid else "Pilih bulan berikutnya."))
            return Response(resp)
        later = sorted(m for m in every if m > start)
        if start not in every and later:
            # G40-1c: no payroll for M but a later one exists: M's deductions would land in that later payroll
            resp["problem"] = (f"SeeGaji tidak punya Payroll {L.month_text(start)}, tetapi sudah punya Payroll "
                               f"{L.month_text(later[0])}. Potongan {L.month_text(start)} akan ikut terpotong di "
                               f"{L.month_text(later[0])}, jadi buku ini tidak bisa dipakai begini. "
                               + ("Gaji bulan itu sudah ditransfer di luar SeeGaji? Pilih «Sudah»."
                                  if kind == "monthly" and not paid else
                                  f"Pilih bulan {L.month_text(later[0])} atau sesudahnya."))
            return Response(resp)

        items = B.data_rows(rows, header_row, cols)
        if not items:
            resp["problem"] = "Tidak ada baris berisi nama di bawah judul kolom."
            return Response(resp)
        s = B.Settings(kind, book_month, paid, start)
        choices = opt.get("rows") if isinstance(opt.get("rows"), dict) else {}
        planned, counts, totals, typed = B.plan(org, items, s, choices)
        resp.update({"rows": [{k: v for k, v in r.items() if k != "do"} for r in planned], "counts": counts,
                     "totals": totals, "typed": typed,
                     "will_save": sum(1 for r in planned if r["status"] in B.SAVES)})
        if not commit:
            return Response(resp)

        if not resp["will_save"]:
            return _err("Belum ada yang bisa disimpan: semua baris sudah sama dengan SeeGaji, atau masih perlu "
                        "keputusan HR.")
        with transaction.atomic():
            upload = LoanBookUpload.objects.create(
                organization=org, file_name=f.name[:200], checksum=checksum, sheet=title[:100], kind=kind,
                book_month=book_month, paid=paid, start_month=start, uploaded_by=request.user,
                summary={"counts": counts, "totals": {k: v for k, v in totals.items() if k != "others"},
                         "rows": len(items)})
            changes, touched = B.apply(org, request.user, planned, s, upload)
            upload.changes = changes
            upload.save(update_fields=["changes"])
            for emp in Employee.objects.filter(organization=org, pk__in=touched):
                resync(org, emp)
            if opt.get("remember") and isinstance(picked, dict):
                titles = {h["index"]: B.norm(h["title"]) for h in headers}
                cfg.loan_book_columns = {k: titles[i] for k, i in cols.items() if i in titles}
                cfg.save(update_fields=["loan_book_columns"])
            made = sum(1 for c in changes if c["t"] == "create")
            changed = sum(1 for c in changes if c["t"] == "update")
            replaced = sum(1 for c in changes if c["t"] == "typed")
            record_audit(organization=org, actor=request.user, action="payroll.loan_book_upload", target=upload,
                         summary=(f"Upload buku pinjaman {f.name}: {made} pinjaman baru, {changed} diubah, "
                                  f"mulai {L.month_text(start)}")[:255],
                         after={"upload": str(upload.id), "changes": len(changes), "start": start.isoformat()})
        book = f"buku {L.month_text(book_month)}" if book_month else f"file {f.name}"
        resp.update({"saved": True, "upload": describe(upload),
                     "message": f"{made} pinjaman dicatat, {changed} diubah"
                                + (f", {replaced} potongan manual diganti" if replaced else "")
                                + f" ({book}, mulai payroll {L.month_text(start)}). "
                                "Payroll yang masih draft sudah dihitung ulang."})
        return Response(resp, status=status.HTTP_201_CREATED)


def describe(u, latest_id=None):
    why = B.undo_problem(u)
    return {"id": str(u.id), "file": u.file_name, "sheet": u.sheet, "kind": u.kind,
            "book_month": u.book_month.strftime("%Y-%m") if u.book_month else None,
            "book_label": L.month_text(u.book_month) if u.book_month else None, "paid": u.paid,
            "start_label": L.month_text(u.start_month), "at": u.uploaded_at.isoformat(),
            "by": (getattr(u.uploaded_by, "full_name", "") or getattr(u.uploaded_by, "email", "")) if u.uploaded_by else "",
            "created": sum(1 for c in u.changes if c["t"] == "create"),
            "updated": sum(1 for c in u.changes if c["t"] == "update"),
            "typed": sum(1 for c in u.changes if c["t"] == "typed"),
            "undone": bool(u.undone_at), "undone_at": u.undone_at.isoformat() if u.undone_at else None,
            "can_undo": why is None, "why_not": why if not u.undone_at else None}


class LoanBookTemplateView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        month = _month(request.query_params.get("month")) or months_of(request.hr_org)[0]
        data = B.build_template(request.hr_org, month)
        r = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = f'attachment; filename="Buku_pinjaman_SeeGaji_{month.strftime("%Y-%m")}.xlsx"'
        return r


class LoanBookUploadsView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        qs = (LoanBookUpload.objects.filter(organization=request.hr_org)
              .select_related("uploaded_by").order_by("-uploaded_at")[:10])
        return Response({"success": True, "uploads": [describe(u) for u in qs]})


class LoanBookUndoView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request, pk):
        org = request.hr_org
        with transaction.atomic():
            upload = get_object_or_404(LoanBookUpload.objects.select_for_update(), organization=org, pk=pk)
            why = B.undo_problem(upload)
            if why:
                return _err(why)
            touched = B.undo(upload)
            upload.undone_at, upload.undone_by = timezone.now(), request.user
            upload.save(update_fields=["undone_at", "undone_by"])
            for emp in Employee.objects.filter(organization=org, pk__in=touched):
                resync(org, emp)
            record_audit(organization=org, actor=request.user, action="payroll.loan_book_undo", target=upload,
                         summary=f"Upload buku pinjaman {upload.file_name} diurungkan"[:255],
                         after={"upload": str(upload.id)})
        return Response({"success": True, "upload": describe(upload),
                         "message": "Upload diurungkan. Pinjaman kembali seperti sebelum upload."})
