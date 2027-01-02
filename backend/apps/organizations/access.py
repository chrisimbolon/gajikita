"""
G39-0 (23 Des 2026) — Akses pengguna: what a staff role may open, area by area (Tidak / Lihat / Ubah).

One place decides it for every office screen:
  AREAS        the areas a company can switch, each with the levels it allows (Ringkasan has no "Ubah", Import file
               mesin no "Lihat") and the level of the built-in «Staf HR (tanpa uang)», which is exactly what G38-1..3
               gave a Staf HR. A company without its own roles keeps that, so installing this changes nothing.
  URL_AREAS    every /api/hr/ screen a staff role can ever reach, by URL name -> area (or per method). A screen that
               is not listed stays HR-only whatever a role says (permissions.py: closed by default).
  TEMPLATES    ready-made roles for a new company: Staf HR, Staf Absensi, Hanya lihat.

What no role can change (the screens are simply never listed here, and money.py strips rupiah for every staff role):
payroll, slips, wages, bank, BPJS, tax, kasbon and loans, Pengguna, Aturan vs UU; and nobody decides their own days
(permissions.own_problem). Reading a level never fails: an unknown area or value falls back to the role's template.
"""
from dataclasses import dataclass

NONE, VIEW, EDIT = "none", "view", "edit"
RANK = {NONE: 0, VIEW: 1, EDIT: 2}
LABELS = {NONE: "Tidak", VIEW: "Lihat", EDIT: "Ubah"}


@dataclass(frozen=True)
class Area:
    key: str
    label: str
    group: str
    hint: str
    levels: tuple
    staf_hr: str                       # the built-in «Staf HR (tanpa uang)» = G38-1..3


ALL, SEE, DO = (NONE, VIEW, EDIT), (NONE, VIEW), (NONE, EDIT)
AREAS = [
    Area("ringkasan", "Ringkasan", "Kerja harian", "Lembur dalam jam, tanpa rupiah", SEE, VIEW),
    Area("absensi", "Absensi", "Kerja harian", "Harian, rekap, log kehadiran", ALL, EDIT),
    Area("import_mesin", "Import file mesin", "Kerja harian", "Upload absensi dari mesin finger", DO, EDIT),
    Area("tinjau", "Perlu Tinjau", "Kerja harian", "Ubah = memutuskan potong / maafkan", ALL, EDIT),
    Area("catatan", "Catatan HR & Kejadian", "Kerja harian", "", ALL, EDIT),
    Area("lembur", "Lembur & SPL", "Kerja harian", "Jam saja", ALL, EDIT),
    Area("cuti", "Cuti & Izin", "Kerja harian", "Ubah = setujui / tolak, Catat formulir", ALL, EDIT),
    Area("sisa_cuti", "Sisa cuti", "Kerja harian", "Daftar + Unduh Excel", SEE, VIEW),
    Area("karyawan_daftar", "Daftar karyawan", "Orang", "Nama, No., status login", SEE, VIEW),
    Area("karyawan_detail", "Detail karyawan", "Orang",
         "Data diri, No. HP, email, ID mesin, jabatan · Ubah = juga Tambah karyawan", ALL, EDIT),
    Area("produksi", "Produksi", "Gaji", "Jumlah saja, tanpa tarif", ALL, VIEW),
    Area("lokasi", "Lokasi & mesin finger", "Pengaturan", "", ALL, VIEW),
    Area("shift", "Shift & jam kerja", "Pengaturan", "", ALL, VIEW),
    Area("pengaturan_cuti", "Pengaturan cuti", "Pengaturan", "", ALL, VIEW),
]
BY_KEY = {a.key: a for a in AREAS}

STAF_HR = "staf_hr"
TEMPLATES = {
    STAF_HR: ("Staf HR (tanpa uang)", {a.key: a.staf_hr for a in AREAS}),
    "staf_absensi": ("Staf Absensi", {
        "ringkasan": VIEW, "absensi": EDIT, "import_mesin": EDIT, "tinjau": EDIT, "catatan": EDIT, "lembur": VIEW,
        "cuti": VIEW, "sisa_cuti": VIEW, "karyawan_daftar": VIEW, "karyawan_detail": NONE, "produksi": NONE,
        "lokasi": VIEW, "shift": VIEW, "pengaturan_cuti": NONE}),
    "hanya_lihat": ("Hanya lihat", {a.key: (VIEW if VIEW in a.levels else NONE) for a in AREAS}),
}

