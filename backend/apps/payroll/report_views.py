# =============================================================================
# === backend/apps/payroll/report_views.py ===
# =============================================================================
"""
G45-4a (29 Des 2026) — the saved column views of Laporan → Daftar gaji (report_columns.py), HR only.

GET    /api/hr/payroll/report-views/?run=<id>   {views: [...], groups: [{key, title, columns: [{key, title, personal, always,
                                                parent}]}], templates: {standard, full}}
POST   /api/hr/payroll/report-views/            {"name", "columns": [{"key", "title"?}], "id"?}   id = change that one
DELETE /api/hr/payroll/report-views/<id>/
The item columns offered are this company's own: its tarif, the items in that payroll, and those already in a view.
"""
import uuid

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.organizations.permissions import IsCompanyHR

from . import daftar_gaji as D
from . import report_columns as C
from .item_grid import STANDARD as STANDARD_ITEMS
from .models import PayrollSettings, PayRun
from .r1_compare import item_amounts, item_component


# G45-4c: the standard columns of «Item manual» are the fixed columns under another name (Pinjaman / kasbon = Pinjaman):
# offered as a column of their own they would only show the same thing twice. A tarif with such a code is offered.
SAME_THING = {code for code, _, _ in STANDARD_ITEMS}


def item_columns(cfg, run=None):
    """[(key, title, parent)] in the order HR knows them: the tarif, then the payroll's other items, then the views'."""
    from .piece_rates import by_code, daftar_columns
    found = {}
    for code, r in by_code(cfg.piece_rates).items():
        found["a:" + code] = (r.label, r.column or item_component(code, r.label, True))
    if run is not None:
        columns = daftar_columns(cfg.piece_rates)
        for result in run.lines.order_by("employee__employee_no").values_list("result", flat=True):
            for key, (parent, _, label) in item_amounts(result, columns).items():
                if key[2:] not in SAME_THING:
                    found.setdefault(key, (label, parent))
    for v in C.safe(cfg.report_views):
        for c in v["columns"]:
            if c["key"][:2] in ("a:", "d:"):
                found.setdefault(c["key"], (c.get("title") or c["key"][2:], item_component(c["key"][2:], c.get("title"), c["key"][0] == "a")))
    return [(k, title, parent) for k, (title, parent) in found.items() if C.ITEM.fullmatch(k)]


def payload(cfg, run=None):
    items = item_columns(cfg, run)
    fixed = lambda cols: [{"key": k, "title": t, "personal": k in C.PERSONAL, "always": k in C.ALWAYS, "parent": None}
                          for k, t in cols]
    own = lambda mark: [{"key": k, "title": t, "personal": False, "always": False, "parent": p} for k, t, p in items if k[0] == mark]
    return {"success": True, "views": C.safe(cfg.report_views),
            "groups": [{"key": "identity", "title": "Data karyawan", "columns": fixed(C.IDENTITY)},
                       {"key": "A", "title": "Penghasilan (A)", "columns": fixed(D.EARNINGS + D.TOTAL_COLS) + own("a")},
                       {"key": "B", "title": "Pengurangan (B)", "columns": fixed(D.DEDUCTIONS + D.CLOSING_COLS[:1]) + own("d")},
                       {"key": "closing", "title": "Penutup", "columns": fixed(D.CLOSING_COLS[1:])}],
            "templates": {C.STANDARD: [{"key": k} for k in C.STANDARD_IDENTITY]
                          + [{"key": k} for k, _ in D.EARNINGS + D.TOTAL_COLS + D.DEDUCTIONS + D.CLOSING_COLS if k != "thr"],
                          C.FULL: C.full_columns(items)}}


def _names(view):
    known = {**dict(C.IDENTITY), **D.TITLES}
    return ", ".join(c.get("title") or known.get(c["key"], c["key"]) for c in view["columns"])


def _run(request):
    raw = request.query_params.get("run")
    try:
        return PayRun.objects.filter(organization=request.hr_org, pk=uuid.UUID(raw)).first() if raw else None
    except ValueError:
        return None


class ReportViewsView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        return Response(payload(PayrollSettings.for_org(request.hr_org), _run(request)))

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        no = lambda text: Response({"success": False, "message": text}, status=status.HTTP_400_BAD_REQUEST)
        try:
            new = C.parse(body, D.TITLES, dict(D.EARNINGS), dict(D.DEDUCTIONS))
        except C.ViewError as err:
            return no(str(err))
        PayrollSettings.for_org(request.hr_org)
        with transaction.atomic():
            cfg = PayrollSettings.objects.select_for_update().get(organization=request.hr_org)
            views, wanted = C.safe(cfg.report_views), body.get("id")
            old = next((v for v in views if v["id"] == wanted), None)
            if wanted and old is None:
                return no("Tampilan ini sudah dihapus. Simpan sebagai tampilan baru.")
            if any(v["name"].lower() == new["name"].lower() and v is not old for v in views):
                return no(f"Sudah ada tampilan bernama «{new['name']}». Pakai nama lain.")
            if old is None and len(views) >= C.MAX_VIEWS:
                return no(f"Paling banyak {C.MAX_VIEWS} tampilan. Hapus satu dulu.")
            saved = {"id": old["id"] if old else uuid.uuid4().hex[:12], **new}
            if saved != old:
                cfg.report_views = [saved if v is old else v for v in views] if old else views + [saved]
                cfg.save(update_fields=["report_views", "updated_at"])
                changes = [{"key": "columns", "label": "Kolom", "before": _names(old) if old else "(baru)", "after": _names(saved)}]
                if old and old["name"] != saved["name"]:
                    changes.insert(0, {"key": "name", "label": "Nama", "before": old["name"], "after": saved["name"]})
                record_audit(organization=request.hr_org, actor=request.user, action="payroll.report_view", target=cfg, changes=changes,
                             summary=f"Tampilan laporan «{saved['name']}» {'diubah' if old else 'dibuat'}")
        return Response({**payload(cfg, _run(request)), "saved": saved["id"], "message": f"Tampilan «{saved['name']}» disimpan."})


class ReportViewDetailView(APIView):
    permission_classes = [IsCompanyHR]

    def delete(self, request, key):
        PayrollSettings.for_org(request.hr_org)
        with transaction.atomic():
            cfg = PayrollSettings.objects.select_for_update().get(organization=request.hr_org)
            views = C.safe(cfg.report_views)
            old = next((v for v in views if v["id"] == key), None)
            if old is not None:                                                        # already gone = fine
                cfg.report_views = [v for v in views if v is not old]
                cfg.save(update_fields=["report_views", "updated_at"])
                record_audit(organization=request.hr_org, actor=request.user, action="payroll.report_view", target=cfg,
                             summary=f"Tampilan laporan «{old['name']}» dihapus")
        return Response(payload(cfg, _run(request)))
