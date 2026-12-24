"""
G22-1 (28 Nov 2026) — "Pengguna": the company's office users (owner, admin, HR), managed inside SeeGaji.

  GET   /api/organizations/members/              the list + which roles I may give
  POST  /api/organizations/members/              {email, full_name, phone?, role} -> a temporary password, shown once
  PATCH /api/organizations/members/<id>/         {action: deactivate | activate | reset_password | set_role, role?}

G37-1 (21 Des 2026), Pengguna v2:
  POST  ... {..., invite: true}   the person gets an e-mail with a one-time link and chooses their own password; no
                                  password is made or shown (authentication/links.py). All or nothing: a refused
                                  e-mail saves nobody. Without `invite` the old way (a temporary password) stays.
  PATCH ... resend_invite         a fresh link (the old one stops working); only while they have no password yet
  PATCH ... edit {full_name, phone}
  PATCH ... make_owner {password} only the owner, to an active admin, with the owner's own password; the owner
                                  becomes admin (one owner per company). The company can now own its account.
  deactivate also voids any open link; the list shows "Undangan terkirim" (until when) or "Undangan habis".

G37-2 (21 Des 2026), changing a login e-mail safely (authentication/email_change.py):
  PATCH ... change_email {email}  has a password: a one-time link goes to the NEW address; the e-mail changes only
                                  when it is confirmed (the old one keeps working until then). Still invited (no
                                  password): the address is corrected at once and a fresh invitation goes to it.
                                  All or nothing: a refused e-mail changes nothing.
  PATCH ... cancel_email          the pending change stops; the list shows "Email baru belum dikonfirmasi".

G38-1 (22 Des 2026), "Staf HR (tanpa uang)" (role "staff"; what it may open: organizations/permissions.py):
  POST  ... {..., role: "staff", employee: <id>}   a Staf HR is always tied to their own employee record (active,
                                  in this company, not already tied to another office login)
  PATCH ... set_role {role: "staff", employee?}    the record is needed the same way (kept when already tied)
  PATCH ... set_employee {employee}                tie a Staf HR to another record (a mistake, or the old one deleted)
  GET   ... "employee_options": active employees not tied to an office login yet (name and No. only)

Who: an active owner or admin. An owner may add or change admin and hr; an admin only hr. Nobody changes or
switches off themselves or the owner here. A new user or a reset gets a temporary password that must be changed at
first login; switching someone off or resetting them signs them out of every device. Every change goes to the audit log.
"""
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication import email_change as EC                                     # G37-2
from apps.authentication import links as L                                              # G37-1
from apps.authentication.models import AccountLink, CustomUser
from apps.authentication.passwords import set_password, sign_out_everywhere, temp_password
from apps.core.audit import record_audit

from . import access                                                                       # G39-1
from .models import AccessRole, OrganizationMembership

ROLE_LABELS = {"owner": "Pemilik", "admin": "Admin", "hr": "HR", "staff": "Staf HR"}
ASSIGNABLE = {"owner": ("admin", "hr", "staff"), "admin": ("hr", "staff")}                  # G38-1: + Staf HR
NEEDS_EMPLOYEE = "Pilih data karyawan orang ini. Staf HR selalu terhubung ke data karyawannya sendiri."


def _employee_for(org, raw, membership=None):
    """G38-1: (Employee, None) or (None, the problem). Active, in this company, not tied to another office login."""
    from apps.employees.models import Employee
    if not raw:
        return None, NEEDS_EMPLOYEE
    emp = Employee.objects.filter(organization=org, pk=str(raw)).first() if _uuid(raw) else None
    if emp is None:
        return None, "Data karyawan tidak ditemukan."
    if emp.status != Employee.Status.ACTIVE:
        return None, f"{emp.full_name} sudah keluar; pilih karyawan yang aktif."
    taken = OrganizationMembership.objects.filter(organization=org, employee=emp, is_active=True)
    if membership is not None:
        taken = taken.exclude(pk=membership.pk)
    other = taken.select_related("user").first()
    if other is not None:
        return None, f"{emp.full_name} sudah terhubung ke login {other.user.full_name}."
    return emp, None


def _uuid(raw):
    import uuid
    try:
        uuid.UUID(str(raw))
        return True
    except ValueError:
        return False


def _employee_options(org):
    from apps.employees.models import Employee
    tied = (OrganizationMembership.objects.filter(organization=org, is_active=True, employee__isnull=False)
            .values_list("employee_id", flat=True))
    return [{"id": str(e.pk), "full_name": e.full_name, "employee_no": e.employee_no}
            for e in Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE).exclude(pk__in=tied)
            .order_by("full_name")]


