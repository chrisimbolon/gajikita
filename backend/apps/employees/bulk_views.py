# =============================================================================
# === backend/apps/employees/bulk_views.py ===
# =============================================================================
"""
G25-0 (29 Nov 2026) — Karyawan: many people at once, before the supervisor flow (G25) starts.

  POST /api/hr/employees/bulk/atasan/        {ids, atasan: id | null}
       The same atasan (SPV) for everyone picked (null = none). Nobody becomes his own atasan and no circle is made
       (crew.py): those are skipped with the reason, the rest are saved. One audit entry per person changed.
  POST /api/hr/employees/bulk/phone-login/   {ids, reset: false}
       Phone + PIN login for everyone picked: a new PIN each, returned ONCE so HR can print the slips and hand them
       over in person (never by WhatsApp). People who already log in keep their PIN unless reset is true. Skipped
       with the reason: left the company, no phone number, a number someone else logs in with. The audit log says
       who got a login, never the PIN. The reply is not cached.

Every id is looked up inside HR's own company: one id from another company makes the whole request a 404 and
nothing is saved.
"""
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit
from apps.organizations.permissions import OWN, IsCompanyHR, IsCompanyStaff, own_problem   # G38-1

from . import crew
from .models import Employee
from .worker_login import enable_login

MAX_PEOPLE = 500
NOT_FOUND = "Ada karyawan yang tidak ditemukan di perusahaan ini. Muat ulang halaman, lalu pilih lagi."
SKIP_TEXT = {crew.SELF: "Tidak bisa menjadi atasan dirinya sendiri",
             crew.LOOP: "{atasan} ada di bawah {name}; atasan tidak boleh melingkar"}


def atasan_map(org):
    """{employee_id: atasan_id or None} for the whole company, as strings (one query)."""
    return {str(pk): (str(m) if m else None)
            for pk, m in Employee.objects.filter(organization=org).values_list("pk", "mandor_id")}


def has_left(employee, today):
    return not employee.is_active or bool(employee.end_date and employee.end_date < today)


def _bad(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "message": message}, status=code)


def _read_ids(raw):
    """-> (list of UUID strings, error message or None). Order kept, repeats dropped."""
    if not isinstance(raw, list) or not raw:
        return [], "Pilih minimal satu karyawan."
    if len(raw) > MAX_PEOPLE:
        return [], f"Paling banyak {MAX_PEOPLE} karyawan sekaligus."
    out = []
    for value in raw:
        try:
            text = str(uuid.UUID(str(value)))
        except (ValueError, TypeError, AttributeError):
            return [], NOT_FOUND
        if text not in out:
            out.append(text)
    return out, None


def _people(org, ids):
    """The picked employees, or None when any id is not in this company."""
    people = list(Employee.objects.filter(organization=org, pk__in=ids).select_related("mandor"))
    return people if len(people) == len(ids) else None


def _who(e):
    return {"id": str(e.pk), "employee_no": e.employee_no, "full_name": e.full_name}


