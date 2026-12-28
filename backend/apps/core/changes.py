"""
G45-3a (28 Des 2026) — what changed in a record, field by field, for the change log.

    before = snapshot(emp, FIELDS)          # {field: (value to compare, words to show)}
    ... save ...
    changes = differences(before, snapshot(emp, FIELDS), FIELDS)
    -> [{"key", "label", "before", "after"}, ...]

FIELDS is {field: label}. Numbers that identify a person or an account (SECRET) show only their last 4 digits: the log
says THAT the bank account changed, by whom and when, without becoming a second place that holds the numbers.
"""
from datetime import date, datetime, time
from decimal import Decimal

from django.db import models

SECRET = {"nik", "npwp", "bank_account_no", "bpjs_kesehatan_no", "bpjs_tk_no"}
EMPTY = "(kosong)"


def rupiah(value):
    return "Rp " + f"{Decimal(value):,.0f}".replace(",", ".")


def _masked(text):
    return f"••••{text[-4:]}" if len(text) > 4 else "••••"


def _show(obj, name, field, value):
    if value in (None, ""):
        return EMPTY
    if name == "working_days":                                                    # a shift: "123456"
        return ", ".join(("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")[int(d) - 1] for d in value if d in "1234567")
    if name in SECRET:
        return _masked(str(value))
    if isinstance(field, models.BooleanField):
        return "Ya" if value else "Tidak"
    if field is not None and getattr(field, "choices", None):
        return str(getattr(obj, f"get_{name}_display")())
    if isinstance(field, models.DecimalField):
        return rupiah(value)
    if isinstance(value, datetime):
        return f"{value:%d-%m-%Y %H:%M}"
    if isinstance(value, date):
        return f"{value:%d-%m-%Y}"
    if isinstance(value, time):
        return f"{value:%H:%M}"
    return str(value)[:120]


def snapshot(obj, fields):
    out = {}
    for name in fields:
        field = obj._meta.get_field(name)
        if field.many_to_many:
            rows = sorted(getattr(obj, name).all(), key=str)
            out[name] = (tuple(str(r.pk) for r in rows), ", ".join(_name(r) for r in rows)[:200] or EMPTY)
        elif field.is_relation:
            other = getattr(obj, name)
            out[name] = (getattr(obj, field.attname), _name(other) if other is not None else EMPTY)
        else:
            value = getattr(obj, name)
            out[name] = ("" if value is None else value, _show(obj, name, field, value))
    return out


def _name(row):
    return getattr(row, "full_name", "") or getattr(row, "name", "") or str(row)


def differences(before, after, fields):
    return [{"key": k, "label": label, "before": before[k][1], "after": after[k][1]}
            for k, label in fields.items() if before[k][0] != after[k][0]]


def labels_text(changes, most=4):
    """"No. HP, Jabatan diubah" for the summary line."""
    names = [c["label"] for c in changes]
    more = f" dan {len(names) - most} lainnya" if len(names) > most else ""
    return f"{', '.join(names[:most])}{more} diubah"
