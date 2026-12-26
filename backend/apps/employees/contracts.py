# =============================================================================
# === backend/apps/employees/contracts.py ===
# =============================================================================
"""
G43-3a (26 Des 2026) — kontrak & masa percobaan: HR's decisions, saved. The rules are in contract_rules.py (pure).

  rules_of(org)              the company's «Pengingat kontrak» (off when never saved)
  people(org)                active employees as contract_rules.Person (one query + the step counts)
  due(org, today)            the list «perlu diputuskan»
  info(emp)                  «Riwayat kontrak», warnings, the latest step (and whether it can be undone) for Karyawan
  decide(org, emp, actor, action, data)
      extend       {start?, end, note?}     a new term: «Kontrak sampai» = end. start defaults to the day after the
                                            current end; a new term never starts inside the current one.
      permanent    {start?}                 PKWTT from `start` (default: the day after «Kontrak sampai»); the contract
                                            date is emptied, the history stays.
      end          {last_day?}              not extended: Tanggal keluar = last_day (default «Kontrak sampai»). The
                                            answer points to Hak akhir karyawan with «Kontrak (PKWT) berakhir».
      probation_pass                         masa percobaan passed.
      probation_fail {last_day}              not passed: Tanggal keluar = last_day.
      undo                                   the latest step, exactly back, if nobody changed those fields since.
  Every action: the employee row locked (select_for_update), one ContractStep with before / after, one audit line.
  Status (Aktif / Keluar) is never changed here: like a Tanggal keluar typed on Karyawan, payroll keeps the person
  up to that day.
"""
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.core.audit import record_audit

from . import contract_rules as R
from .models import ContractReminderSettings, ContractStep, Employee

UNDO_DAYS = 30
FIELDS = ("employment_type", "contract_end_date", "end_date", "probation_result")


class ContractError(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.message, self.field = message, field


def rules_of(org):
    row = ContractReminderSettings.objects.filter(organization=org).first()
    return R.safe(row.rules if row else None)


def _iso(d):
    return d.isoformat() if d else None


def _person(e, extends=0):
    return R.Person(id=str(e.pk), name=e.full_name, employment_type=e.employment_type, join_date=e.join_date,
                    contract_end=e.contract_end_date, probation_end=e.probation_end_date,
                    probation_result=e.probation_result, end_date=e.end_date, active=e.is_active,
                    position=e.position, employee_no=e.employee_no, term_no=1 + extends)


def people(org):
    qs = (Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE, end_date__isnull=True)
          .filter(Q(contract_end_date__isnull=False) | Q(probation_end_date__isnull=False))
          .annotate(n_ext=Count("contract_steps", filter=Q(contract_steps__kind=ContractStep.Kind.EXTEND))))
    return [_person(e, e.n_ext) for e in qs]


def due(org, today, rules=None):
    return R.due_rows(people(org), today, rules or rules_of(org))


def _steps(emp):
    cache = getattr(emp, "_prefetched_objects_cache", {}).get("contract_steps")
    steps = list(cache) if cache is not None else list(emp.contract_steps.all())
    return sorted(steps, key=lambda s: s.created_at)


def _undo_problem(emp, step, today):
    if step.created_at.date() < today - timedelta(days=UNDO_DAYS):
        return f"Langkah ini lebih dari {UNDO_DAYS} hari yang lalu; ubah datanya di Karyawan."
    now = _values(emp)
    if any(now.get(k) != v for k, v in (step.after or {}).items()):
        return "Data karyawan sudah diubah setelah langkah ini; ubah langsung di Karyawan."
    return None


