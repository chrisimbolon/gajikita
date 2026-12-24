"""
G39-1 (23 Des 2026) — Pengaturan → Akses pengguna (the table behind organizations/access.py).

  GET    /api/organizations/access/              the areas, the templates, the company's roles (with who has them).
                                                 Pemilik / Admin / HR read it; only Pemilik / Admin change it.
  POST   /api/organizations/access/roles/        {name, template}: a new role from a template
  PATCH  /api/organizations/access/roles/<key>/  {name?, levels?}: key "bawaan" = the built-in «Staf HR (tanpa uang)»
                                                 (its row is made on its first change)
  DELETE /api/organizations/access/roles/<uuid>/ a role of its own; whoever had it goes back to the built-in one

Every change is in the audit log ("access.role"). A staff login never reaches this (not an area, access.py).
"""
import uuid

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit

from . import access
from .models import AccessRole, OrganizationMembership

BUILTIN = "bawaan"
READERS = ("owner", "admin", "hr")
WRITERS = ("owner", "admin")
MAX_ROLES = 20


def _membership(user):
    if not user.is_authenticated or user.must_change_password:
        return None
    m = user.memberships.filter(is_active=True).select_related("organization").order_by("id").first()
    return m if m and m.role in READERS else None


def _bad(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "message": message}, status=code)


def _people(org):
    """{role id or BUILTIN: [names]} of the active staff logins."""
    out = {}
    for m in (OrganizationMembership.objects.filter(organization=org, role="staff", is_active=True)
              .select_related("user", "access_role").order_by("user__full_name")):
        own = m.access_role if m.access_role_id and m.access_role.organization_id == org.pk else None
        key = str(own.pk) if own is not None and not own.is_default else BUILTIN
        out.setdefault(key, []).append(m.user.full_name)
    return out


def _role_json(role, people):
    if role is None or role.is_default:
        key = BUILTIN
        return {"key": key, "id": str(role.pk) if role else None, "name": role.name if role else access.DEFAULT_NAME,
                "template": access.STAF_HR, "builtin": True,
                "levels": access.clean(role.levels if role else None, access.STAF_HR),
                "template_levels": access.TEMPLATES[access.STAF_HR][1], "people": people.get(key, [])}
    return {"key": str(role.pk), "id": str(role.pk), "name": role.name, "template": role.template, "builtin": False,
            "levels": access.clean(role.levels, role.template),
            "template_levels": access.TEMPLATES.get(role.template, access.TEMPLATES[access.STAF_HR])[1],
            "people": people.get(str(role.pk), [])}


def page(org, me):
    people = _people(org)
    roles = list(AccessRole.objects.filter(organization=org).order_by("created_at"))
    default = next((r for r in roles if r.is_default), None)
    return {"success": True, "can_edit": me.role in WRITERS, **access.catalog(),
            "roles": [_role_json(default, people)] + [_role_json(r, people) for r in roles if not r.is_default]}


def _words(levels):
    return ", ".join(f"{a.label}: {access.LABELS[levels[a.key]]}" for a in access.AREAS)


def _changes(before, after):
    return "; ".join(f"{a.label} {access.LABELS[before[a.key]]} → {access.LABELS[after[a.key]]}"
                     for a in access.AREAS if before[a.key] != after[a.key])


def _clean_name(raw, org, skip=None):
    name = " ".join(str(raw or "").split())
    if not name:
        return None, "Isi nama peran."
    if len(name) > 60:
        return None, "Nama peran paling panjang 60 huruf."
    taken = AccessRole.objects.filter(organization=org, name__iexact=name)
    if skip is not None:
        taken = taken.exclude(pk=skip.pk)
    if taken.exists() or (name.lower() == access.DEFAULT_NAME.lower() and not (skip and skip.is_default)):
        return None, "Nama peran itu sudah dipakai."
    return name, None


def _levels_in(raw):
    """Only real areas at levels they allow; anything else is refused (never silently changed)."""
    if not isinstance(raw, dict):
        return None, "Tabel akses tidak terbaca. Muat ulang halaman."
    for key, value in raw.items():
        a = access.BY_KEY.get(key)
        if a is None or value not in a.levels:
            return None, "Ada pilihan yang tidak dikenal. Muat ulang halaman."
    return raw, None


class AccessView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = _membership(request.user)
        if me is None:
            return _bad("Hanya Pemilik, Admin atau HR yang membuka Akses pengguna.", status.HTTP_403_FORBIDDEN)
        return Response(page(me.organization, me))


def _writer(request):
    me = _membership(request.user)
    if me is None or me.role not in WRITERS:
        return None, _bad("Hanya Pemilik atau Admin yang bisa mengubah Akses pengguna.", status.HTTP_403_FORBIDDEN)
    return me, None


