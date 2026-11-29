# =============================================================================
# === backend/apps/employees/crew.py ===
# =============================================================================
"""
G25-0 (29 Nov 2026) — who is whose atasan (SPV). Pure: works on a map {employee_id: atasan_id or None}, no database,
so the rules are tested in seconds and the Karyawan form, the bulk action and (G25-1 onwards) the phone all use the
same ones.

  chain(id, atasan_of)                      the atasan above someone, his atasan, and so on (stops at a loop)
  would_loop(id, new_atasan, atasan_of)     True when giving `id` this atasan would make a circle
  assign_problems(ids, new_atasan, ...)     for many people at once: {id: SELF | LOOP} for the ones to skip

The data is Employee.mandor (label "Atasan (SPV)"; its crew is `employee.crew`). A circle (Hadi under Arief while
Arief is under Hadi) is never allowed: G25 sends a person's own lembur and izin to his atasan, and a circle would
send them round forever.
"""
SELF, LOOP = "self", "loop"
MAX_LEVELS = 50                     # a company never has 50 levels; this only stops bad data from looping forever


def chain(employee_id, atasan_of, limit=MAX_LEVELS):
    """[atasan, atasan's atasan, ...] above employee_id. Stops at the top, at a loop already in the data, or at limit."""
    out, seen = [], {employee_id}
    current = atasan_of.get(employee_id)
    while current is not None and current not in seen and len(out) < limit:
        out.append(current)
        seen.add(current)
        current = atasan_of.get(current)
    return out


def would_loop(employee_id, new_atasan_id, atasan_of):
    """Giving employee_id the atasan new_atasan_id makes a circle: himself, or someone who is (indirectly) under him."""
    if new_atasan_id is None:
        return False
    return new_atasan_id == employee_id or employee_id in chain(new_atasan_id, atasan_of)


def assign_problems(employee_ids, new_atasan_id, atasan_of):
    """
    The same atasan for many people at once -> {id: SELF | LOOP} for the ones that must be skipped; the rest can take it.
    Judged on the map as it is now. That is enough: everyone gets the same atasan, so only people standing above the
    new atasan (his chain) can close a circle, and those are exactly the ones skipped (they keep their own atasan).
    """
    if new_atasan_id is None:
        return {}
    above = set(chain(new_atasan_id, atasan_of))
    problems = {}
    for employee_id in employee_ids:
        if employee_id == new_atasan_id:
            problems[employee_id] = SELF
        elif employee_id in above:
            problems[employee_id] = LOOP
    return problems