class BulkAtasanView(APIView):
    permission_classes = [IsCompanyStaff]                       # G38-1: Staf HR too, never about themselves

    def post(self, request):
        org = request.hr_org
        ids, error = _read_ids(request.data.get("ids"))
        if error:
            return _bad(error, status.HTTP_404_NOT_FOUND if error == NOT_FOUND else status.HTTP_400_BAD_REQUEST)
        raw = request.data.get("atasan")
        if own_problem(request, *ids):
            return _bad(OWN, status.HTTP_403_FORBIDDEN)
        if own_problem(request, raw):
            return _bad("Staf HR tidak bisa menjadikan dirinya atasan orang lain. Minta HR.", status.HTTP_403_FORBIDDEN)
        atasan = None
        if raw not in (None, ""):
            try:
                atasan = Employee.objects.filter(organization=org, pk=uuid.UUID(str(raw))).first()
            except (ValueError, TypeError, AttributeError):
                atasan = None
            if atasan is None:
                return _bad("Atasan tidak ditemukan di perusahaan ini.", status.HTTP_404_NOT_FOUND)
            if has_left(atasan, timezone.localdate()):
                return _bad(f"{atasan.full_name} sudah keluar. Pilih atasan yang masih aktif.")
        people = _people(org, ids)
        if people is None:
            return _bad(NOT_FOUND, status.HTTP_404_NOT_FOUND)

        new_id = str(atasan.pk) if atasan else None
        problems = crew.assign_problems([str(e.pk) for e in people], new_id, atasan_map(org))
        changed, skipped, unchanged = [], [], 0
        with transaction.atomic():
            for e in sorted(people, key=lambda x: x.full_name.lower()):
                why = problems.get(str(e.pk))
                if why:
                    skipped.append({**_who(e), "reason": SKIP_TEXT[why].format(atasan=atasan.full_name, name=e.full_name)})
                    continue
                if (str(e.mandor_id) if e.mandor_id else None) == new_id:
                    unchanged += 1
                    continue
                before = e.mandor.full_name if e.mandor_id else ""
                e.mandor = atasan
                e.save(update_fields=["mandor", "updated_at"])
                after = atasan.full_name if atasan else ""
                record_audit(organization=org, actor=request.user, action="employee.atasan", target=e,
                             summary=f"{e.full_name}: atasan {before or '-'} -> {after or '-'}",
                             before={"atasan": before}, after={"atasan": after})
                changed.append(_who(e))
        target = f"atasan {atasan.full_name}" if atasan else "tanpa atasan"
        parts = [f"{len(changed)} karyawan sekarang {target}."]
        if unchanged:
            parts.append(f"{unchanged} sudah begitu sebelumnya.")
        if skipped:
            parts.append(f"{len(skipped)} dilewati.")
        return Response({"success": True, "message": " ".join(parts), "changed": changed, "unchanged": unchanged,
                         "skipped": skipped})


class BulkPhoneLoginView(APIView):
    permission_classes = [IsCompanyHR]

    def post(self, request):
        org = request.hr_org
        ids, error = _read_ids(request.data.get("ids"))
        if error:
            return _bad(error, status.HTTP_404_NOT_FOUND if error == NOT_FOUND else status.HTTP_400_BAD_REQUEST)
        reset = request.data.get("reset") in (True, "true", "1", 1)
        people = _people(org, ids)
        if people is None:
            return _bad(NOT_FOUND, status.HTTP_404_NOT_FOUND)

        today = timezone.localdate()
        done, skipped = [], []
        for e in sorted(people, key=lambda x: x.full_name.lower()):
            had_login = bool(e.user_id and e.login_phone)
            if has_left(e, today):
                skipped.append({**_who(e), "reason": "Sudah keluar"})
                continue
            if had_login and not reset:
                skipped.append({**_who(e), "reason": "Sudah aktif (PIN tidak diubah)"})
                continue
            phone = e.login_phone or e.phone
            if not phone:
                skipped.append({**_who(e), "reason": "No. HP belum diisi"})
                continue
            try:
                pin = enable_login(e, phone)                          # its own transaction, one person at a time
            except ValueError as err:
                skipped.append({**_who(e), "reason": str(err).rstrip(".")})
                continue
            record_audit(organization=org, actor=request.user, action="employee.phone_login", target=e,
                         summary=f"{e.full_name}: login HP {'PIN baru' if had_login else 'diaktifkan'} ({e.login_phone})",
                         after={"login_phone": e.login_phone, "new_pin": had_login})              # never the PIN itself
            done.append({**_who(e), "login_phone": e.login_phone, "pin": pin, "reset": had_login})
        message = f"{len(done)} karyawan bisa login di HP" + (f", {len(skipped)} dilewati." if skipped else ".")
        response = Response({"success": True, "message": message, "company": org.name, "done": done,
                             "skipped": skipped})
        response["Cache-Control"] = "no-store"
        return response
