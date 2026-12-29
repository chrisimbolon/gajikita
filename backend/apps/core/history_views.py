"""
G45-3a (28 Des 2026) — «Riwayat perubahan»: the change log of the company, for HR (owner / admin / hr) only.

  GET /api/hr/history/?from=&to=&role=&area=&actor=&q=&before=      100 changes, newest first
        from, to   dates (default: the last 31 days; at most 366 days at once)
        role       staff | office (HR, Admin, Pemilik) | worker | system
        area       see AREAS
        actor      a login's id (the list comes back as "people")
        q          words in the summary ("Andi lembur" = both words)
        before     "next" of the previous answer: the 100 after it
  ... &download=xlsx     the same choice as an Excel file (at most MAX_ROWS)

Read only: nobody edits or deletes the log. Staf HR doesn't open it (not in access.URL_AREAS): it holds wages and the
changes HR made to people's pay. The role is the one of that moment (core/acting.py).
"""
import io
import uuid
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.organizations.permissions import IsCompanyHR

from .acting import ADMIN, HR, LABELS, OWNER, STAFF, SYSTEM, WORKER
from .audit import actor_payload
from .models import AuditEntry
from .setting_words import readable                                                        # G45-3c

PAGE, MAX_ROWS, MAX_DAYS, DEFAULT_DAYS = 100, 10000, 366, 31
ROLES = {"staff": ("Staf HR", (STAFF,)), "office": ("HR, Admin, Pemilik", (HR, ADMIN, OWNER)),
         "worker": ("Karyawan / atasan di HP", (WORKER,)), "system": ("Sistem", (SYSTEM,))}
# area -> (label, action prefixes). The longest prefix that fits decides; an action nobody listed is "lain".
AREAS = {
    "absensi": ("Absensi", ("attendance.",)),
    "lembur": ("Lembur & SPL", ("attendance.spl_", "attendance.overtime_")),
    "cuti": ("Cuti & Izin", ("leave.",)),
    "karyawan": ("Karyawan", ("employee.", "employees.")),
    "produksi": ("Produksi", ("payroll.production_", "payroll.fuel_")),
    "kasbon": ("Pinjaman & kasbon", ("payroll.kasbon_", "payroll.loan_")),
    "payroll": ("Payroll", ("payroll.",)),
    "pengaturan": ("Pengaturan & pengguna", (
        "payroll.settings", "leave.settings", "leave.annual_", "attendance.settings", "attendance.machine_",
        "attendance.main_machine_", "access.", "user.", "organization.", "settings.", "site.", "shift.")),
    "lain": ("Lainnya", ()),
}
PREFIXES = sorted(((p, k) for k, (_, ps) in AREAS.items() for p in ps), key=lambda x: -len(x[0]))


def area_of(action):
    return next((k for p, k in PREFIXES if action.startswith(p)), "lain")


def area_q(area):
    """The same rule as area_of(), as a filter."""
    if area == "lain":
        q = Q()
        for p, _ in PREFIXES:
            q &= ~Q(action__startswith=p)
        return q
    q = Q()
    for p in AREAS[area][1]:
        one = Q(action__startswith=p)
        for longer, other in PREFIXES:
            if other != area and longer != p and longer.startswith(p):
                one &= ~Q(action__startswith=longer)
        q |= one
    return q


def _day(raw, default):
    if not raw:
        return default
    return date.fromisoformat(raw)


def _start_of(d):
    return timezone.make_aware(datetime.combine(d, time.min))


def pick(org, params):
    """-> (queryset, start, end) or raises ValueError with the words for the person."""
    today = timezone.localdate()
    try:
        end = _day(params.get("to"), today)
        start = _day(params.get("from"), end - timedelta(days=DEFAULT_DAYS - 1))
    except ValueError:
        raise ValueError("Tanggal tidak dikenal.")
    if start > end:
        raise ValueError("Tanggal awal lebih baru dari tanggal akhir.")
    if (end - start).days >= MAX_DAYS:
        raise ValueError(f"Paling banyak {MAX_DAYS} hari sekaligus.")
    qs = AuditEntry.objects.filter(organization=org, created_at__gte=_start_of(start),
                                   created_at__lt=_start_of(end + timedelta(days=1)))
    role, area, actor = params.get("role") or "", params.get("area") or "", params.get("actor") or ""
    if role:
        if role not in ROLES:
            raise ValueError("Pilihan peran tidak dikenal.")
        qs = qs.filter(actor_role__in=ROLES[role][1])
    if area:
        if area not in AREAS:
            raise ValueError("Pilihan bagian tidak dikenal.")
        qs = qs.filter(area_q(area))
    if actor:
        try:
            qs = qs.filter(actor_id=uuid.UUID(actor))
        except ValueError:
            raise ValueError("Orang tidak dikenal.")
    for word in (params.get("q") or "").split()[:6]:
        qs = qs.filter(summary__icontains=word)
    return qs.select_related("actor").order_by("-created_at", "-id"), start, end


def _changes(entry):
    rows = (entry.data or {}).get("changes")
    return [{"label": str(c.get("label", "")), "before": str(c.get("before", "")), "after": str(c.get("after", ""))}
            for c in rows if isinstance(c, dict)] if isinstance(rows, list) else []