def _manager(user):
    m = (user.memberships.filter(is_active=True).select_related("organization").order_by("id").first()
         if user.is_authenticated else None)
    return m if m and m.role in ASSIGNABLE and not user.must_change_password else None


def _row(m, me):
    u = m.user
    invite = None                                                                       # G37-1
    if not u.has_usable_password():
        link = L.open_link(u, AccountLink.Purpose.INVITE)
        invite = {"open": link is not None, "expires_at": link.expires_at.isoformat() if link else None}
    emp = m.employee                                                                    # G38-1
    own = m.access_role if m.access_role_id and m.access_role.organization_id == m.organization_id else None
    return {"id": str(m.pk), "role": m.role,
            # G39-1: the staff role (Akses pengguna); "bawaan" = the company's «Staf HR (tanpa uang)»
            "access_role": (({"key": str(own.pk), "name": own.name} if own is not None and not own.is_default
                             else {"key": "bawaan", "name": access.DEFAULT_NAME}) if m.role == "staff" else None), "role_label": ROLE_LABELS.get(m.role, m.role), "is_active": m.is_active,
            "employee": ({"id": str(emp.pk), "full_name": emp.full_name, "employee_no": emp.employee_no}
                         if emp is not None else None),
            "is_me": u.pk == me.pk,
            "user": {"id": str(u.pk), "email": u.email, "full_name": u.full_name, "phone": u.phone,
                     "last_login": u.last_login.isoformat() if u.last_login else None,
                     "must_change_password": u.must_change_password},
            "invite": invite, "email_change": EC.pending(u) if invite is None else None}      # G37-2


def _access_roles(org):
    """G39-1: the roles a Staf HR can be given (Pengguna), the built-in one first."""
    default = AccessRole.objects.filter(organization=org, is_default=True).first()
    out = [{"key": "bawaan", "name": default.name if default else access.DEFAULT_NAME}]
    return out + [{"key": str(r.pk), "name": r.name}
                  for r in AccessRole.objects.filter(organization=org, is_default=False).order_by("created_at")]


def _denied():
    return Response({"success": False, "message": "Hanya pemilik atau admin perusahaan yang bisa mengatur pengguna."},
                    status=status.HTTP_403_FORBIDDEN)


def _bad(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "message": message}, status=code)


class MembersView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = _manager(request.user)
        if not me:
            return _denied()
        rows = (OrganizationMembership.objects.filter(organization=me.organization)
                .select_related("user", "employee", "access_role")
                .exclude(user__role=CustomUser.Role.EMPLOYEE).order_by("-is_active", "user__full_name"))
        return Response({"success": True, "my_role": me.role, "can_assign": list(ASSIGNABLE[me.role]),
                         "members": [_row(m, request.user) for m in rows],
                         "employee_options": _employee_options(me.organization),               # G38-1
                         "access_roles": _access_roles(me.organization)})                       # G39-1

    def post(self, request):
        me = _manager(request.user)
        if not me:
            return _denied()
        email = (request.data.get("email") or "").strip().lower()
        name = (request.data.get("full_name") or "").strip()
        role = request.data.get("role") or "hr"
        if "@" not in email or "." not in email.split("@")[-1]:
            return _bad("Email belum benar.")
        if not name:
            return _bad("Nama wajib diisi.")
        if role not in ASSIGNABLE[me.role]:
            return _bad(f"Peran {ROLE_LABELS.get(role, role)} tidak bisa diberikan oleh {ROLE_LABELS[me.role]}.")
        if CustomUser.objects.filter(email__iexact=email).exists():
            return _bad("Email ini sudah dipakai akun lain. Pakai email lain.")
        emp = None
        if role == "staff":                                                              # G38-1
            emp, problem = _employee_for(me.organization, request.data.get("employee"))
            if problem:
                return _bad(problem)
        invite = request.data.get("invite") is True                                     # G37-1
        password = None if invite else temp_password()
        try:
            with transaction.atomic():
                # CustomUser.role is the platform-level kind of login: "owner" = an office user (not a phone/PIN worker).
                # Invited: no password at all (unusable) until they choose one from the e-mail.
                user = CustomUser.objects.create_user(email=email, password=password, full_name=name,
                                                      phone=(request.data.get("phone") or "").strip(),
                                                      role=CustomUser.Role.OWNER, must_change_password=not invite)
                m = OrganizationMembership.objects.create(organization=me.organization, user=user, role=role, is_active=True,
                                                          employee=emp)
                record_audit(organization=me.organization, actor=request.user, action="user.add", target=m,
                             summary=f"Pengguna baru {name} ({ROLE_LABELS[role]}), {email}"
                                     + (f", data karyawan {emp.full_name} ({emp.employee_no})" if emp else "")
                                     + (", diundang lewat email" if invite else ""))
                sent = L.send_invite(m, request.user) if invite else None              # refused -> nobody is saved
        except L.LinkError as err:
            return _bad(err.message, err.status)
        if invite:
            return Response({"success": True, "member": _row(m, request.user),
                             "invite": {"email": sent["email"], "expires_at": sent["expires_at"].isoformat()}},
                            status=status.HTTP_201_CREATED)
        return Response({"success": True, "member": _row(m, request.user), "temp_password": password},
                        status=status.HTTP_201_CREATED)


