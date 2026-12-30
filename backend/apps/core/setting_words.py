"""
G45-3c (29 Des 2026) — a changed setting in HR's words, for «Riwayat perubahan».

The log keeps {field: old value} and {field: new value}. This turns them into lines such as
    Tarif «Hari Fuso»: tarif        Rp 150.000 per hari -> Rp 175.000 per hari
    Tarif «Hari Fuso»: yang berhak  (kosong) -> Basri
    Uang makan                      Per hari lembur -> Per hari hadir
when the log is READ, so changes made before today are readable too. The names come from the settings models; a setting
added later is readable by its verbose_name without touching this file (tests/test_g45_3c.py checks that it has one).
A value with an unknown shape says only that it changed, never a code or an error.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import models

from .changes import EMPTY, rupiah

ACTIONS = {"payroll.settings": ("payroll", "PayrollSettings", "Pengaturan payroll"),
           "leave.settings": ("leave", "LeaveSettings", "Pengaturan cuti")}
SET = "(sudah diatur)"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]

# settings whose model field has no name of its own
NAMES = {
    "overtime_mode": "Cara hitung lembur", "overtime_rounding": "Pembulatan lembur",
    "flat_overtime_hour": "Tarif lembur per jam", "flat_rest_day": "Tarif lembur hari libur",
    "meal_rule": "Uang makan", "meal_allowance": "Nilai uang makan", "late_fine_per_minute": "Denda terlambat per menit",
    "late_tolerance_minutes": "Toleransi terlambat (menit)",
    "bpjs_base_includes_allowance": "Upah BPJS = gaji pokok + tunjangan tetap", "jkk_rate": "JKK (kelompok risiko)",
    "jp_employee_rate": "Iuran JP karyawan", "jp_company_rate": "Iuran JP perusahaan",
}
PERCENT = {"jkk_rate", "jp_employee_rate", "jp_company_rate"}
PLAIN_NUMBER = {"separation_pay_months"}
KASBON = {"enabled": "dibuka", "approver": "yang menyetujui", "limit": "batas sebulan",
          "cutoff_day": "dicairkan setelah tanggal ini masuk gaji bulan berikutnya", "installment": "pinjaman cicilan dari HP",
          "max_months": "cicilan paling lama (bulan)", "above_limit": "di atas batas", "ask_until_day": "bisa diajukan sampai tanggal"}
SLIP = {"enabled": "ditampilkan", "when": "muncul", "time": "jam", "since": "mulai payroll bulan"}
VALUES = {"approver": {"hr": "HR saja", "atasan_hr": "Atasan, lalu HR"},
          "when": {"lock": "Saat payroll dikunci", "pay_date": "Pada tanggal bayar"},
          "above_limit": {"block": "tidak bisa diajukan", "special": "boleh diajukan, perlu persetujuan khusus"}}
SOURCES = {"manual": "Item manual (HR)", "produksi": "Dicatat per hari", "hari_kerja": "Hari kerja dari catatan harian",
           "bagi_hasil": "Bagi hasil kendaraan (ongkos − solar)"}
COLUMNS = {"": "Otomatis", "base": "Gaji Pokok", "piece": "Kubikasi / Insentif Kubikasi", "meal": "Uang Makan",
           "other_earning": "Insentif / Lainnya"}


def _number(v):
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return str(v)
    return f"{d:f}".rstrip("0").rstrip(".").replace(".", ",") if "." in f"{d:f}" else f"{d:f}"


def _money(v):
    try:
        return rupiah(v) if v not in (None, "") else EMPTY
    except InvalidOperation:
        return str(v)


def _date(v):
    try:
        return f"{date.fromisoformat(str(v)[:10]):%d-%m-%Y}"
    except ValueError:
        return str(v)


def _simple(v, key=""):
    if v is None or v == "" or v == [] or v == {}:
        return EMPTY
    if isinstance(v, bool):
        return "Ya" if v else "Tidak"
    if isinstance(v, dict):
        if v.get("kind") in ("rp", "pct"):                                         # a kasbon limit
            return _money(v.get("value")) if v["kind"] == "rp" else f"{_number(v.get('value'))}% dari gaji"
        return SET
    if isinstance(v, list):
        return SET
    if key == "since":
        y, _, m = str(v).partition("-")
        return f"{MONTHS[int(m) - 1]} {y}" if m.isdigit() and 1 <= int(m) <= 12 else str(v)
    return VALUES.get(key, {}).get(str(v)) or str(v)


def field_of(model, name):
    try:
        return model._meta.get_field(name)
    except Exception:                                                              # a setting that no longer exists
        return None


def label_of(model, name):
    f = field_of(model, name)
    return NAMES.get(name) or (str(f.verbose_name) if f is not None else name.replace("_", " "))


def _value(field, name, v):
    if v is None or v == "":
        return EMPTY
    if isinstance(v, bool):
        return "Ya" if v else "Tidak"
    if name in PERCENT:
        return f"{_number(Decimal(str(v)) * 100)}%"
    if field is not None and field.choices:
        return str(dict((str(k), t) for k, t in field.flatchoices).get(str(v), v))
    if isinstance(field, models.DecimalField):
        return _number(v) if name in PLAIN_NUMBER else _money(v)
    if isinstance(field, models.TimeField):
        return str(v)[:5]
    if isinstance(field, models.DateField):
        return _date(v)
    return _simple(v)


def _dict_lines(title, words, a, b):
    a, b = a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}
    return [(f"{title}: {words.get(k, k)}", _simple(a.get(k), k), _simple(b.get(k), k))
            for k in [*words, *(k for k in b if k not in words)] if a.get(k) != b.get(k)]


# ── Tarif per satuan ──

def _names(ids, people):
    return ", ".join(sorted(people.get(str(i).lower(), "(karyawan dihapus)") for i in ids)) or EMPTY


def _per_day(p):
    if not p:
        return "Apa adanya"
    return (f"Mulai {_number(p.get('full_from'))} {p.get('unit')} = 1 hari, kurang = "
            f"{'½ hari' if p.get('short') == 'half' else 'tidak dihitung'}")


def _rate_facts(r, people, labels):
    """{word: text} of one rate, the same words for every rate so two versions can be compared."""
    source, unit = r.get("source") or "manual", r.get("unit") or ""
    own = r.get("own_rates") if isinstance(r.get("own_rates"), dict) else {}
    out = {"nama": r.get("label") or "", "diisi lewat": SOURCES.get(source, source), "satuan": unit}
    if source == "bagi_hasil":
        out["bagian karyawan"] = f"{_number(r.get('share') or 0)}%"
        out["harga solar"] = f"{_money(r.get('fuel_price') or 0)} per liter"
    else:
        out["tarif"] = f"{_money(r.get('rate') or 0)} per {unit}"
    out["yang berhak"] = _names(r.get("eligible") or [], people)
    out["operator di HP"] = _names(r.get("operators") or [], people)
    out["cara hitung"] = _per_day(r.get("per_day"))
    out["tanya alat / kendaraan"] = "Ya" if r.get("ask_tool") else "Tidak"
    out["tarif sendiri"] = ", ".join(sorted(f"{people.get(str(i).lower(), '(karyawan dihapus)')} {_money(v)}"
                                            for i, v in own.items())) or EMPTY
    out["dihitung dari"] = ", ".join(labels.get(c, c) for c in r.get("from_codes") or []) or EMPTY
    out["periode"] = "Bulan kalender (1 s/d akhir bulan)" if r.get("period") == "calendar" else "Ikut periode payroll"  # G48
    if source == "hari_kerja":
        out["periode"] = "Ikut tarif yang dihitung"
        out["tambah 1× bila lebih dari"] = f"{_number(r['extra_over'])} sehari" if r.get("extra_over") else EMPTY
    out["kolom Daftar gaji"] = COLUMNS.get(r.get("column") or "", str(r.get("column")))
    return out


def _routes(r):
    out = {}
    for x in r.get("routes") or []:
        since = f" mulai {_date(x['from'])}" if x.get("from") else ""
        out[f"{x.get('name')}{since}"] = f"{_money(x.get('fare') or 0)}, {_number(x.get('liters') or 0)} L"
    return out


def _rate_lines(a, b, people):
    a = {str(r.get("code")): r for r in a or [] if isinstance(r, dict)}
    b = {str(r.get("code")): r for r in b or [] if isinstance(r, dict)}
    labels = {c: r.get("label") or c for c, r in [*a.items(), *b.items()]}
    out = []
    for code in [*a, *(c for c in b if c not in a)]:
        old, new = a.get(code), b.get(code)
        title = f"Tarif «{labels[code]}»"
        if old == new:
            continue
        if new is None or old is None:
            r = new or old
            f = _rate_facts(r, people, labels)
            text = " · ".join(f[k] for k in ("tarif", "bagian karyawan", "yang berhak") if k in f and f[k] != EMPTY)
            out.append((title, "(belum ada)", f"ditambah: {text}") if old is None else (title, text, "(dihapus)"))
            continue
        was, now = _rate_facts(old, people, labels), _rate_facts(new, people, labels)
        out += [(f"{title}: {k}", was.get(k, EMPTY), now.get(k, EMPTY))
                for k in [*was, *(k for k in now if k not in was)] if was.get(k) != now.get(k)]
        was, now = _routes(old), _routes(new)
        out += [(f"{title}: rute {k}", was.get(k, "(belum ada)"), now.get(k, "(dihapus)"))
                for k in [*was, *(k for k in now if k not in was)] if was.get(k) != now.get(k)]
    return out


# ── late rules, night rules, signatures ──

def _late(rules):
    def side(x):
        return f"mulai {x.get('minutes')} menit = {'1 hari' if x.get('halves') == 2 else '½ hari'}" if x else "denda per menit"
    return "; ".join(f"{'sejak ' + _date(r['from']) + ': ' if r.get('from') else ''}terlambat {side(r.get('late'))}, "
                     f"pulang cepat {side(r.get('early'))}" for r in rules) or EMPTY


def _night(rules):
    return "; ".join(f"pulang s/d {r['until']} = masuk {r['start']}" for r in rules) or EMPTY


def _signatures(rows):
    return "; ".join(" ".join(x for x in (r.get("title"), r.get("name"), f"({r['role']})" if r.get("role") else "") if x)
                     for r in rows) or EMPTY


LISTS = {"late_rules": _late, "night_ot_rules": _night, "rekap_signatures": _signatures}
DICTS = {"kasbon_requests": ("Kasbon dari HP", KASBON), "phone_slips": ("Slip gaji di HP", SLIP)}


def _lines(model, name, a, b, people):
    label = label_of(model, name)
    try:
        if name == "piece_rates":
            return _rate_lines(a, b, people)
        if name in DICTS:
            return _dict_lines(*DICTS[name], a, b)
        if name in LISTS:
            return [(label, LISTS[name](a or []), LISTS[name](b or []))]
        f = field_of(model, name)
        return [(label, _value(f, name, a), _value(f, name, b))]
    except Exception:                                                              # an old shape: still say that it changed
        return [(label, SET, "(diubah)")]


def readable(entry, people=None):
    """-> (summary, changes) of a settings entry in HR's words, or None for every other entry.
    people: {employee id: name}, or a function that gives it (asked only when a tarif changed)."""
    if entry.action not in ACTIONS:
        return None
    from django.apps import apps
    app, model, title = ACTIONS[entry.action]
    model = apps.get_model(app, model)
    data = entry.data or {}
    before, after = data.get("before") or {}, data.get("after") or {}
    if not isinstance(before, dict) or not isinstance(after, dict) or not after:
        return None
    names = {}
    if "piece_rates" in after:
        names = people() if callable(people) else (people or {})
    changes = [{"label": label, "before": was, "after": now} for k in after
               for label, was, now in _lines(model, k, before.get(k), after[k], names) if was != now]
    return summary_of(model, title, after), changes


def summary_of(model, title, keys):
    words = [DICTS[k][0] if k in DICTS else label_of(model, k) for k in keys]
    more = f" dan {len(words) - 4} lainnya" if len(words) > 4 else ""
    return f"{title} diubah: {', '.join(words[:4])}{more}"