def names_of(org):
    """{employee id: name}, read from the database only when a changed tarif needs it, once per answer."""
    kept = {}

    def get():
        if not kept:
            from apps.employees.models import Employee
            kept.update({str(pk): name for pk, name in Employee.objects.filter(organization=org)
                         .values_list("pk", "full_name")})
        return kept
    return get


def payload(entry, names=None):
    data = entry.data or {}
    summary, changes = readable(entry, names) or (entry.summary, _changes(entry))              # G45-3c: settings in words
    area = area_of(entry.action)
    return {"id": str(entry.pk), "at": entry.created_at.isoformat(), **actor_payload(entry), "action": entry.action,
            "area": area, "area_label": AREAS[area][0], "summary": summary, "note": str(data.get("note") or ""),
            "batch": str(data.get("batch") or ""), "changes": changes}


def workbook(org, qs, start, end):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Riwayat perubahan"
    ws.append([f"Riwayat perubahan · {org.name}"])
    ws.append([f"{start:%d-%m-%Y} s/d {end:%d-%m-%Y} · jam WIB · peran = peran pada saat itu"])
    ws.append([])
    ws.append(["Tanggal", "Jam", "Nama", "Peran", "Bagian", "Perubahan", "Sebelum → sesudah", "Alasan / catatan"])
    ws["A1"].font = Font(bold=True, size=13)
    for c in ws[4]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="013D5A")
    names = names_of(org)
    for e in qs.iterator(chunk_size=1000):
        p, at = payload(e, names), timezone.localtime(e.created_at)
        role = p["role_label"] + (f" ({p['role_name']})" if p["role_name"] else "")
        row = [at.date(), at.strftime("%H:%M"), p["actor"], role, p["area_label"], p["summary"],
               "\n".join(f"{c['label']}: {c['before']} → {c['after']}" for c in p["changes"]), p["note"]]
        ws.append(row)
        for c in ws[ws.max_row][1:]:
            c.data_type = "s"                                  # words somebody typed are never a formula
            c.alignment = Alignment(vertical="top", wrap_text=c.column in (6, 7, 8))
        ws.cell(row=ws.max_row, column=1).number_format = "dd-mm-yyyy"
        ws.cell(row=ws.max_row, column=1).alignment = Alignment(vertical="top")
    for col, w in zip("ABCDEFGH", (12, 8, 24, 22, 20, 60, 46, 36)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:H{max(ws.max_row, 4)}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _bad(message):
    return Response({"success": False, "message": message}, status=status.HTTP_400_BAD_REQUEST)


class HistoryView(APIView):
    permission_classes = [IsCompanyHR]

    def get(self, request):
        org, params = request.hr_org, request.query_params
        try:
            qs, start, end = pick(org, params)
        except ValueError as err:
            return _bad(str(err))
        if params.get("download") == "xlsx":
            if qs.count() > MAX_ROWS:
                return _bad(f"Lebih dari {MAX_ROWS:,} perubahan. Persempit tanggal atau pilihannya.".replace(",", "."))
            resp = HttpResponse(workbook(org, qs, start, end),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            resp["Content-Disposition"] = f'attachment; filename="Riwayat_perubahan_{start}_{end}.xlsx"'
            return resp
        if params.get("before"):
            try:
                at, pk = params["before"].split("|")
                at, pk = datetime.fromisoformat(at.replace(" ", "+")), uuid.UUID(pk)
                if timezone.is_naive(at):
                    raise ValueError
            except ValueError:
                return _bad("Halaman tidak dikenal. Muat ulang.")
            rows = qs.filter(Q(created_at__lt=at) | Q(created_at=at, pk__lt=pk))
        else:
            rows = qs
        rows, names = list(rows[:PAGE + 1]), names_of(org)
        last = rows[PAGE - 1] if len(rows) > PAGE else None
        out = {"success": True, "from": start.isoformat(), "to": end.isoformat(),
               "entries": [payload(e, names) for e in rows[:PAGE]],
               "next": f"{last.created_at.isoformat()}|{last.pk}" if last else None}
        if not params.get("before"):                                              # the choices, once
            out["total"] = qs.count()
            out["roles"] = [{"key": k, "label": v[0]} for k, v in ROLES.items()]
            out["areas"] = [{"key": k, "label": v[0]} for k, v in AREAS.items()]
            out["people"] = _people(org, start, end)
        return Response(out)


def _people(org, start, end):
    """Everybody with a change in these days (whatever the other choices), the newest name and role of each."""
    seen = {}
    for pk, name, role in (AuditEntry.objects.filter(organization=org, actor__isnull=False,
                                                     created_at__gte=_start_of(start),
                                                     created_at__lt=_start_of(end + timedelta(days=1)))
                           .order_by("actor_id", "-created_at").distinct("actor_id")
                           .values_list("actor_id", "actor_name", "actor_role")):
        seen[pk] = {"id": str(pk), "name": name or "(tanpa nama)", "role_label": LABELS.get(role, "")}
    return sorted(seen.values(), key=lambda p: p["name"].lower())