class MemberView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        me = _manager(request.user)
        if not me:
            return _denied()
        m = (OrganizationMembership.objects.filter(organization=me.organization, pk=pk).select_related("user").first())
        if m is None:
            return _bad("Pengguna tidak ditemukan.", status.HTTP_404_NOT_FOUND)
        if m.user_id == request.user.pk:
            return _bad("Akun sendiri diatur di Akun saya.")
        if m.role not in ASSIGNABLE[me.role]:
            return _bad(f"{ROLE_LABELS[me.role]} tidak bisa mengubah pengguna dengan peran {ROLE_LABELS.get(m.role, m.role)}.",
                        status.HTTP_403_FORBIDDEN)
        action, user = request.data.get("action"), m.user
        out = {}
        if action == "resend_invite":                                                    # G37-1
            if not m.is_active:
                return _bad("Aktifkan lagi dulu, lalu kirim undangan.")
            try:
                sent = L.send_invite(m, request.user)
            except L.LinkError as err:
                return _bad(err.message, err.status)
            m.refresh_from_db()
            return Response({"success": True, "member": _row(m, request.user),
                             "invite": {"email": sent["email"], "expires_at": sent["expires_at"].isoformat()}})
        if action == "change_email":                                                     # G37-2
            if not m.is_active or not user.is_active:
                return _bad("Aktifkan lagi dulu, lalu ganti emailnya.")
            email, problem = EC.clean_email(request.data.get("email"))
            problem = problem or EC.address_problem(user, email)
            if problem:
                return _bad(problem)
            try:
                if user.has_usable_password():
                    sent = EC.request_change(user, email, request.user, me.organization)
                    m.refresh_from_db()
                    return Response({"success": True, "member": _row(m, request.user),
                                     "email_change": {"new_email": sent["new_email"],
                                                      "expires_at": sent["expires_at"].isoformat()}})
                with transaction.atomic():                       # still invited: correct it, invite the new address
                    old = user.email
                    user.email = email
                    user.save(update_fields=["email"])
                    L.void_all(user)
                    record_audit(organization=me.organization, actor=request.user, action="user.email_fix", target=m,
                                 summary=f"Email undangan {user.full_name} dibetulkan: {old} → {email}",
                                 before={"email": old}, after={"email": email})
                    sent = L.send_invite(m, request.user, gap=False)    # refused -> the old address stays
            except L.LinkError as err:
                return _bad(err.message, err.status)
            m.refresh_from_db()
            m.user.refresh_from_db()
            return Response({"success": True, "member": _row(m, request.user),
                             "invite": {"email": sent["email"], "expires_at": sent["expires_at"].isoformat()}})
        if action == "cancel_email":                                                     # G37-2
            EC.cancel(user, request.user, me.organization)
            m.refresh_from_db()
            return Response({"success": True, "member": _row(m, request.user)})
        if action == "make_owner":                                                       # G37-1
            if me.role != "owner":
                return _bad("Hanya Pemilik yang bisa menyerahkan perusahaan.", status.HTTP_403_FORBIDDEN)
            if not request.user.check_password(request.data.get("password") or ""):
                return _bad("Password Anda salah.")
            if m.role != "admin" or not m.is_active or not user.is_active or not user.has_usable_password():
                return _bad("Pemilik baru harus Admin yang aktif dan sudah pernah login.")
            with transaction.atomic():
                m.role = "owner"
                m.save(update_fields=["role"])
                me.role = "admin"
                me.save(update_fields=["role"])
                record_audit(organization=me.organization, actor=request.user, action="user.make_owner", target=m,
                             summary=f"Pemilik diserahkan dari {request.user.full_name} kepada {user.full_name}")
            m.refresh_from_db()
            return Response({"success": True, "member": _row(m, request.user), "my_role": "admin"})
        with transaction.atomic():
            if action == "deactivate":
                m.is_active = False
                m.save(update_fields=["is_active"])
                if not user.memberships.filter(is_active=True).exists():
                    user.is_active = False                                   # cannot log in any more
                    user.save(update_fields=["is_active"])
                sign_out_everywhere(user)
                L.void_all(user)                                             # G37-1: an open invitation dies too
                summary = f"{user.full_name} dinonaktifkan"
            elif action == "activate":
                m.is_active = True
                m.save(update_fields=["is_active"])
                user.is_active = True
                user.save(update_fields=["is_active"])
                summary = f"{user.full_name} diaktifkan lagi"
            elif action == "reset_password":
                out["temp_password"] = temp_password()
                set_password(user, out["temp_password"], temporary=True)    # also signs them out everywhere
                L.void_all(user, AccountLink.Purpose.INVITE)                 # G37-1: a password now, no invitation
                                                                             # (G37-2: a pending e-mail change stays)
                summary = f"Password {user.full_name} direset (password sementara)"
            elif action == "edit":                                                       # G37-1
                name = (request.data.get("full_name") or "").strip()
                phone = (request.data.get("phone") or "").strip()
                if not name:
                    return _bad("Nama wajib diisi.")
                if len(name) > 200 or len(phone) > 20:
                    return _bad("Nama atau No. HP terlalu panjang.")
                before = {"full_name": user.full_name, "phone": user.phone}
                user.full_name, user.phone = name, phone
                user.save(update_fields=["full_name", "phone"])
                summary = f"Data {name} diubah"
                record_audit(organization=me.organization, actor=request.user, action="user.edit", target=m,
                             summary=summary, before=before, after={"full_name": name, "phone": phone})
                m.refresh_from_db()
                return Response({"success": True, "member": _row(m, request.user)})
            elif action == "set_role":
                role = request.data.get("role")
                if role not in ASSIGNABLE[me.role]:
                    return _bad(f"Peran {ROLE_LABELS.get(role, role)} tidak bisa diberikan oleh {ROLE_LABELS[me.role]}.")
                before = m.role
                fields = ["role"]
                if role == "staff":                                                      # G38-1: tied to a record
                    raw = request.data.get("employee") or (str(m.employee_id) if m.employee_id else None)
                    emp, problem = _employee_for(me.organization, raw, m)
                    if problem:
                        return _bad(problem)
                    m.employee = emp
                    fields.append("employee")
                m.role = role
                m.save(update_fields=fields)
                summary = f"Peran {user.full_name}: {ROLE_LABELS[before]} → {ROLE_LABELS[role]}"
            elif action == "set_access_role":                                            # G39-1
                if m.role != "staff":
                    return _bad("Peran akses hanya untuk Staf HR.")
                key = str(request.data.get("access_role") or "bawaan")
                role = None
                if key != "bawaan":
                    try:
                        role = AccessRole.objects.filter(organization=me.organization, pk=key).first()
                    except (ValueError, Exception):
                        role = None
                    if role is None:
                        return _bad("Peran akses tidak ditemukan. Muat ulang halaman.")
                    if role.is_default:
                        role = None
                before = m.access_role.name if m.access_role_id and not m.access_role.is_default else access.DEFAULT_NAME
                m.access_role = role
                m.save(update_fields=["access_role"])
                summary = f"Peran akses {user.full_name}: {before} → {role.name if role else access.DEFAULT_NAME}"
            elif action == "set_employee":                                               # G38-1
                if m.role != "staff":
                    return _bad("Data karyawan hanya dihubungkan untuk Staf HR.")
                emp, problem = _employee_for(me.organization, request.data.get("employee"), m)
                if problem:
                    return _bad(problem)
                m.employee = emp
                m.save(update_fields=["employee"])
                summary = f"{user.full_name} (Staf HR) dihubungkan ke data karyawan {emp.full_name} ({emp.employee_no})"
            else:
                return _bad("Aksi tidak dikenal.")
            record_audit(organization=me.organization, actor=request.user, action=f"user.{action}", target=m,
                         summary=summary)
        m.refresh_from_db()
        m.user.refresh_from_db()
        return Response({"success": True, "member": _row(m, request.user), **out})
