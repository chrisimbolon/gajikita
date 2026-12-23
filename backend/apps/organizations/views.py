# =============================================================================
# === backend/apps/organizations/views.py ===
# =============================================================================
"""
The current user's own company ("Profil perusahaan", G33-1, 16 Des 2026).

  GET    /api/organizations/mine/        every office user: name, address, phone, logo + my role
  PATCH  /api/organizations/mine/        {name?, address?, phone?, invoice_code?}   owner or admin
  POST   /api/organizations/mine/logo/   multipart "logo" (PNG / JPG / WEBP)        owner or admin
  DELETE /api/organizations/mine/logo/   back to no logo                            owner or admin

This is the only place these are changed. Name, address and logo are printed on every slip, so a change is never
anonymous: each one is a line in the audit log, with the old and the new value.
"""
from django.core.files.base import ContentFile
from django.db import transaction
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import record_audit

from .logo import MAX_UPLOAD, LogoError, normalize
from .models import Organization
from .permissions import active_membership
from .serializers import OrganizationSerializer, OrganizationSettingsUpdateSerializer

NO_ORG = "Anda belum tergabung dalam perusahaan manapun."
MANAGERS = ("owner", "admin")
LABELS = {"name": "Nama", "address": "Alamat", "phone": "Telepon", "invoice_code": "Kode invoice"}


def _no(message, code):
    return Response({"success": False, "message": message}, status=code)


def _manager(request):
    """(membership, None) for an owner or admin, else (None, the answer to send)."""
    m = active_membership(request.user)
    if not m:
        return None, _no(NO_ORG, status.HTTP_404_NOT_FOUND)
    if request.user.must_change_password:                                            # G22-1: temporary password first
        return None, _no("Ganti password sementara dulu (Akun saya → Ubah password).", status.HTTP_403_FORBIDDEN)
    if m.role not in MANAGERS:
        return None, _no("Hanya pemilik atau admin perusahaan yang bisa mengubah profil perusahaan.",
                         status.HTTP_403_FORBIDDEN)
    return m, None


def _answer(organization):
    return Response({"success": True, "organization": OrganizationSerializer(organization).data})


def _delete_later(storage, name):
    """The old file goes only once the change is really saved."""
    if name:
        transaction.on_commit(lambda: storage.delete(name))


class MyOrganizationView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        m = active_membership(request.user)
        if not m:
            return _no(NO_ORG, status.HTTP_404_NOT_FOUND)
        from . import access                                                                # G39-0
        staff = m.role == "staff"
        return Response({"success": True, "organization": OrganizationSerializer(m.organization).data, "role": m.role,
                         # G39-0: Tidak / Lihat / Ubah per area for a staff login (None = HR: everything)
                         "access": access.levels_of(m) if staff else None,
                         "access_role": (m.access_role.name if staff and m.access_role_id else
                                         access.TEMPLATES[access.STAF_HR][0] if staff else None)})

    def patch(self, request):
        m, refused = _manager(request)
        if refused:
            return refused
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=m.organization_id)
            before = {f: getattr(org, f) for f in LABELS}
            serializer = OrganizationSettingsUpdateSerializer(org, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            changed = [f for f, v in serializer.validated_data.items() if v != before[f]]
            if changed:
                for f in changed:
                    setattr(org, f, serializer.validated_data[f])
                org.save(update_fields=changed)
                words = [f"Nama {before['name']} → {org.name}" if f == "name" else LABELS[f] for f in changed]
                record_audit(organization=org, actor=request.user, action="organization.profile", target=org,
                             summary=f"Profil perusahaan diubah: {', '.join(words)}",
                             before={f: before[f] for f in changed}, after={f: getattr(org, f) for f in changed})
        return _answer(org)


class MyLogoView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    def post(self, request):
        m, refused = _manager(request)
        if refused:
            return refused
        upload = request.FILES.get("logo")
        if upload is None:
            return _no("Pilih file logo dulu.", status.HTTP_400_BAD_REQUEST)
        try:
            png = normalize(upload.read(MAX_UPLOAD + 1))                              # never more than needed to refuse
        except LogoError as e:
            return _no(str(e), status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=m.organization_id)
            old = org.logo.name
            org.logo.save("logo.png", ContentFile(png), save=False)
            org.save(update_fields=["logo"])
            record_audit(organization=org, actor=request.user, action="organization.logo", target=org,
                         summary="Logo perusahaan diganti" if old else "Logo perusahaan ditambahkan",
                         before={"logo": old}, after={"logo": org.logo.name})
            _delete_later(org.logo.storage, old)
        return _answer(org)

    def delete(self, request):
        m, refused = _manager(request)
        if refused:
            return refused
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=m.organization_id)
            old = org.logo.name
            if old:
                _delete_later(org.logo.storage, old)
                org.logo = ""
                org.save(update_fields=["logo"])
                record_audit(organization=org, actor=request.user, action="organization.logo", target=org,
                             summary="Logo perusahaan dihapus", before={"logo": old}, after={"logo": ""})
        return _answer(org)