# Every screen a staff role can reach. A str = one area for every method; a dict = by method ("*" = the rest).
# Reading (GET) needs Lihat, anything else needs Ubah.
URL_AREAS = {
    # Ringkasan, Sisa cuti
    "hr-summary": "ringkasan", "hr-summary-period": "ringkasan",                                       # G55
    "hr-leave-annual-balances": "sisa_cuti", "hr-leave-annual-ledger": "sisa_cuti",
    # Absensi
    "hr-att-daily": "absensi", "hr-att-day": "absensi", "hr-att-selfie": "absensi", "hr-att-rekap": "absensi",
    "hr-att-rekap-export": "absensi", "hr-att-log": "absensi",
    # Import file mesin
    "hr-fingerprint-import": "import_mesin", "hr-fingerprint-link": "import_mesin",
    # Perlu Tinjau
    "hr-att-checklist": "tinjau", "hr-att-checklist-dismiss": "tinjau", "hr-att-review": "tinjau",
    "hr-att-review-period": "tinjau", "hr-att-review-bulk": "tinjau", "hr-att-review-undo": "tinjau",
    "hr-att-decide": "tinjau", "hr-att-fix": "tinjau", "hr-att-day-resolve": "tinjau",
    "hr-att-meals": "tinjau",                                                                          # G46a
    # Catatan HR & Kejadian
    "hr-note-decisions": "catatan", "hr-note-decisions-apply": "catatan", "hr-note-decisions-undo": "catatan",
    "hr-day-notes-import": "catatan", "hr-day-notes-delete": "catatan", "hr-att-hr-notes-template": "catatan",
    "hr-att-hr-notes-import": "catatan", "hr-events": "catatan", "hr-event": "catatan",
    # Lembur & SPL
    "hr-spl": "lembur", "hr-spl-detail": "lembur", "hr-spl-cancel": "lembur", "hr-spl-attachment": "lembur",
    "hr-overtime": "lembur", "hr-att-overtime-import": "lembur",
    # Cuti & Izin
    "hr-leave": "cuti", "hr-leave-decide": "cuti", "hr-leave-waiting": "cuti", "hr-leave-attachment": "cuti",
    "hr-leave-balance": "cuti", "hr-leave-preview": "cuti", "hr-leave-half-day": "cuti",
    "hr-leave-half-day-cancel": "cuti",
    # Karyawan: the list is read by many pages; adding one is part of the detail
    "hr-employees": {"GET": "karyawan_daftar", "*": "karyawan_detail"},
    "hr-employee": "karyawan_detail", "hr-employee-pin-email": "karyawan_detail",
    "hr-employees-bulk-atasan": "karyawan_detail", "hr-employee-machine-ids": "karyawan_detail",
    "hr-contracts": {"GET": "karyawan_detail"},   # G43-3a: the list «perlu diputuskan»: reading only; deciding is HR
    # Produksi (rupiah stripped for every staff role)
    "hr-production": "produksi", "hr-production-day": "produksi", "hr-production-entry": "produksi",
    "hr-production-person": "produksi", "hr-production-day-fix": "produksi",                           # G43-1a
    "hr-production-fuel": "produksi", "hr-production-fuel-entry": "produksi",                          # G43-2a
    "hr-production-bulk": "produksi", "hr-production-bulk-template": "produksi",                       # G45-2a
    "hr-production-bulk-uploads": "produksi", "hr-production-bulk-undo": "produksi",
    # Lokasi & mesin finger
    "hr-sites": "lokasi", "hr-site": "lokasi", "hr-site-pin": "lokasi", "hr-fp-machines": "lokasi",
    "hr-fp-machine-main": "lokasi", "hr-fp-machine-fill-site": "lokasi", "hr-fp-machine": "lokasi",
    # Shift
    "hr-shifts": "shift", "hr-shift": "shift",
    # Pengaturan cuti
    "hr-leave-settings": "pengaturan_cuti", "hr-leave-annual": "pengaturan_cuti",
    "hr-leave-annual-rule": "pengaturan_cuti", "hr-leave-annual-rule-cancel": "pengaturan_cuti",
    "hr-leave-annual-opening": "pengaturan_cuti",
}


def clean(levels, template=STAF_HR):
    """A full, valid table: every area, each at a level it allows; anything unknown or missing -> the template."""
    base = TEMPLATES.get(template, TEMPLATES[STAF_HR])[1]
    out = {}
    for a in AREAS:
        v = (levels or {}).get(a.key) if isinstance(levels, dict) else None
        out[a.key] = v if v in a.levels else (base[a.key] if base[a.key] in a.levels else NONE)
    return out


def role_of(membership):
    """The AccessRole a staff membership follows: its own, else the company's built-in row (G39-1), else None
    (= the «Staf HR (tanpa uang)» template, untouched)."""
    role = getattr(membership, "access_role", None) if getattr(membership, "access_role_id", None) else None
    if role is not None and role.organization_id == membership.organization_id:      # another company's: never
        return role
    from .models import AccessRole
    return AccessRole.objects.filter(organization_id=membership.organization_id, is_default=True).first()


def levels_of(membership):
    """The table of a staff membership: its role's, or (no role chosen) the built-in «Staf HR (tanpa uang)»."""
    role = role_of(membership)
    if role is None:
        return clean(None)
    return clean(role.levels, role.template or STAF_HR)


DEFAULT_NAME = "Staf HR (tanpa uang)"


def area_for(url_name, method):
    """The area a request touches, or None: the screen is HR-only."""
    spec = URL_AREAS.get(url_name or "")
    if isinstance(spec, dict):
        return spec.get(method) or spec.get("*")
    return spec


def needed(method):
    return VIEW if method in ("GET", "HEAD", "OPTIONS") else EDIT


def allows(levels, area, method):
    return RANK[levels.get(area, NONE)] >= RANK[needed(method)]


def level(request, area):
    """The level of the acting user for an area: always Ubah for HR (owner / admin / hr)."""
    levels = getattr(request, "hr_access", None)
    return EDIT if levels is None else levels.get(area, NONE)


def catalog():
    """For the settings page (G39-1) and the frontend (G39-2)."""
    return {"areas": [{"key": a.key, "label": a.label, "group": a.group, "hint": a.hint, "levels": list(a.levels)}
                      for a in AREAS],
            "templates": [{"key": k, "name": n, "levels": dict(v)} for k, (n, v) in TEMPLATES.items()],
            "labels": LABELS}