def info(emp, today=None):
    """For the Karyawan screen (EmployeeSerializer.contract). Reads the prefetched steps (no query per row)."""
    today = today or timezone.localdate()
    steps = _steps(emp)
    as_dicts = [{"kind": s.kind, "start": s.start, "end": s.end} for s in steps]
    last = steps[-1] if steps else None
    extends = sum(1 for s in steps if s.kind == ContractStep.Kind.EXTEND)
    return {
        "term_no": 1 + extends if emp.employment_type == R.PKWT else None,
        "terms": R.terms(emp.join_date, as_dicts, emp.contract_end_date, emp.employment_type),
        "total": R.total_text(emp.join_date, emp.contract_end_date) if emp.employment_type == R.PKWT else "",
        "warnings": R.warnings(emp.employment_type, emp.join_date, emp.probation_end_date, emp.contract_end_date),
        "steps": [{"id": str(s.id), "kind": s.kind, "label": s.get_kind_display(), "start": _iso(s.start),
                   "end": _iso(s.end), "note": s.note, "by": s.by_name, "at": s.created_at.isoformat()}
                  for s in steps[-10:]],
        "can_undo": bool(last) and _undo_problem(emp, last, today) is None,
    }


def _values(emp):
    return {"employment_type": emp.employment_type, "contract_end_date": _iso(emp.contract_end_date),
            "end_date": _iso(emp.end_date), "probation_result": emp.probation_result}


def _date(data, key, label, default=None, required=False):
    raw = data.get(key)
    if raw in (None, ""):
        if required and default is None:
            raise ContractError(f"Isi {label}.", key)
        return default
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        raise ContractError(f"{label.capitalize()} tidak terbaca.", key) from None


def _must_be_active(emp):
    if not emp.is_active or emp.end_date:
        raise ContractError(f"{emp.full_name} sudah punya tanggal keluar; tidak ada lagi yang diputuskan.")


def _must_be_pkwt(emp):
    if emp.employment_type != R.PKWT:
        raise ContractError(f"{emp.full_name} bukan karyawan kontrak (PKWT).")


