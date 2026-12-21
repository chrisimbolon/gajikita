# =============================================================================
# === backend/apps/authentication/models.py ===
# =============================================================================
import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models


class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email wajib diisi.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", "super_admin")
        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """
    Deliberately minimal roles for Phase 1 — "owner" (shop staff,
    default) and "super_admin" (platform-level access, matches
    TenantScopedAPIView's bypass check). Nothing about mechanics,
    multi-level shop staff hierarchy, or per-technician access was on
    the handwritten spec — inventing that now would be exactly the
    premature complexity every DevelopIndo roadmap has avoided. Add
    real roles when a real need for them shows up, not before.
    """
    class Role(models.TextChoices):
        OWNER       = "owner",       "Pemilik Perusahaan"
        SUPER_ADMIN = "super_admin", "Super Admin"
        EMPLOYEE    = "employee",    "Karyawan (login HP + PIN)"

    id         = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email      = models.EmailField(unique=True)
    full_name  = models.CharField(max_length=200, verbose_name="Nama Lengkap")
    phone      = models.CharField(max_length=20, blank=True, verbose_name="Nomor Telepon")
    role       = models.CharField(max_length=20, choices=Role.choices, default=Role.OWNER)
    is_active  = models.BooleanField(default=True)
    is_staff   = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    # G22-1: a password given by someone else (a new HR user, a reset) must be replaced at first login;
    # until then the office screens refuse (IsCompanyHR) and the app sends them to "Akun saya".
    must_change_password = models.BooleanField(default=False, verbose_name="Wajib ganti password")

    objects = CustomUserManager()

    USERNAME_FIELD  = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        verbose_name        = "User"
        verbose_name_plural  = "Users"

    def __str__(self):
        return self.email


class AccountLink(models.Model):
    """
    G37-1 (21 Des 2026): a one-time link sent by e-mail to an office user: an invitation ("Buat password saya") or,
    from G37-2, the confirmation of a new e-mail address. Only the SHA-256 of the token is stored; the token itself
    travels once, in the e-mail. A link is open while not used, not voided and not expired; making a new one of the
    same kind for the same person voids the older ones. Kept after use (who invited whom, when).
    """
    class Purpose(models.TextChoices):
        INVITE = "invite", "Undangan"
        EMAIL  = "email",  "Konfirmasi email baru"

    id           = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user         = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="account_links")
    organization = models.ForeignKey("organizations.Organization", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    purpose      = models.CharField(max_length=10, choices=Purpose.choices)
    token_hash   = models.CharField(max_length=64, unique=True)
    new_email    = models.EmailField(blank=True, default="")
    created_by   = models.ForeignKey(CustomUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at   = models.DateTimeField(auto_now_add=True)
    expires_at   = models.DateTimeField()
    used_at      = models.DateTimeField(null=True, blank=True)
    voided_at    = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name        = "Tautan akun"
        verbose_name_plural = "Tautan akun"
        indexes             = [models.Index(fields=["user", "purpose"], name="acctlink_user_purpose")]

    def __str__(self):
        return f"{self.get_purpose_display()} {self.user}"
