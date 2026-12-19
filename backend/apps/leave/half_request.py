# =============================================================================
# === backend/apps/leave/half_request.py ===
# =============================================================================
"""
G33-3 (16 Des 2026) — a ½ hari cuti tahunan / izin tanpa upah asked on the phone.

The worker asks for one date, pagi or siang; his atasan (or HR) decides. It is its own record, HalfDayRequest, not a
LeaveRequest: every LeaveRequest is a whole day away for payroll, Absensi and Ringkasan, so a ½ day hidden in there
would be cut as a whole day by any screen that forgot about it.

What counts is, as before, only AttendanceDay.half_day_leave (G17-4, G23-3, G27-8). Approving writes it there;
nothing else reads an approved request for money. But unlike HR's own ½ day, the day itself stays "belum diputuskan",
because the approval usually comes BEFORE the day:
  * lembur in the taps later is still asked to HR, never dropped in silence;
  * nobody came at all = only the ½ day was approved: the other half is cut too (day_status, half_unchecked).

HR changes their mind about the day (panel hari, Catatan HR, Batalkan in "½ hari"): release() cancels the request.
"Kembalikan ke belum" and deleting an import bring the day back to what the atasan approved: approved_kind().
A request still waiting keeps ½ day of the cuti balance aside, like any waiting request (services.annual_used).
Everything is audited; nothing is deleted.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.attendance.models import AttendanceDay
from apps.core.audit import record_audit
from apps.employees.models import Employee

from . import half_day as H
from . import rules
from .models import HalfDayRequest, LeaveRequest, LeaveSettings
from .services import ACTIVE, LOCKED, LeaveError, annual_balance, count_days, half_day_left

S = HalfDayRequest.Status
KIND_OF = {rules.ANNUAL: H.PAID, rules.UNPAID: H.UNPAID}                 # the phone's kind -> half_day_leave
LEAVE_KIND = {v: k for k, v in KIND_OF.items()}
LABELS = {H.PAID: "½ hari cuti tahunan", H.UNPAID: "½ hari izin tanpa upah"}
PARTS = dict(HalfDayRequest.Part.choices)
WAITING = "Ada pengajuan ½ hari dari HP di tanggal itu yang menunggu persetujuan. Putuskan dulu di Cuti & Izin."


def label(x):
    return f"{LABELS[x.kind]} ({PARTS[x.part].lower()})"


# ── what the other screens ask ──

def waiting(employee, start, end):
    """The first ½ day still waiting between two dates, or None."""
    return (HalfDayRequest.objects.filter(employee=employee, status=S.PENDING, date__gte=start, date__lte=end)
            .order_by("date").first())


def approved_kind(day):
    """"paid" / "unpaid" when a ½ day from the phone stands approved for this day, else ""."""
    x = HalfDayRequest.objects.filter(employee_id=day.employee_id, date=day.date, status=S.APPROVED).first()
    return x.kind if x else ""


def release(employee, d, actor, note):
    """HR replaced or took back the ½ day itself: the approved request is cancelled with it."""
    for x in (HalfDayRequest.objects.select_for_update(of=("self",)).select_related("employee")
              .filter(employee=employee, date=d, status=S.APPROVED)):
        _finish(x, S.CANCELLED, actor, note, "dibatalkan")


# ── asking and deciding ──

def _locked(x_or_employee, d):
    from apps.attendance.team_dl import _is_locked
    return _is_locked(x_or_employee.organization, x_or_employee.pk, d, d)


def _problem(employee, kind, d, reason, day, *, deciding=None):
    """Why this ½ day can't be, with the rules HR's form uses. deciding: the waiting request itself; the ½ day it
    already keeps aside is free for it."""
    bal = annual_balance(employee, d)
    full = LeaveRequest.objects.filter(employee=employee, status__in=ACTIVE, start_date__lte=d, end_date__gte=d).first()
    why = H.problem(kind=kind, d=d, today=timezone.localdate(), joined=employee.join_date,
                    left_on=employee.end_date, working=count_days(employee, d, d) == 1,
                    full_leave=full.label.lower() if full else "",
                    half_already=bool(day is not None and day.half_day_leave), locked=_locked(employee, d),
                    overtime_open=False,                                    # the day stays undecided: lembur is asked later
                    annual_left=half_day_left(employee, d, deciding), entitled=bal["entitled"],                # G36-1
                    reason=reason, needs_opening=bal["needs_opening"])
    if why is None and day is not None and day.decision:
        why = "Hari itu sudah diputuskan HR. Hubungi HR."
    return why


def _snapshot(x):
    return {"status": x.status, "kind": x.kind, "part": x.part, "date": x.date.isoformat(), "note": x.decision_note}


def _finish(x, new, actor, note, word):
    before = _snapshot(x)
    x.status, x.decision_note = new, (note or "").strip()[:255]
    x.decided_by = actor if getattr(actor, "is_authenticated", False) else None
    x.decided_at = timezone.now()
    x.save(update_fields=["status", "decision_note", "decided_by", "decided_at", "updated_at"])
    record_audit(organization=x.organization, actor=actor, action=f"leave.half_{new}", target=x,
                 summary=f"{x.employee.full_name}: {label(x)} {x.date:%d-%m-%Y} {word}",
                 before=before, after=_snapshot(x), note=x.decision_note)


def ask(*, employee, kind, part, d, reason, actor):
    """The worker asks. -> HalfDayRequest, or LeaveError with the reason in his words."""
    reason, today = (reason or "").strip()[:500], timezone.localdate()
    if kind not in KIND_OF:
        raise LeaveError({"kind": "½ hari hanya untuk cuti tahunan atau izin tanpa upah."})
    if part not in PARTS:
        raise LeaveError({"half": "Pilih ½ hari pagi atau siang."})
    if d < today - timedelta(days=rules.WORKER_BACKDATE_DAYS):
        raise LeaveError({"start_date": f"Tanggal paling lama {rules.WORKER_BACKDATE_DAYS} hari yang lalu. "
                                        f"Hubungi HR untuk yang lebih lama."})
    late = rules.notice_problem(kind, d, today, LeaveSettings.for_org(employee.organization).notice_days)   # H-1...
    if late:
        raise LeaveError({"start_date": late})
    if len(reason) < 2:
        raise LeaveError({"reason": "Isi keterangannya, mis. antar orang tua."})
    with transaction.atomic():
        Employee.objects.select_for_update().filter(pk=employee.pk).first()      # two quick taps: one request
        if waiting(employee, d, d):
            raise LeaveError({"start_date": "Sudah ada pengajuan ½ hari di tanggal itu. Batalkan dulu kalau mau diganti."})
        day = AttendanceDay.objects.filter(employee=employee, date=d).first()
        why = _problem(employee, KIND_OF[kind], d, reason, day)
        if why:
            raise LeaveError({"start_date": why})
        x = HalfDayRequest.objects.create(organization=employee.organization, employee=employee, kind=KIND_OF[kind],
                                          part=part, date=d, reason=reason,
                                          requested_by=actor if getattr(actor, "is_authenticated", False) else None)
        record_audit(organization=x.organization, actor=actor, action="leave.half_ask", target=x,
                     summary=f"{employee.full_name}: {label(x)} {d:%d-%m-%Y} diajukan", after=_snapshot(x), note=reason)
    return x


def decide(x, *, action, actor, note=""):
    """approve | reject | cancel, by the atasan or HR; cancel also by the worker while it waits."""
    note = (note or "").strip()
    with transaction.atomic():
        employee = Employee.objects.select_for_update().get(pk=x.employee_id)
        x = HalfDayRequest.objects.select_for_update(of=("self",)).select_related("employee").get(pk=x.pk)
        done = LeaveError({"message": f"Pengajuan ini sudah {x.get_status_display().lower()}."})
        day = AttendanceDay.objects.select_for_update().filter(employee=employee, date=x.date).first()
        if action in ("approve", "reject"):
            if x.status != S.PENDING:
                raise done
            if action == "reject":
                if not note:
                    raise LeaveError({"note": "Tulis alasan penolakan."})
                _finish(x, S.REJECTED, actor, note, "ditolak")
                return x
            why = _problem(employee, x.kind, x.date, x.reason, day, deciding=x.pk)
            if why:
                raise LeaveError({"message": why})
            if day is None:
                day = AttendanceDay.objects.create(organization=x.organization, employee=employee, date=x.date,
                                                   shift=employee.default_shift)
            day.half_day_leave = x.kind
            day.decision_note = day.decision_note or (H.PREFIX + x.reason)[:1000]
            day.save(update_fields=["half_day_leave", "decision_note", "updated_at"])
            _finish(x, S.APPROVED, actor, note, "disetujui")
        elif action == "cancel":
            if x.status not in (S.PENDING, S.APPROVED):
                raise done
            if x.status == S.APPROVED:
                if _locked(employee, x.date):
                    raise LeaveError({"message": LOCKED})
                if day is not None and day.half_day_leave == x.kind:             # else HR already changed the day
                    day.half_day_leave = ""
                    if not day.decision and day.decision_note.startswith(H.PREFIX):
                        day.decision_note = ""
                    day.save(update_fields=["half_day_leave", "decision_note", "updated_at"])
            _finish(x, S.CANCELLED, actor, note, "dibatalkan")
        else:
            raise LeaveError({"action": "Aksi tidak dikenal."})
    return x


# ── the same row shape as a whole-day request, so the phone and Cuti & Izin show both in one list ──

def query():
    return HalfDayRequest.objects.select_related("employee", "employee__mandor", "decided_by")


def payloads(requests):
    requests = list(requests)
    approved = [x for x in requests if x.status == S.APPROVED]
    days = {}
    if approved:
        days = {(e, d): k for e, d, k in AttendanceDay.objects.filter(
            employee_id__in={x.employee_id for x in approved}, date__in={x.date for x in approved})
            .values_list("employee_id", "date", "half_day_leave")}
    return [_payload(x, days.get((x.employee_id, x.date), "")) for x in requests]


def payload(x):
    return payloads([x])[0]


def _payload(x, on_day):
    e, changed = x.employee, x.status == S.APPROVED and on_day != x.kind          # HR decided the day otherwise
    return {
        "id": str(x.pk), "employee": {"id": str(e.pk), "employee_no": e.employee_no, "full_name": e.full_name},
        "kind": LEAVE_KIND[x.kind], "kind_label": LABELS[x.kind], "special_reason": "", "label": label(x),
        "paid": x.kind == H.PAID, "half": x.part,
        "start_date": x.date.isoformat(), "end_date": x.date.isoformat(), "days": 0.5, "reason": x.reason,
        "has_attachment": False, "sick_note_missing": False, "calendar_days": False, "notes": [],
        "status": x.status, "status_label": "Diubah HR" if changed else x.get_status_display(),
        "waiting_hr": False, "supervisor_ok_by": None, "supervisor_ok_at": None, "mc": "", "mc_label": "",
        "source": "phone", "source_label": "Dari HP karyawan",
        "approver": e.mandor.full_name if e.mandor else None, "requested_at": x.created_at.isoformat(),
        "decided_by": x.decided_by.full_name if x.decided_by else None,
        "decided_at": x.decided_at.isoformat() if x.decided_at else None, "decision_note": x.decision_note,
    }


def merged(whole, half, *, oldest_first=False):
    """Two lists of rows in one, by date (then by when they were asked)."""
    return sorted([*whole, *half], key=lambda r: (r["start_date"], r["requested_at"]), reverse=not oldest_first)