def decide(org, emp_id, actor, action, data, today=None):
    """-> {"message", "warnings", "next", "employee"(the locked Employee)}; ContractError for HR to read."""
    today = today or timezone.localdate()
    data = data if isinstance(data, dict) else {}
    note = str(data.get("note") or "").strip()[:200]
    with transaction.atomic():
        emp = Employee.objects.select_for_update().get(organization=org, pk=emp_id)
        before = _values(emp)
        out = {"warnings": [], "next": None}
        step = {"start": None, "end": None}

        if action == "undo":
            return _undo(org, emp, actor, today)

        if action == "extend":
            _must_be_active(emp)
            _must_be_pkwt(emp)
            current = emp.contract_end_date
            start = _date(data, "start", "tanggal mulai", default=current + timedelta(days=1) if current else None,
                          required=True)
            end = _date(data, "end", "tanggal kontrak sampai", required=True)
            if end < start:
                raise ContractError("Tanggal «sampai» tidak boleh sebelum tanggal mulai.", "end")
            if start <= emp.join_date:
                raise ContractError("Kontrak baru harus mulai setelah tanggal masuk.", "start")
            if current and start <= current:
                raise ContractError(f"Kontrak sekarang masih sampai {R.day_text(current)}; kontrak baru mulai sesudahnya.",
                                    "start")
            emp.contract_end_date = end
            step.update(start=start, end=end)
            kind = ContractStep.Kind.EXTEND
            n = 2 + emp.contract_steps.filter(kind=ContractStep.Kind.EXTEND).count()
            msg = f"Kontrak {emp.full_name} diperpanjang: kontrak ke-{n}, {R.day_text(start)} – {R.day_text(end)}."
            out["warnings"] = [w for w in R.warnings(R.PKWT, emp.join_date, None, end) if w["code"] == "pkwt_over_5y"]

        elif action == "permanent":
            _must_be_active(emp)
            _must_be_pkwt(emp)
            current = emp.contract_end_date
            start = _date(data, "start", "tanggal mulai tetap", default=current + timedelta(days=1) if current else today)
            if start <= emp.join_date:
                raise ContractError("Tanggal mulai tetap harus setelah tanggal masuk.", "start")
            emp.employment_type, emp.contract_end_date = R.PKWTT, None
            step.update(start=start)
            kind = ContractStep.Kind.PERMANENT
            msg = f"{emp.full_name} menjadi karyawan tetap (PKWTT) mulai {R.day_text(start)}."

        elif action == "end":
            _must_be_active(emp)
            _must_be_pkwt(emp)
            last = _date(data, "last_day", "hari terakhir bekerja", default=emp.contract_end_date, required=True)
            if last < emp.join_date:
                raise ContractError("Hari terakhir tidak boleh sebelum tanggal masuk.", "last_day")
            emp.end_date = last
            step.update(end=last)
            kind = ContractStep.Kind.ENDED
            msg = (f"Kontrak {emp.full_name} tidak diperpanjang; hari terakhir bekerja {R.day_text(last)}. "
                   "Berikutnya: Hak akhir karyawan (uang kompensasi).")
            out["next"] = {"final_pay": {"employee": str(emp.pk), "reason": "contract_end", "last_day": last.isoformat()}}

        elif action in ("probation_pass", "probation_fail"):
            _must_be_active(emp)
            if not emp.probation_end_date:
                raise ContractError(f"{emp.full_name} tidak punya tanggal masa percobaan.")
            if emp.probation_result:
                raise ContractError("Masa percobaan ini sudah diputuskan.")
            if action == "probation_pass":
                emp.probation_result = "passed"
                step.update(start=emp.probation_end_date)
                kind = ContractStep.Kind.PROBATION_PASSED
                msg = f"{emp.full_name} lolos masa percobaan."
            else:
                last = _date(data, "last_day", "hari terakhir bekerja", required=True)
                if last < emp.join_date:
                    raise ContractError("Hari terakhir tidak boleh sebelum tanggal masuk.", "last_day")
                emp.probation_result, emp.end_date = "failed", last
                step.update(end=last)
                kind = ContractStep.Kind.PROBATION_FAILED
                msg = f"{emp.full_name} tidak lolos masa percobaan; hari terakhir bekerja {R.day_text(last)}."
        else:
            raise ContractError("Pilihan tidak dikenal.")

        emp.save(update_fields=list(FIELDS) + ["updated_at"])
        after = _values(emp)
        changed_before = {k: v for k, v in before.items() if after[k] != v}
        changed_after = {k: after[k] for k in changed_before}
        ContractStep.objects.create(organization=org, employee=emp, kind=kind, start=step["start"], end=step["end"],
                                    note=note, before=changed_before, after=changed_after, by=actor,
                                    by_name=getattr(actor, "full_name", "") or "")
        record_audit(organization=org, actor=actor, action=f"employee.contract.{kind}", target=emp,
                     summary=msg, before=changed_before, after=changed_after, note=note)
        out.update(message=msg, employee=emp)
        return out


def _undo(org, emp, actor, today):
    step = emp.contract_steps.order_by("-created_at").first()
    if step is None:
        raise ContractError("Belum ada langkah yang bisa dibatalkan.")
    problem = _undo_problem(emp, step, today)
    if problem:
        raise ContractError(problem)
    for k, v in (step.before or {}).items():
        setattr(emp, k, date.fromisoformat(v) if (v and k.endswith("_date")) else (v if v is not None else
                                                                                     ("" if k == "probation_result" else None)))
    emp.save(update_fields=list(FIELDS) + ["updated_at"])
    msg = f"Dibatalkan: {step.get_kind_display().lower()} untuk {emp.full_name}."
    record_audit(organization=org, actor=actor, action="employee.contract.undo", target=emp, summary=msg,
                 before=step.after, after=step.before)
    step.delete()                                             # after the audit, which keeps the employee's id
    return {"message": msg, "warnings": [], "next": None, "employee": emp}
