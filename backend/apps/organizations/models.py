# =============================================================================
# === backend/apps/organizations/models.py ===
# =============================================================================
"""
One Organization = one company using GajiKita (the tenant).
Slimmed from Arthasee: the workshop-only fields (appointment capacity,
period-closing rule, onboarding gate) are left out until needed.
"""
import re
import uuid

from django.conf import settings
from django.db import models


def logo_path(instance, filename):
    """A new name on every upload, so a replaced logo can never be shown from an old copy."""
    return f"logos/{instance.pk}/{uuid.uuid4().hex}.png"


class Organization(models.Model):
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name         = models.CharField(max_length=200, verbose_name="Nama Perusahaan")
    plan         = models.CharField(max_length=50, default="free", verbose_name="Paket")
    is_active    = models.BooleanField(default=True, verbose_name="Aktif")
    invoice_code = models.CharField(
        max_length=10, blank=True, default="", verbose_name="Kode Invoice",
        help_text="Kode singkat untuk penomoran dokumen, mis. 'MK'. Diisi otomatis dari nama perusahaan.",
    )
    phone      = models.CharField(max_length=30, blank=True, default="", verbose_name="Telepon")
    address    = models.TextField(blank=True, default="", verbose_name="Alamat")
    # G33-1: always the PNG that logo.normalize() made, never the uploaded file
    logo       = models.FileField(upload_to=logo_path, max_length=200, blank=True, default="", verbose_name="Logo")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = "Organization"
        verbose_name_plural = "Organizations"

    def __str__(self):
        return self.name

    _LEGAL_PREFIX_RE = re.compile(r"^\s*(CV|PT|UD)\.?\s+", re.IGNORECASE)

    def save(self, *args, **kwargs):
        if self._state.adding and not self.invoice_code:
            self.invoice_code = self._generate_invoice_code()
        super().save(*args, **kwargs)

    def _generate_invoice_code(self):
        """Same rule as Arthasee: drop CV/PT/UD, then initials of the first words."""
        cleaned = self._LEGAL_PREFIX_RE.sub("", self.name or "").strip()
        words = re.findall(r"[A-Za-z]+", cleaned)
        if not words:
            return "ORG"
        code = words[0][:3].upper() if len(words) == 1 else "".join(w[0] for w in words[:4]).upper()
        return code[:10] or "ORG"


class AccessRole(models.Model):
    """G39-0 (23 Des 2026): a staff role of a company (Pengaturan → Akses pengguna): Tidak / Lihat / Ubah per area.
    The areas and what each level opens live in organizations/access.py; a membership without a role has the
    built-in «Staf HR (tanpa uang)». Money, payroll and Pengguna are never in a role (access.py, money.py)."""
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="access_roles")
    name         = models.CharField(max_length=60, verbose_name="Nama peran")
    template     = models.CharField(max_length=20, default="staf_hr", verbose_name="Dibuat dari")
    levels       = models.JSONField(default=dict, blank=True, verbose_name="Tidak / Lihat / Ubah per area")
    # ready for "only these lokasi" (not used yet): True = every site
    all_sites    = models.BooleanField(default=True, verbose_name="Semua lokasi")
    # G39-1: the company's «Staf HR (tanpa uang)»: every staff login without a role of its own uses it (one per company)
    is_default   = models.BooleanField(default=False, verbose_name="Peran bawaan")
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = "Access Role"
        verbose_name_plural = "Access Roles"
        unique_together     = [("organization", "name")]
        ordering            = ["created_at"]
        constraints         = [models.UniqueConstraint(fields=["organization"], condition=models.Q(is_default=True),
                                                       name="one_default_access_role")]

    def __str__(self):
        return f"{self.name} @ {self.organization}"


class OrganizationMembership(models.Model):
    """Who belongs to which company, and with what role. TenantScopedAPIView
    reads this to decide which rows a request may touch."""
    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="memberships")
    user         = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role         = models.CharField(max_length=50, default="member", verbose_name="Peran")
    is_active    = models.BooleanField(default=True, verbose_name="Aktif")
    created_at   = models.DateTimeField(auto_now_add=True)
    # G38-1: a Staf HR login is tied to that person's own employee record, so whatever is about themselves is decided
    # by HR (organizations/permissions.py own_problem). Empty for owner / admin / hr.
    employee     = models.ForeignKey("employees.Employee", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="office_memberships", verbose_name="Data karyawan orang ini")
    # G39-0: the staff role (Akses pengguna); empty = the built-in «Staf HR (tanpa uang)»
    access_role  = models.ForeignKey(AccessRole, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="memberships", verbose_name="Peran akses")

    class Meta:
        verbose_name        = "Organization Membership"
        verbose_name_plural = "Organization Memberships"
        unique_together     = [("organization", "user")]

    def __str__(self):
        return f"{self.user} @ {self.organization} ({self.role})"
