# =============================================================================
# === backend/apps/payroll/rekap_signatures.py ===
# =============================================================================
"""
G43-3a (26 Des 2026) — «Tanda tangan rekapan»: the signature boxes printed under Produksi → Per karyawan («Cetak
rekapan») and its Excel. DKCB (Anthony, WA 24 Des): the field records, Joko signs, the admin collects.

PayrollSettings.rekap_signatures = [{"title": "Diperiksa oleh", "name": "Joko", "role": "Pengawas"}, ...]
  up to 4 boxes, in order; a title is required, name and role are optional (an empty name prints a line to write the
  name by hand). Empty list = no signature boxes (as before). Paper only: nothing is calculated from it.
"""
MAX_BOXES = 4
LIMITS = {"title": 40, "name": 60, "role": 40}


class SignatureError(ValueError):
    pass


def parse(raw):
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise SignatureError("Tanda tangan rekapan tidak terbaca. Muat ulang halaman.")
    out = []
    for i, box in enumerate(raw, 1):
        box = box if isinstance(box, dict) else {}
        clean = {k: " ".join(str(box.get(k) or "").split()) for k in LIMITS}
        if not any(clean.values()):
            continue                                            # an empty row is simply left out
        if not clean["title"]:
            raise SignatureError(f"Kotak tanda tangan {i}: isi judulnya, misalnya «Diperiksa oleh».")
        for k, n in LIMITS.items():
            if len(clean[k]) > n:
                raise SignatureError(f"Kotak tanda tangan {i}: terlalu panjang (maks. {n} huruf).")
        out.append(clean)
    if len(out) > MAX_BOXES:
        raise SignatureError(f"Paling banyak {MAX_BOXES} kotak tanda tangan.")
    return out


def safe(raw):
    try:
        return parse(raw)
    except SignatureError:
        return []
