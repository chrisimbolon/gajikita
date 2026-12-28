"""
G45-3a (28 Des 2026) — in which role somebody acted, for the change log and for the days they decide.

Anthony (GMeet 27 Des): "modify oleh Staf HR harus muncul di log sebagai Staf HR". The role is taken when the change is
made and stored with it (AuditEntry.actor_role, AttendanceDay.decided_role), never looked up later: a Staf HR who
becomes HR next year stays Staf HR in this year's log.

  owner / admin / hr / staff   an office login, by its membership in that company
  worker                       a phone login (karyawan or atasan); deciding somebody's day = the atasan
  system                       nobody was logged in (a command, a schedule)
  ""                           not known: a change from before G45-3 by somebody whose role changed since
"""
OWNER, ADMIN, HR, STAFF, WORKER, SYSTEM = "owner", "admin", "hr", "staff", "worker", "system"
LABELS = {OWNER: "Pemilik", ADMIN: "Admin", HR: "HR", STAFF: "Staf HR", WORKER: "Karyawan (HP)", SYSTEM: "Sistem"}


def acting_role(user, organization_id):
    """-> (role, the company's own name for a Staf HR's role or ""). One query per login and company: the answer is
    kept on the user object, which lives as long as one request."""
    if user is None or not getattr(user, "is_authenticated", False):
        return SYSTEM, ""
    kept = user.__dict__.setdefault("_acting_roles", {})
    key = str(organization_id)
    if key not in kept:
        kept[key] = _look_up(user, organization_id)
    return kept[key]


def _look_up(user, organization_id):
    m = (user.memberships.filter(organization_id=organization_id).select_related("access_role")
         .order_by("-is_active", "id").first())
    if m is not None and m.role in LABELS:
        own = m.access_role if m.role == STAFF and m.access_role_id and not m.access_role.is_default else None
        return m.role, (own.name if own is not None and own.organization_id == m.organization_id else "")
    if getattr(user, "role", "") == "employee":                                  # the phone login (worker_login.py)
        return WORKER, ""
    return "", ""


def decider(role):
    """Who decided a day, in the words of the attendance screens: "Jam dikoreksi Staf HR", "Disetujui atasan"."""
    return {STAFF: "Staf HR", WORKER: "atasan"}.get(role or "", "HR")


def past_roles(apps, organization_id):
    """For the migrations: {user_id: (role, since)} of what is KNOWN about the past: the role of today, from the last
    time it was changed in Pengguna (None = never changed). Anything older stays without a role instead of guessed."""
    Membership = apps.get_model("organizations", "OrganizationMembership")
    Entry = apps.get_model("core", "AuditEntry")
    changed, handed = {}, None
    for target, at in (Entry.objects.filter(organization_id=organization_id, action="user.set_role")
                       .order_by("created_at").values_list("target_id", "created_at")):
        changed[target] = at
    handed = (Entry.objects.filter(organization_id=organization_id, action="user.make_owner")
              .order_by("-created_at").values_list("created_at", flat=True).first())
    out = {}
    for m in Membership.objects.filter(organization_id=organization_id):
        if m.role not in LABELS:
            continue
        since = changed.get(str(m.pk))
        if m.role in (OWNER, ADMIN) and handed and (since is None or handed > since):
            since = handed
        out[m.user_id] = (m.role, since)
    return out
