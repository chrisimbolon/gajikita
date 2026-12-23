"""
Who may use HR's office screens (G2b, 27 Oct 2026): an active member of a
company whose role is owner, admin or hr. Workers (phone + PIN logins) have
no membership at all, so they never get in.

The permission also pins the acting company onto the request as
request.hr_org, so every HR view filters by it in one obvious place.

G38-1 (22 Des 2026) — "Staf HR (tanpa uang)", role "staff": works with attendance and employee data, never sees
money. Closed by default: IsCompanyHR (on every office view) does NOT let Staf HR in. A view is opened for Staf HR
one by one, with IsCompanyStaff (every method) or IsCompanyStaffRead (only reading; changes stay with HR), and only
after its answer has been checked for rupiah (or the rupiah are taken out for Staf HR: request.hr_staff). A view
somebody forgets stays closed. apps/organizations/tests/test_g38_1.py opens every opened view as Staf HR and fails
when an amount of money, a wage, NIK or a bank number comes back.

A Staf HR login is always tied to that person's own employee record (membership.employee): whatever is about
themselves — their own cuti, their own data, their own attendance decisions — is decided by HR, never by them
(own_problem below). A Staf HR whose link is gone (the record deleted) is let in nowhere until HR links it again.

G39-0 (23 Des 2026) — Akses pengguna: for a staff login the screen's AREA decides, not the class on the view.
access.URL_AREAS names every screen a staff role can ever reach (by URL name); the role's table says Tidak / Lihat /
Ubah per area (reading needs Lihat, anything else Ubah). A screen not in URL_AREAS keeps the G38 rule of its class
(IsCompanyHR: closed). Without a role of its own a staff login has the built-in «Staf HR (tanpa uang)», which is
exactly G38-1..3, so nothing changes until a Pemilik / Admin changes the table. HR (owner / admin / hr): unchanged.
"""
import uuid

from rest_framework.permissions import SAFE_METHODS, BasePermission

from . import access                                                                       # G39-0

HR_ROLES = ("owner", "admin", "hr")
STAFF = "staff"                                                                          # G38-1
OFFICE_ROLES = HR_ROLES + (STAFF,)
OWN = "Ini data atau pengajuan Anda sendiri; yang memutuskan HR, bukan Staf HR."
NO_LINK = "Login Staf HR ini belum terhubung ke data karyawannya. Minta Pemilik / Admin menghubungkannya di Pengguna."


def active_membership(user):
    return (user.memberships.filter(is_active=True).select_related("organization", "access_role")       # G39-0
            .order_by("id").first())


class IsCompanyHR(BasePermission):
    message = "Hanya pemilik atau HR perusahaan yang bisa membuka halaman ini."
    roles = HR_ROLES
    staff_writes = False

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if getattr(user, "must_change_password", False):                     # G22-1: temporary password first
            self.message = "Ganti password sementara dulu (Akun saya → Ubah password)."
            return False
        membership = active_membership(user)
        if membership is None or membership.role not in OFFICE_ROLES:
            return False
        staff = membership.role == STAFF
        levels = None
        if staff:
            if membership.employee_id is None:
                self.message = NO_LINK
                return False
            levels = access.levels_of(membership)                                           # G39-0
            match = getattr(request, "resolver_match", None)
            area = access.area_for(getattr(match, "url_name", None), request.method)
            if area is not None:
                if not access.allows(levels, area, request.method):
                    self.message = ("Peran Anda tidak membuka halaman ini. Minta Pemilik / Admin mengubahnya di "
                                    "Pengaturan → Akses pengguna." if levels.get(area) == access.NONE
                                    else "Peran Anda hanya bisa melihat ini; yang mengubah HR.")
                    return False
            elif STAFF not in self.roles:                                                    # G38-1: closed by default
                self.message = "Halaman ini hanya untuk HR. Staf HR tidak membuka data gaji dan uang."
                return False
            elif not self.staff_writes and request.method not in SAFE_METHODS:
                self.message = "Staf HR hanya bisa melihat ini; yang mengubah HR."
                return False
        elif membership.role not in self.roles:
            return False
        request.hr_org = membership.organization
        request.hr_membership = membership                                   # G38-1
        request.hr_staff = staff
        request.hr_access = levels                                           # G39-0: None for HR = everything
        return True


class IsCompanyStaff(IsCompanyHR):
    """G38-1: HR and Staf HR, every method. Only on views whose answers carry no money (or strip it for Staf HR)."""
    roles = OFFICE_ROLES
    staff_writes = True


class IsCompanyStaffRead(IsCompanyHR):
    """G38-1: HR does everything; Staf HR only reads (lists of shifts, locations, machines)."""
    roles = OFFICE_ROLES
    staff_writes = False


def is_staff(request):
    return bool(getattr(request, "hr_staff", False))


def own_employee_id(request):
    """The Staf HR's own employee id (str), or None for HR."""
    if not is_staff(request):
        return None
    return str(request.hr_membership.employee_id)


def own_problem(request, *employee_ids):
    """G38-1: OWN when a Staf HR acts on their own employee record, else None. HR: always None."""
    mine = own_employee_id(request)
    if mine is None:
        return None
    return OWN if any(_same(e, mine) for e in employee_ids if e not in (None, "")) else None


def _same(value, mine):
    try:
        return str(uuid.UUID(str(value))) == mine
    except (ValueError, TypeError, AttributeError):
        return False