class AccessRolesView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        me, refused = _writer(request)
        if refused:
            return refused
        org = me.organization
        template = str(request.data.get("template") or "")
        if template not in access.TEMPLATES:
            return _bad("Pilih template.")
        if AccessRole.objects.filter(organization=org).count() >= MAX_ROLES:
            return _bad(f"Paling banyak {MAX_ROLES} peran.")
        name, problem = _clean_name(request.data.get("name") or access.TEMPLATES[template][0], org)
        if problem:
            return _bad(problem)
        levels = access.clean(None, template)
        try:
            with transaction.atomic():
                role = AccessRole.objects.create(organization=org, name=name, template=template, levels=levels)
                record_audit(organization=org, actor=request.user, action="access.role", target=role,
                             summary=f"Peran baru «{name}» dari template {access.TEMPLATES[template][0]}",
                             after={"levels": levels})
        except IntegrityError:
            return _bad("Nama peran itu sudah dipakai.")
        out = page(org, me)
        out["message"] = f"Peran «{name}» dibuat."
        out["key"] = str(role.pk)
        return Response(out, status=status.HTTP_201_CREATED)


class AccessRoleView(APIView):
    permission_classes = [IsAuthenticated]

    def _role(self, org, key):
        if key == BUILTIN:
            return AccessRole.objects.filter(organization=org, is_default=True).first(), None
        try:
            pk = uuid.UUID(str(key))
        except ValueError:
            return None, _bad("Peran tidak ditemukan.", status.HTTP_404_NOT_FOUND)
        role = AccessRole.objects.filter(organization=org, pk=pk).first()
        return role, (None if role else _bad("Peran tidak ditemukan.", status.HTTP_404_NOT_FOUND))

    def patch(self, request, key):
        me, refused = _writer(request)
        if refused:
            return refused
        org = me.organization
        role, missing = self._role(org, key)
        if missing:
            return missing
        builtin = key == BUILTIN
        name = raw = None
        if "name" in request.data:                                   # checked before anything is written
            name, problem = _clean_name(request.data.get("name"), org,
                                        skip=role or AccessRole(organization=org, is_default=builtin))
            if problem:
                return _bad(problem)
        if "levels" in request.data:
            raw, problem = _levels_in(request.data.get("levels"))
            if problem:
                return _bad(problem)
        with transaction.atomic():
            if role is None:                                        # the built-in one, changed for the first time
                role, _ = AccessRole.objects.get_or_create(
                    organization=org, is_default=True,
                    defaults={"name": access.DEFAULT_NAME, "template": access.STAF_HR, "levels": access.clean(None)})
            role = AccessRole.objects.select_for_update().get(pk=role.pk)
            before = access.clean(role.levels, role.template)
            fields, said = [], []
            if name is not None and name != role.name:
                said.append(f"nama «{role.name}» → «{name}»")
                role.name = name
                fields.append("name")
            if raw is not None:
                after = access.clean({**before, **raw}, role.template)
                if after != before:
                    said.append(_changes(before, after))
                    role.levels = after
                    fields.append("levels")
            if fields:
                role.save(update_fields=fields + ["updated_at"])
                record_audit(organization=org, actor=request.user, action="access.role", target=role,
                             summary=f"Peran «{role.name}»: " + "; ".join(said),
                             before={"levels": before}, after={"levels": access.clean(role.levels, role.template)})
        out = page(org, me)
        out["message"] = "Peran disimpan. Berlaku langsung." if fields else "Tidak ada yang berubah."
        return Response(out)

    def delete(self, request, key):
        me, refused = _writer(request)
        if refused:
            return refused
        org = me.organization
        if key == BUILTIN:
            return _bad("Peran bawaan tidak bisa dihapus. Ubah tabelnya bila perlu.")
        role, missing = self._role(org, key)
        if missing:
            return missing
        if role.is_default:
            return _bad("Peran bawaan tidak bisa dihapus. Ubah tabelnya bila perlu.")
        with transaction.atomic():
            moved = list(OrganizationMembership.objects.filter(organization=org, access_role=role)
                         .values_list("user__full_name", flat=True))
            record_audit(organization=org, actor=request.user, action="access.role", target=role,
                         summary=f"Peran «{role.name}» dihapus" + (f"; kembali ke peran bawaan: {', '.join(moved)}"
                                                                   if moved else ""),
                         before={"levels": access.clean(role.levels, role.template)})
            role.delete()                                           # their memberships: SET_NULL = the built-in one
        out = page(org, me)
        out["message"] = "Peran dihapus."
        return Response(out)
