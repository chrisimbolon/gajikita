"""
G50 (31 Des 2026) — two companies in one SeeGaji: nobody ever reads or changes anything of the other company.

"PT Alfa Contoh" and "PT Zulu Contoh" are made exactly alike: the same employee numbers, finger IDs, shift names, tarif
codes and dates (the hard case), but every name, note and wage of Zulu carries ZULU's marks. Then Alfa's own logins
(Pemilik, Staf HR, atasan and worker on the phone) knock on EVERY address of the API, with every method it has:

  own      Alfa's address, Alfa's data   -> it works (so the request is a real one), and Zulu is untouched and unseen
  foreign  Zulu's id in the address      -> refused, exactly like an id that does not exist
  mixed    Alfa's address, Zulu's ids in the data (an employee, a shift, a payroll line ...)  -> the same

After every request: (1) nothing stored for Zulu changed, (2) nothing of Zulu is in the answer (Excel too), (3) nothing
stored for Alfa points at anything of Zulu, in any column, link table or JSON.

A NEW ADDRESS MUST BE ADDED TO `CASES` (or to NO_COMPANY with the reason): test_every_address_is_here fails until it is.
"""
import io
import json
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from unittest import mock
from zoneinfo import ZoneInfo

from django.apps import apps
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import override_settings
from django.urls import get_resolver, reverse
from django.urls.resolvers import URLPattern
from rest_framework.test import APIClient, APITestCase

from apps.attendance.models import (AttendanceDay, AttendanceExemption, AttendanceSettings, ClockEvent, CompanyEvent, DayNote,
                                    DutyRequest, EmployeeMachineId, FingerprintMachine, ForgotTapRequest, LatePermitRequest,
                                    MealDecision, OvertimeOrder, OvertimeOrderPerson)
from apps.authentication.models import CustomUser
from apps.core.audit import record_audit
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.leave.models import AnnualLeaveOpening, AnnualLeaveRule, HalfDayRequest, LeaveRequest
from apps.organizations.models import AccessRole, Organization, OrganizationMembership
from apps.payroll import piece_rates as P
from apps.payroll.models import (EmployeeLoan, FinalPay, FuelFill, KasbonRequest, LoanBookUpload, PayRun, PayRunItem,
                                 PayrollSettings, Pph21Opening, ProductionDayFix, ProductionEntry, ProductionUpload)
from apps.payroll.payrun import calculate_run, lock_run
from apps.sites.models import Shift, Site, SiteLocation

WIB = ZoneInfo("Asia/Jakarta")
NOW = datetime(2026, 12, 29, 10, tzinfo=WIB)                                                      # a Tuesday
TODAY, YESTERDAY = date(2026, 12, 29), date(2026, 12, 28)
ZULU = ("zulu", "7654321", "7.654.321")                                       # Zulu's marks: never in an answer to Alfa
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _png():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), "#013D5A").save(buf, "PNG")
    return buf.getvalue()


PNG = _png()


class Everything:
    """A stand-in for a company none of whose ids exist."""
    def __getattr__(self, name):
        return Ghost()


class Ghost:
    def __init__(self):
        self.pk = uuid.uuid4()


class Company:
    """One company with something of everything."""
    def __init__(self, mark, wage, phone):
        self.mark = mark
        x = lambda model, **k: model.objects.create(organization=self.org, **k)
        self.org = Organization.objects.create(name=f"PT {mark} Contoh")
        user = lambda key, name: CustomUser.objects.create_user(email=f"{key}@{mark.lower()}.id", password="Pass-12345!", full_name=name)
        self.owner, self.staff_user, self.other_user = (user("owner", f"Owner {mark}"), user("staff", f"Staf {mark}"),
                                                        user("hr", f"Hr {mark}"))
        self.owner_client = APIClient()
        self.owner_client.force_authenticate(self.owner)
        self.site = x(Site, name=f"Plant {mark}")
        x(SiteLocation, site=self.site, latitude=D("1.05"), longitude=D("104.4"))
        self.shift = x(Shift, name="Pagi", start_time=time(8), end_time=time(17), working_days="123456")
        self.machine = x(FingerprintMachine, name=f"Mesin {mark}", dept_labels="Kantor", site=self.site)
        self.spare = x(FingerprintMachine, name=f"Mesin cadangan {mark}")
        AttendanceSettings.objects.update_or_create(organization=self.org, defaults={"main_machine_site": self.site})
        emp = lambda no, name, **k: x(Employee, employee_no=no, full_name=f"{name} {mark}", **{
            "fingerprint_id": no[-1], "join_date": date(2025, 1, 6), "default_shift": self.shift, "default_site": self.site, "base_rate": D(wage),
            "position": f"Jabatan {mark}", "bank_account_no": wage, "bank_name": f"Bank {mark}", "email": f"{name.lower()}@{mark.lower()}.id",
            "phone": f"{phone}{no[-1]}", "contract_end_date": date(2027, 1, 10), "employment_type": "pkwt", **k})
        self.boss = emp("K-1", "Bos", user=None)
        self.budi = emp("K-2", "Budi", mandor=self.boss)
        self.supir = emp("K-3", "Supir", pay_type="piece", base_rate=0, default_shift=None)
        self.staff = emp("K-4", "Staf")
        self.bare = emp("K-5", "Polos", fingerprint_id="")
        self.eka = emp("K-6", "Eka", mandor=self.boss)
        for e in (self.boss, self.budi, self.supir, self.eka):
            enable_login(e, e.phone)
            Employee.objects.filter(pk=e.pk).update(must_change_pin=False)
            e.refresh_from_db()
        self.budi.sites.add(self.site)
        x(EmployeeMachineId, employee=self.budi, machine=self.machine, fingerprint_id="2")
        self.role = x(AccessRole, name=f"Peran {mark}", template="staf_absensi", levels={})
        member = lambda u, role, **k: OrganizationMembership.objects.create(organization=self.org, user=u, role=role, **k)
        member(self.owner, "owner")
        self.staff_member = member(self.staff_user, "staff", employee=self.staff)
        self.member = member(self.other_user, "hr")
        self._payroll(x, wage)
        self._attendance(x)
        self._leave(x)
        record_audit(organization=self.org, actor=self.owner, action="employee.update", target=self.budi,
                     summary=f"Catatan riwayat {mark}")

    def _payroll(self, x, wage):
        ids = [str(self.supir.pk)]
        boss = [str(self.boss.pk)]
        self.cfg = PayrollSettings.for_org(self.org)
        PayrollSettings.objects.filter(pk=self.cfg.pk).update(
            meal_rule="late_out", meal_allowance=D("15000"), overtime_mode="flat", flat_overtime_hour=D("12500"),
            phone_slips={"enabled": True}, kasbon_requests={"enabled": True, "approver": "atasan_hr", "installment": True},
            report_views=[{"id": f"view{self.mark}", "name": f"Laporan {self.mark}", "columns": [{"key": "name"}]}],
            piece_rates=[{"label": "Jam alat", "unit": "jam", "rate": "35000", "source": "produksi", "eligible": ids, "operators": boss},
                         {"label": "Jam proyek", "unit": "jam", "rate": "30000", "source": "produksi", "eligible": ids, "operators": boss},
                         {"label": "Hari truk", "unit": "hari", "rate": "150000", "source": "produksi", "eligible": ids,
                          "per_day": {"unit": "trip", "full_from": "2", "short": "half"}},
                         {"label": "Bagi hasil", "unit": "trip", "source": "bagi_hasil", "eligible": ids, "share": "25",
                          "fuel_price": "10000", "routes": [{"name": f"Rute {self.mark}", "fare": "400000", "liters": "10"}]}])
        self.cfg.refresh_from_db()
        self.code = {r.label: r for r in P.parse_rates(self.cfg.piece_rates)}
        self.route = self.code["Bagi hasil"].routes[0].code
        entry = lambda label, d, **k: x(ProductionEntry, employee=self.supir, code=self.code[label].code, date=d, quantity=D("8"),
                                        unit=self.code[label].entry_unit, tool=f"Alat {self.mark}", **k)
        self.entry = entry("Jam alat", YESTERDAY)
        entry("Hari truk", date(2026, 12, 11))
        self.fix = x(ProductionDayFix, employee=self.supir, code=self.code["Jam alat"].code, date=date(2026, 12, 10), value=D("7"), reason=self.mark)
        self.fuel = x(FuelFill, employee=self.supir, code=self.code["Bagi hasil"].code, date=YESTERDAY, liters=D("10"), price=D("10000"))
        self.upload = x(ProductionUpload, source="table", period_start=date(2026, 12, 26), period_end=date(2027, 1, 25), uploaded_by=self.owner)
        self.loan = x(EmployeeLoan, employee=self.budi, amount=D(wage), installment=D("100000"), start_month=date(2026, 12, 1), note=self.mark)
        self.book = x(LoanBookUpload, file_name=f"Buku {self.mark}.xlsx", checksum="0" * 64, kind="template", start_month=date(2026, 12, 1),
                      uploaded_by=self.owner)
        x(Pph21Opening, employee=self.budi, year=2026, months=9, bruto=D(wage), note=self.mark)
        kasbon = lambda e, status, **k: x(KasbonRequest, employee=e, kind="kasbon", amount=D("500000"), reason=self.mark, status=status, **k)
        self.kasbon_boss, self.kasbon_hr = kasbon(self.budi, "atasan"), kasbon(self.boss, "hr")
        self.kasbon_ok = kasbon(self.supir, "approved", approved_amount=D("500000"))
        run = lambda name, a, b, pay: x(PayRun, name=f"Payroll {name} {self.mark}", period_start=a, period_end=b, pay_date=pay)
        self.old = run("November", date(2026, 10, 26), date(2026, 11, 25), date(2026, 12, 5))
        self.run = run("Desember", date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 5))

    def finish_payroll(self):
        """After the attendance: November locked (slips on the phone), December a draft with one item."""
        calculate_run(self.old)
        lock_run(self.old, self.owner)
        calculate_run(self.run)
        self.line = self.run.lines.get(employee=self.budi)
        self.item = PayRunItem.objects.create(organization=self.org, line=self.line, kind="earning", code="insentif", label=f"Insentif {self.mark}",
                                              amount=D("35000"))
        ask = lambda name, body: self.owner_client.post(reverse(name), body, format="json")
        r = ask("hr-att-review-bulk", {"action": "pay_overtime", "ids": [s(self.batch_day)], "overtime": {s(self.batch_day): 60}, "note": ""})
        self.batch = r.data["batch"]                                             # something to undo
        ask("hr-note-decisions-apply", {"month": "2026-12", "group": "forgive", "items": [
            {"employee": s(self.budi), "date": "2026-12-02", "choice": ""}]})
        ask("hr-att-saran-apply", {"employee": s(self.budi), "month": "2026-12", "id": "s2:2026-12-16", "clock_out": "19:00"})
        self.saran = AuditEntry.objects.get(organization=self.org, action="attendance.suggestion_apply")
        self.final = FinalPay.objects.create(organization=self.org, employee=self.bare, end_date=date(2026, 12, 20), reason="resign")

    def _attendance(self, x):
        def day(e, d, out=time(20, 5), machine=None, **k):
            row = x(AttendanceDay, employee=e, date=d, shift=self.shift, **k)
            for kind, at in (("in", time(7, 50)), ("out", out)):
                if at:
                    when = datetime.combine(d, at, WIB)
                    x(ClockEvent, employee=e, day=row, kind=kind, source="fingerprint", occurred_at=when, received_at=when, site=self.site,
                      machine=machine)
            return row
        for n in (1, 2, 3, 4):
            day(self.budi, date(2026, 12, n))
        day(self.budi, date(2026, 12, 5), machine=self.machine)
        self.day = day(self.budi, YESTERDAY)
        self.boss_day = day(self.boss, YESTERDAY, out=None)
        self.tap = self.day.events.filter(kind="in").first()
        self.tap.selfie.save("selfie.png", ContentFile(PNG + self.mark.encode()), save=True)
        for n in (2, 3):
            x(DayNote, employee=self.budi, date=date(2026, 12, n), text=f"Mati lampu {self.mark}")
        for n in (15, 16):                                                       # lembur approved, no clock-out: a Saran
            day(self.budi, date(2026, 12, n), out=None, decision="approved", overtime_approved_minutes=120)
        self.batch_day = day(self.budi, date(2026, 12, 17))
        self.half_day = day(self.budi, date(2026, 12, 18), out=time(12), half_day_leave="unpaid")
        x(MealDecision, employee=self.budi, date=date(2026, 12, 2), count=1, note=self.mark)
        self.exempt = x(AttendanceExemption, employee=self.bare, start=date(2026, 12, 1), end=date(2026, 12, 2), reason=self.mark)
        self.event = x(CompanyEvent, start=date(2026, 12, 9), end=date(2026, 12, 9), kind="gangguan", reason=f"Listrik {self.mark}", everyone=False)
        self.event.employees.add(self.budi)
        self.event.sites.add(self.site)
        order = lambda n, d, **k: x(OvertimeOrder, number=n, start_date=d, end_date=d, work=f"Cor {self.mark}", site=self.site, **k)
        person = lambda o, e, **k: x(OvertimeOrderPerson, order=o, employee=e, **k)
        self.spl = order(1, date(2026, 12, 3), attachment=SimpleUploadedFile("spl.png", PNG + self.mark.encode()))
        person(self.spl, self.budi)
        self.order = order(2, YESTERDAY, source="phone", issued_by=self.boss, created_by=self.boss.user)
        self.asked = person(self.order, self.budi, consent="pending")
        plan = lambda n, d: order(n, d, source="phone", kind="plan", issued_by=self.boss, created_by=self.boss.user,
                                  planned_start=time(17), planned_end=time(21))
        self.plan, self.plan_joined, self.plan_ready = plan(3, date(2026, 12, 30)), plan(4, date(2026, 12, 31)), plan(5, date(2027, 1, 2))
        person(self.plan_joined, self.budi, approval="pending")
        person(self.plan_ready, self.budi, approval="approved")
        duty = lambda d, **k: x(DutyRequest, employee=self.budi, start=d, end=d, task=f"Tugas {self.mark}", **k)
        by = {"status": "approved", "decided_by": self.boss.user, "decided_at": NOW}
        self.duty, self.duty_ok = duty(date(2026, 12, 30)), duty(date(2027, 1, 13), **by)
        forgot = lambda d, **k: x(ForgotTapRequest, employee=self.budi, date=d, kind="out", time=time(17), reason=self.mark,
                                  occurred_at=datetime.combine(d, time(17), WIB), **k)
        self.forgot, self.forgot_ok = forgot(date(2026, 12, 26)), forgot(YESTERDAY, **by)
        x(AttendanceDay, employee=self.budi, date=date(2026, 12, 26), shift=self.shift)
        permit = lambda d, **k: x(LatePermitRequest, employee=self.budi, date=d, until=time(9), reason=self.mark, **k)
        self.permit, self.permit_ok = permit(date(2026, 12, 30)), permit(date(2027, 1, 14), **by)
        day(self.eka, YESTERDAY, out=None)

    def _leave(self, x):
        leave = lambda e, d, **k: x(LeaveRequest, employee=e, kind="unpaid", start_date=d, end_date=d, days=1, reason=f"Alasan {self.mark}", **k)
        self.leave = leave(self.budi, date(2027, 1, 7), requested_by=self.budi.user)
        self.leave_hr = leave(self.boss, date(2027, 1, 8))
        self.leave_hr.attachment.save("surat.png", ContentFile(PNG + self.mark.encode()), save=True)
        self.half = x(HalfDayRequest, employee=self.budi, kind="unpaid", part="am", date=date(2027, 1, 6), reason=self.mark)
        x(AnnualLeaveRule, start=date(2026, 3, 1), monthly=True)
        x(AnnualLeaveRule, start=date(2027, 1, 1), monthly=True, carry_months=6)
        x(AnnualLeaveOpening, employee=self.budi, starts_on=date(2026, 3, 1), jar_year=2026, days=D("5"))


# ── what is stored for one company ──────────────────────────────────────────────────────────────────────────────
def _company_path(model, seen=()):
    """How a row finds its company: "organization", or through a parent ("line__run__organization")."""
    fields = {f.name: f for f in model._meta.fields if f.is_relation}
    if "organization" in fields:
        return "organization"
    for name, f in fields.items():
        if f.related_model in seen or f.related_model is CustomUser:
            continue
        deeper = _company_path(f.related_model, seen + (model,))
        if deeper:
            return f"{name}__{deeper}"
    return None


def stored_models():
    out = []
    for m in apps.get_models(include_auto_created=True):
        if m.__module__.startswith("apps.") and m not in (Organization, CustomUser) and not m.__name__.startswith("CustomUser_"):
            out.append((m, _company_path(m)))
    return out


def dump(org):
    """Every row stored for this company, its users and itself, as text: {(model, id): "column=value ..."}."""
    rows = {}
    for m, path in stored_models():
        if path:
            for r in m.objects.filter(**{path: org}).order_by().values():
                rows[(m.__name__, str(r["id"]))] = repr(sorted(r.items(), key=lambda kv: kv[0]))
    for r in CustomUser.objects.filter(pk__in=user_ids(org)).values():
        rows[("CustomUser", str(r["id"]))] = repr(sorted(r.items()))
    rows[("Organization", str(org.pk))] = repr(sorted(Organization.objects.filter(pk=org.pk).values()[0].items()))
    return rows


def user_ids(org):
    return (set(OrganizationMembership.objects.filter(organization=org).values_list("user_id", flat=True))
            | set(Employee.objects.filter(organization=org, user__isnull=False).values_list("user_id", flat=True)))


# ── the requests ────────────────────────────────────────────────────────────────────────────────────────────────
def png():
    return SimpleUploadedFile("a.png", PNG, content_type="image/png")


def period(label="2026-12"):
    return lambda b: {"month": label}


CASES = []


def case(name, method, who="owner", url=None, body=None, query=None, fmt="json", preview=False):
    """url(u) -> the address's ids; body(b) / query(b) -> what is sent. preview: asked once with commit=0 first, the
    checksum of that answer is needed to save."""
    CASES.append(dict(name=name, method=method, who=who, url=url, body=body, query=query, fmt=fmt, preview=preview))


pk = lambda attr: (lambda u: {"pk": getattr(u, attr).pk})
s = lambda x: str(x.pk)
HR = "hr-payroll-"

# reading: lists and pages without an id
for n in ("hr-phone-home", "hr-employees", "hr-production", "hr-production-bulk", "hr-production-bulk-template", "hr-production-bulk-uploads",
          "hr-contracts", "hr-contract-settings", "hr-attendance-settings", "hr-employee-template", "hr-fp-machines", "hr-events", "hr-holidays",
          "hr-holidays-missing", "hr-spl", "hr-note-decisions", "hr-att-rekap", "hr-att-review-period", "hr-att-checklist", "hr-att-log",
          "hr-att-hr-notes-template", "hr-att-rekap-export", "hr-sites", "hr-shifts", "hr-att-review", "hr-overtime", "hr-history", "hr-summary",
          "hr-summary-period",
          "hr-leave-waiting", "hr-leave-settings", "hr-leave-annual", "hr-leave-annual-balances", "hr-leave-half-day", HR + "settings",
          HR + "law-check", HR + "pph21-opening", HR + "loans", HR + "loan-book-template", HR + "loan-book-uploads", HR + "kasbon",
          HR + "kasbon-export", HR + "kasbon-export-periods", HR + "machine-gap", HR + "runs", "organization-mine", "organization-members",
          "organization-access", "auth-me", "auth-email"):
    case(n, "get", query=period())
case("hr-leave", "get", query=lambda b: {"status": "all"})
case("hr-att-daily", "get", query=lambda b: {"date": YESTERDAY.isoformat()})
case(HR + "loans", "get", query=lambda b: {"show": "all"})
case("hr-leave-annual-balances", "get", query=lambda b: {"download": "xlsx"})
for n in ("worker-production", "worker-overtime", "worker-forgot", "worker-late-permit", "worker-kasbon", "worker-slips", "worker-leave",
          "attendance-today"):
    case(n, "get", who="budi")
    case(n, "get", who="boss")
case("worker-my-days", "get", who="budi", query=period("2027-01"))
case("worker-leave-preview", "get", who="budi", query=lambda b: {"start": "2027-01-11", "end": "2027-01-12"})
case("worker-forgot-check", "get", who="budi", query=lambda b: {"date": "2026-12-26", "kind": "out", "time": "17:00"})

# reading: one person / one row
for n in ("hr-employee", "hr-employee-machine-ids", "hr-employee-exemptions"):
    case(n, "get", url=pk("budi"))
for n in ("hr-leave-annual-ledger", "hr-leave-balance"):
    case(n, "get", url=lambda u: {"employee_id": u.budi.pk})
for n, d in (("hr-att-ringkasan", {"month": "2026-12"}), ("hr-att-day-resolve", {"date": "2026-12-03"}), ("hr-att-meals", {"date": "2026-12-02"}),
             (HR + "final-pay", {})):
    case(n, "get", query=lambda b, d=d: {"employee": s(b.budi), **d})
case("hr-production-person", "get", query=lambda b: {"employee": s(b.supir), "month": "2027-01"})
case("hr-production-person", "get", query=lambda b: {"employee": s(b.supir), "month": "2027-01", "download": "xlsx"})
case("hr-leave-preview", "get", query=lambda b: {"employee": s(b.budi), "start": "2027-01-11", "end": "2027-01-12"})
case("hr-history", "get", query=lambda b: {"actor": s(b.owner)})
case("hr-site", "get", url=pk("site"))
case("hr-att-day", "get", url=pk("day"))
case("hr-att-selfie", "get", url=pk("tap"))
case("hr-spl-attachment", "get", url=pk("spl"))
case("hr-leave-attachment", "get", url=pk("leave_hr"))
case("worker-slip", "get", who="budi", url=pk("old"))
for n in ("run", "item-grid", "daftar-gaji-data", "daftar-gaji", "bpjs-pph21-data", "bpjs-pph21", "slips", "phone-slips"):
    case(HR + n, "get", url=pk("run"))
case(HR + "transfers", "get", url=pk("old"))
case(HR + "slips", "get", url=pk("run"), query=lambda b: {"line": s(b.line)})
case(HR + "line", "get", url=lambda u: {"pk": u.run.pk, "line_id": u.line.pk})
case(HR + "report-views", "get", query=lambda b: {"run": s(b.run)})

# the company itself, its people and roles
case("organization-mine", "patch", body=lambda b: {"address": "Jl. Baru 1"})
case("organization-logo", "delete")
case("organization-logo", "post", body=lambda b: {"logo": png()}, fmt="multipart")
case("organization-members", "post", body=lambda b: {"email": "baru@contoh.id", "full_name": "Baru", "role": "staff", "employee": s(b.bare)})
case("organization-member", "patch", url=pk("member"), body=lambda b: {"action": "deactivate"})
case("organization-member", "patch", url=pk("member"), body=lambda b: {"action": "reset_password"})
case("organization-member", "patch", url=pk("staff_member"), body=lambda b: {"action": "set_access_role", "access_role": s(b.role)})
case("organization-member", "patch", url=pk("staff_member"), body=lambda b: {"action": "set_employee", "employee": s(b.bare)})
case("organization-access-roles", "post", body=lambda b: {"template": "staf_absensi", "name": "Peran baru"})
case("organization-access-role", "patch", url=lambda u: {"key": s(u.role)}, body=lambda b: {"name": "Nama lain"})
case("organization-access-role", "delete", url=lambda u: {"key": s(u.role)})

# karyawan, lokasi, shift, mesin
case("hr-employees", "post", body=lambda b: {"employee_no": "K-9", "full_name": "Baru", "join_date": "2026-12-01", "default_site": s(b.site),
                                              "sites": [s(b.site)], "default_shift": s(b.shift), "mandor": s(b.boss)})
case("hr-employee", "patch", url=pk("bare"), body=lambda b: {"position": "Mekanik", "base_rate": "4100000"})
for field, attr in (("mandor", "boss"), ("default_shift", "shift"), ("default_site", "site")):
    case("hr-employee", "patch", url=pk("bare"), body=lambda b, f=field, a=attr: {f: s(getattr(b, a))})
case("hr-employee", "patch", url=pk("bare"), body=lambda b: {"sites": [s(b.site)]})
case("hr-employee-login", "post", url=pk("bare"), body=lambda b: {"phone": "081299990001"})
case("hr-employee-pin-email", "post", url=pk("budi"), body=lambda b: {})
case("hr-employees-bulk-atasan", "post", body=lambda b: {"ids": [s(b.bare)], "atasan": s(b.boss)})
case("hr-employees-bulk-phone", "post", body=lambda b: {"ids": [s(b.bare)]})
case("hr-employee-machine-ids", "put", url=pk("bare"), body=lambda b: {"machine_ids": [{"machine": s(b.machine), "fingerprint_id": "77"}]})
case("hr-employee-exemptions", "post", url=pk("budi"), body=lambda b: {"start": "2026-12-21", "end": "2026-12-22", "reason": "Kerja di luar"})
case("hr-exemption-detail", "patch", url=pk("exempt"), body=lambda b: {"end": "2026-12-03"})
case("hr-exemption-detail", "delete", url=pk("exempt"))
case("hr-contract-settings", "put", body=lambda b: {"rules": {"enabled": True, "at": "7:00"}})
case("hr-contract-decide", "post", url=pk("budi"), body=lambda b: {"action": "extend", "end": "2028-01-10", "note": "PKWT"})
case("hr-attendance-settings", "patch", body=lambda b: {"phone_clock": False})
case("hr-sites", "post", body=lambda b: {"name": "Lokasi baru", "latitude": 1.05, "longitude": 104.4, "radius_m": 100})
case("hr-site", "patch", url=pk("site"), body=lambda b: {"name": "Plant lain"})
case("hr-site-pin", "post", url=pk("site"), body=lambda b: {"latitude": 1.06, "longitude": 104.4, "radius_m": 200})
case("hr-shifts", "post", body=lambda b: {"name": "Malam", "start_time": "22:00", "end_time": "06:00", "working_days": "123456"})
case("hr-shift", "patch", url=pk("shift"), body=lambda b: {"grace_minutes": 5})
case("hr-fp-machines", "post", body=lambda b: {"name": "Mesin baru", "dept_labels": "Gudang", "site": s(b.site)})
case("hr-fp-machine-main", "patch", body=lambda b: {"site": s(b.site)})
case("hr-fp-machine-fill-site", "post", body=lambda b: {"machine": s(b.machine), "commit": True})
case("hr-fp-machine-fill-site", "post", body=lambda b: {"machine": "main", "commit": True})
case("hr-fp-machine", "patch", url=pk("machine"), body=lambda b: {"name": "Mesin lain", "site": s(b.site)})
case("hr-fp-machine", "delete", url=pk("spare"))

# absensi
case("hr-events", "post", body=lambda b: {"start": "2026-12-14", "end": "2026-12-14", "kind": "gangguan", "reason": "Mati lampu", "everyone": False,
                                           "employee_ids": [s(b.budi)], "site_ids": [s(b.site)]})
case("hr-event", "patch", url=pk("event"), body=lambda b: {"everyone": False, "employee_ids": [s(b.boss)], "site_ids": [s(b.site)]})
case("hr-event", "delete", url=pk("event"))
case("hr-holidays", "post", body=lambda b: {"answers": {"2026-12-25": {"choice": "libur", "who": {"everyone": False, "site_ids": [s(b.site)]}}}})
SPL = lambda b: {"start_date": "2026-12-04", "work": "Cor lantai", "site": s(b.site), "employee_ids": [s(b.budi)], "consent": "yes"}
case("hr-spl", "post", body=SPL)
case("hr-spl-detail", "patch", url=pk("spl"), body=SPL)
case("hr-spl-cancel", "post", url=pk("spl"), body=lambda b: {"note": "salah"})
case("hr-att-decide", "post", url=pk("day"), body=lambda b: {"action": "approve", "note": "ok"})
case("hr-att-fix", "post", body=lambda b: {"employee": s(b.boss), "date": YESTERDAY.isoformat(), "clock_out": "17:00", "reason": "lupa"})
case("hr-att-review-bulk", "post", body=lambda b: {"action": "pay_overtime", "ids": [s(b.day)], "overtime": {s(b.day): 120}, "note": ""})
case("hr-att-review-undo", "post", body=lambda b: {"batch": getattr(b, "batch") if isinstance(b, Company) else uuid.uuid4().hex})
case("hr-att-day-resolve", "post", body=lambda b: {"employee": s(b.budi), "date": "2026-12-07", "choice": "leave", "reason": "Buku",
                                                    "leave_kind": "unpaid", "leave_length": "full"})
case("hr-att-meals", "post", body=lambda b: {"date": "2026-12-03", "employees": [s(b.budi)], "mode": "none", "paid_by": "customer"})
case("hr-note-decisions-apply", "post", body=lambda b: {"month": "2026-12", "group": "forgive", "items": [
    {"employee": s(b.budi), "date": "2026-12-03", "choice": ""}]})
case("hr-note-decisions-undo", "post", body=lambda b: {"month": "2026-12", "group": "forgive", "employee": s(b.budi), "date": "2026-12-02"})
case("hr-fingerprint-link", "post", body=lambda b: {"links": [{"machine": s(b.machine), "fingerprint_id": "88", "employee": s(b.bare)}]})
case("hr-fingerprint-link", "post", body=lambda b: {"links": [{"machine": "main", "fingerprint_id": "99", "employee": s(b.bare)}]})
case("hr-att-checklist-dismiss", "post", body=lambda b: {"employee": s(b.budi)})
case("hr-att-checklist-dismiss", "post", body=lambda b: {"conflict": {"employee": s(b.budi), "date": "2026-12-03", "kind": "taps_on_leave"}})
for n in ("preview", "apply", "dismiss"):
    case(f"hr-att-saran-{n}", "post", body=lambda b: {"employee": s(b.budi), "month": "2026-12", "id": "s2:2026-12-15", "clock_out": "20:30"})
case("hr-att-saran-undo", "post", body=lambda b: {"employee": s(b.budi), "month": "2026-12", "audit": s(b.saran)})
case("hr-fingerprint-delete", "post", body=lambda b: {"start": "2026-12-01", "end": "2026-12-04", "commit": True, "reason": "Salah file"})
case("hr-fingerprint-delete", "post", body=lambda b: {"start": "2026-12-01", "end": "2026-12-05", "machine": s(b.machine), "commit": True, "reason": "Salah file"})
case("hr-day-notes-delete", "post", body=lambda b: {"start": "2026-12-01", "end": "2026-12-04", "commit": True, "reason": "Salah file"})
DAT = b"     2\t2026-12-10 07:55:00\t1\t0\t1\t0\n     2\t2026-12-10 17:01:00\t1\t1\t1\t0\n"
upload = lambda b, name, data, **k: {"file": SimpleUploadedFile(name, data), "commit": "1", **k}
case("hr-fingerprint-import", "post", body=lambda b: upload(b, "a.dat", DAT), fmt="multipart")
case("hr-fingerprint-import", "post", body=lambda b: upload(b, "a.dat", DAT, machine=s(b.machine)), fmt="multipart")
FILES = {}


def excel(kind):
    """Real files, the way HR makes them, for No. Karyawan / finger ID / name that exist in BOTH companies."""
    if kind in FILES:
        return FILES[kind]
    from openpyxl import load_workbook
    from apps.attendance import hr_notes_template
    from apps.attendance.tests import test_day_notes, test_g17_8
    from apps.employees.tests import test_employee_import as people
    from apps.payroll.tests import test_g40_1 as loans
    if kind == "notes":
        rows = [("2", "Budi", "Plant", "2026-10-12", "Mati lampu", "")]
        FILES[kind] = test_day_notes.workbook(test_day_notes.grid_sheet(), test_day_notes.esr_sheet(rows))
    elif kind == "overtime":
        d = date(2026, 10, 1)
        FILES[kind] = test_g17_8.xlsx(test_g17_8.grid([("2", "Budi", "Plant", {d: "07:5020:05"}, {d: 3}, 3)]))
    elif kind == "people":
        FILES[kind] = people.template_with([people.row("K-2", "Budi Contoh"), people.row("K-77", "Baru Contoh")])
    elif kind == "loans":
        FILES[kind] = loans.dkcb("January 2027", [("Budi Alfa", 2200000, 0, 0, 300000, "")])
    elif kind == "hr-notes":
        wb = load_workbook(io.BytesIO(FILES["hr-notes-template"]))
        for col, v in ((1, "08-12-2026"), (2, "K-2"), (4, "Tugas luar"), (8, "Antar dokumen")):
            wb[hr_notes_template.SHEET].cell(row=3, column=col, value=v)
        buf = io.BytesIO()
        wb.save(buf)
        FILES[kind] = buf.getvalue()
    return FILES[kind]


case("hr-day-notes-import", "post", body=lambda b: upload(b, "a.xlsx", excel("notes"), machine="auto", confirm_names="1"), fmt="multipart")
case("hr-day-notes-import", "post", body=lambda b: upload(b, "a.xlsx", excel("notes"), machine=s(b.machine), confirm_names="1"), fmt="multipart")
case("hr-att-overtime-import", "post", body=lambda b: upload(b, "a.xlsx", excel("overtime"), confirm_names="1"), fmt="multipart")
case("hr-employee-import", "post", body=lambda b: upload(b, "a.xlsx", excel("people")), fmt="multipart")
case("hr-att-hr-notes-import", "post", body=lambda b: upload(b, "a.xlsx", excel("hr-notes")), fmt="multipart", preview=True)
case(HR + "loan-book", "post", body=lambda b: upload(b, "Pinjaman.xlsx", excel("loans"), options="{}"), fmt="multipart", preview=True)

# cuti
case("hr-leave", "post", body=lambda b: {"employee": s(b.budi), "kind": "unpaid", "start_date": "2027-01-18", "end_date": "2027-01-18", "reason": "Form"},
     fmt="multipart")
case("hr-leave-decide", "post", url=pk("leave_hr"), body=lambda b: {"action": "reject", "note": "Padat"})
case("hr-leave-settings", "patch", body=lambda b: {"menstrual_leave": False})
case("hr-leave-annual-rule", "post", body=lambda b: {"start": "2027-01-01", "monthly": True, "credit": "period", "carry_months": 6, "opening": "zero",
                                                      "newcomer": "monthly"})
case("hr-leave-annual-rule-cancel", "post", body=lambda b: {})
case("hr-leave-annual-opening", "post", body=lambda b: {"rows": [{"employee": s(b.budi), "days": {"2026": 2}}]})
case("hr-leave-half-day", "post", body=lambda b: {"employee": s(b.budi), "date": "2026-12-07", "kind": "unpaid", "reason": "Antar"})
case("hr-leave-half-day-cancel", "post", url=pk("half_day"), body=lambda b: {})

# produksi
code = lambda b, label: b.code[label].code if isinstance(b, Company) else {"Jam alat": "jam_alat", "Hari truk": "hari_truk", "Jam proyek": "jam_proyek", "Bagi hasil": "bagi_hasil"}[label]
ENTRY = lambda b: {"code": code(b, "Jam alat"), "date": TODAY.isoformat(), "employee": s(b.supir), "quantity": "3", "tool": "PC200"}
ROWS = lambda b: {"code": code(b, "Jam alat"), "date": TODAY.isoformat(), "rows": [{"employee": s(b.supir), "quantity": "3", "tool": "PC200"}]}
case("hr-production", "post", body=ENTRY)
case("hr-production-day", "post", body=ROWS)
case("hr-production-day-fix", "post", body=lambda b: {"code": code(b, "Hari truk"), "employee": s(b.supir), "date": "2026-12-11", "value": "1",
                                                       "reason": "disetujui"})
case("hr-production-entry", "delete", url=pk("entry"))
case("hr-production-fuel", "post", body=lambda b: {"code": code(b, "Bagi hasil"), "date": TODAY.isoformat(), "employee": s(b.supir), "liters": "10"})
case("hr-production-fuel-entry", "delete", url=pk("fuel"))
case("hr-production-move", "post", body=lambda b: {"employee": s(b.supir), "from": code(b, "Jam alat"), "to": code(b, "Jam proyek"), "month": "2027-01"})
case("hr-production-bulk", "post", body=lambda b: {"month": "2027-01", "commit": True, "rows": [{"type": "entry", **ENTRY(b)}]}, preview=True)
case("hr-production-bulk-undo", "post", url=pk("upload"))
case("worker-production", "post", who="boss", body=ENTRY)
case("worker-production-day", "post", who="boss", body=ROWS)
case("worker-production-delete", "post", who="boss", url=pk("entry"), body=lambda b: {})

# payroll
case(HR + "settings", "patch", body=lambda b: {"meal_allowance": "16000"})
case(HR + "settings", "patch", body=lambda b: {"piece_rates": [{"label": "Jam alat", "unit": "jam", "rate": "35000", "source": "produksi",
                                                                 "eligible": [s(b.supir)], "operators": [s(b.boss)]}]})
case(HR + "pph21-opening", "patch", body=lambda b: {"employee_id": s(b.budi), "year": 2026, "months": 9, "bruto": "36000000", "pph": "0", "iuran": "0"})
CSV = b"no_karyawan;nama;bulan;bruto;pph21;iuran_jht_jp\nK-2;Budi;9;36.000.000;0;720.000\n"
case(HR + "pph21-import", "post", body=lambda b: upload(b, "s.csv", CSV, year="2026"), fmt="multipart")
FINAL = lambda b: {"employee": s(b.budi), "end_date": "2026-12-24", "reason": "resign", "leave_days": "0"}
case(HR + "final-pay", "post", body=FINAL)
case(HR + "final-pay-preview", "post", body=FINAL)
case(HR + "final-pay-detail", "delete", url=pk("final"))
case(HR + "final-pay-attach", "post", url=pk("final"))
case(HR + "loans", "post", body=lambda b: {"employee": s(b.budi), "amount": "500000", "installment": "500000", "start_month": "2027-01"})
case(HR + "loan", "patch", url=pk("loan"), body=lambda b: {"installment": "200000"})
case(HR + "loan", "patch", url=pk("loan"), body=lambda b: {"run": s(b.run), "this_month": "0"})
case(HR + "loan-book-undo", "post", url=pk("book"))
case(HR + "kasbon-decide", "post", url=pk("kasbon_hr"), body=lambda b: {"decision": "approved"})
case(HR + "kasbon-pay", "post", url=pk("kasbon_ok"), body=lambda b: {"paid_on": TODAY.isoformat(), "via": "tunai"})
case(HR + "runs", "post", body=lambda b: {"month": "2027-01"})
case(HR + "run", "delete", url=pk("run"), query=lambda b: {"confirm": "HAPUS"})
case(HR + "recalc", "post", url=pk("run"), body=lambda b: {})
case(HR + "lock", "post", url=pk("run"), body=lambda b: {"action": "lock"})
case(HR + "lock", "post", url=pk("old"), body=lambda b: {"action": "reopen", "note": "salah"})
LINE = lambda u: {"pk": u.run.pk, "line_id": u.line.pk}
case(HR + "line", "patch", url=LINE, body=lambda b: {"override": {"meal_days": 5}, "note": "mandor"})
case(HR + "items", "post", url=LINE, body=lambda b: {"kind": "deduction", "label": "Seragam", "amount": "50000"})
case(HR + "line-recalc", "post", url=LINE, body=lambda b: {})
case(HR + "item", "delete", url=lambda u: {"pk": u.run.pk, "item_id": u.item.pk})
case(HR + "item-grid", "post", url=pk("run"), body=lambda b: {"cells": [{"line": s(b.line), "code": "insentif", "amount": "40000"}]})
case(HR + "report-views", "post", body=lambda b: {"name": "Buku gaji", "columns": [{"key": "name"}, {"key": "net"}]})
case(HR + "report-view", "delete", url=lambda u: {"key": f"view{u.mark}" if isinstance(u, Company) else "viewx"})

# HP karyawan dan atasan
ORDER = lambda b: {"start_date": YESTERDAY.isoformat(), "work": "Cor", "site": s(b.site), "people": [{"employee": s(b.budi), "pay_as": "overtime"}]}
case("worker-overtime-orders", "post", who="boss", body=ORDER)
case("worker-overtime-order", "patch", who="boss", url=pk("order"), body=ORDER)
case("worker-overtime-cancel", "post", who="boss", url=pk("order"), body=lambda b: {"note": "salah"})
case("worker-overtime-answer", "post", who="budi", url=pk("asked"), body=lambda b: {"answer": "yes"})
case("worker-overtime-verify", "post", who="boss", body=lambda b: {"days": [{"day": s(b.day), "minutes": 180, "note": "Cor"}]})
case("worker-overtime-dl", "post", who="budi", body=lambda b: {"start_date": "2026-12-31", "end_date": "2026-12-31", "task": "Belanja"})
case("worker-overtime-dl-withdraw", "post", who="budi", url=pk("duty"))
case("worker-overtime-dl-decide", "post", who="boss", url=pk("duty"), body=lambda b: {"decision": "approved", "note": ""})
case("worker-overtime-dl-cancel", "post", who="boss", url=pk("duty_ok"))
PLAN = {"start_date": "2026-12-30", "work": "Cor", "planned_start": "17:00", "planned_end": "21:00"}
case("worker-overtime-plans", "post", who="boss", body=lambda b: {**PLAN, "site": s(b.site)})
case("worker-overtime-plans", "post", who="boss", body=lambda b: {**PLAN, "start_date": "2027-01-04"})
case("worker-overtime-plan", "patch", who="boss", url=pk("plan"), body=lambda b: {**PLAN, "note": "helm"})
case("worker-overtime-plan-join", "post", who="budi", url=pk("plan"), body=lambda b: {})
case("worker-overtime-plan-leave", "post", who="budi", url=pk("plan_joined"), body=lambda b: {})
case("worker-overtime-plan-decide", "post", who="boss", url=pk("plan_joined"),
     body=lambda b: {"decisions": [{"employee": s(b.budi), "decision": "approved", "pay_as": "overtime", "note": ""}]})
case("worker-overtime-plan-send", "post", who="boss", url=pk("plan_ready"), body=lambda b: {})
case("worker-forgot", "post", who="eka", body=lambda b: {"date": YESTERDAY.isoformat(), "kind": "out", "time": "17:00", "reason": "Lupa finger"})
case("worker-forgot-withdraw", "post", who="budi", url=pk("forgot"))
case("worker-forgot-decide", "post", who="boss", url=pk("forgot"), body=lambda b: {"decision": "rejected", "note": "Tidak benar"})
case("worker-forgot-cancel", "post", who="boss", url=pk("forgot_ok"))
case("worker-late-permit", "post", who="budi", body=lambda b: {"date": "2026-12-31", "until": "09:00", "reason": "Antar anak"})
case("worker-late-permit-withdraw", "post", who="budi", url=pk("permit"))
case("worker-late-permit-decide", "post", who="boss", url=pk("permit"), body=lambda b: {"decision": "approved", "note": ""})
case("worker-late-permit-cancel", "post", who="boss", url=pk("permit_ok"))
case("worker-kasbon", "post", who="eka", body=lambda b: {"kind": "kasbon", "amount": "300000", "reason": "sakit"})
case("worker-kasbon-withdraw", "post", who="budi", url=pk("kasbon_boss"))
case("worker-kasbon-decide", "post", who="boss", url=pk("kasbon_boss"), body=lambda b: {"decision": "approved", "note": "ok"})
case("worker-leave", "post", who="budi", body=lambda b: {"kind": "unpaid", "start_date": "2027-01-19", "end_date": "2027-01-19", "reason": "Urusan"},
     fmt="multipart")
case("worker-leave-cancel", "post", who="budi", url=pk("leave"))
case("worker-leave-decide", "post", who="boss", url=pk("leave"), body=lambda b: {"action": "approve"})
case("attendance-clock", "post", who="eka", body=lambda b: {"kind": "in", "latitude": 1.05, "longitude": 104.4, "accuracy": 12, "selfie": png(),
                                                              "site_id": s(b.site)}, fmt="multipart")

# addresses that belong to nobody's company: the login itself (its own tests), the server's health
NO_COMPANY = {
    "health": "only says the server is alive",
    "auth-register": "makes a new company", "auth-login": "email + password", "auth-refresh": "the person's own login",
    "auth-password": "the person's own password", "auth-invite": "a secret link", "auth-email-confirm": "a secret link",
    "worker-login": "phone + PIN", "worker-pin": "the worker's own PIN",
}
NO_COMPANY_METHODS = {("auth-email", "post"): "the person's own email", ("auth-email", "delete"): "the person's own email"}


# deleting what is not there (any more) answers "ok"; Zulu's own is still there (check) and nobody's id answers the same
ALREADY_GONE = {"hr-payroll-report-view"}


def text_of(r):
    if getattr(r, "streaming", False):
        body = b"".join(r.streaming_content)
    else:
        body = r.content
    if body[:2] == b"PK":                                                                           # Excel: every sheet
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            body = b" ".join(z.read(n) for n in z.namelist() if n.endswith(".xml"))
    return body.decode("utf-8", "replace").lower()


FOLDER = tempfile.mkdtemp(prefix="seegaji-two-")                         # the made-up selfies and letters; removed afterwards


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", MEDIA_ROOT=FOLDER)
class TwoCompanies(APITestCase):
    @classmethod
    def setUpClass(cls):
        cls.clock = mock.patch("django.utils.timezone.now", return_value=NOW)
        cls.clock.start()
        cls.addClassCleanup(cls.clock.stop)
        cls.addClassCleanup(shutil.rmtree, FOLDER, ignore_errors=True)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.alfa, cls.zulu = Company("Alfa", "3000000", "08120000010"), Company("Zulu", "7654321", "08120000020")
        for c in (cls.alfa, cls.zulu):
            FILES["hr-notes-template"] = c.owner_client.get(reverse("hr-att-hr-notes-template")).content if c is cls.alfa else FILES["hr-notes-template"]
            c.finish_payroll()

    def setUp(self):
        self.before = dump(self.zulu.org)
        self.zulu_ids = {i for _, i in self.before if UUID.fullmatch(i)}

    # ── one request, then everything goes back as it was ──
    def knock(self, c, company, u, b):
        """-> (status, answer) of `company`'s login asking with u's ids in the address and b's in the data."""
        client = APIClient()
        who = {"owner": company.owner, "staff": company.staff_user, "boss": company.boss.user, "budi": company.budi.user,
               "eka": company.eka.user}[c["who"]]
        client.force_authenticate(CustomUser.objects.get(pk=who.pk))
        url = reverse(c["name"], kwargs=c["url"](u) if c["url"] else None)
        body, query = (c[k](b) if c[k] else None for k in ("body", "query"))
        if query and c["method"] != "get":
            url += "?" + "&".join(f"{k}={v}" for k, v in query.items())
        data = query if c["method"] == "get" else body
        sent = json.dumps([url, data], default=str)
        with transaction.atomic():
            if c["preview"]:
                first = client.post(url, {**body, "commit": "0"}, format=c["fmt"])
                data = {**(c["body"])(b), "checksum": (getattr(first, "data", None) or {}).get("checksum") or ""}
            r = getattr(client, c["method"])(url, data, **({} if c["method"] == "get" else {"format": c["fmt"]}))
            answer = text_of(r)
            self.check(c, r, answer, sent)
            transaction.set_rollback(True)
        return r.status_code, answer

    def check(self, c, r, answer, sent):
        label = f"{c['method'].upper()} {c['name']} as {c['who']}: {r.status_code} {sent[:300]}"
        self.assertLess(r.status_code, 500, label + answer[:300])
        for mark in ZULU:
            self.assertNotIn(mark, answer, f"Zulu is in the answer. {label}")
        leaked = (set(UUID.findall(answer)) & self.zulu_ids) - set(UUID.findall(sent))
        self.assertFalse(leaked, f"Zulu's ids are in the answer. {label}")
        if c["method"] == "get" and r.status_code != 200:
            return
        after = dump(self.zulu.org)
        changed = {k for k in set(self.before) | set(after) if self.before.get(k) != after.get(k)}
        self.assertFalse(changed, f"Something of Zulu changed. {label}")
        if c["method"] != "get":
            points = [k for k, row in dump(self.alfa.org).items() if set(UUID.findall(row)) & self.zulu_ids]
            self.assertFalse(points, f"Something of Alfa now points at Zulu. {label}")

    # ── the tests ──
    def test_every_address_is_here(self):
        """A new address must be added to CASES: knocked on by the other company before it goes live."""
        have, missing = {(c["name"], c["method"]) for c in CASES}, []

        def walk(resolver, prefix=""):
            for p in resolver.url_patterns:
                route = prefix + str(p.pattern)
                if not isinstance(p, URLPattern):
                    walk(p, route)
                elif route.startswith("api/"):
                    view = getattr(p.callback, "view_class", None) or p.callback.cls
                    for m in ("get", "post", "put", "patch", "delete"):
                        if hasattr(view, m) and p.name not in NO_COMPANY and (p.name, m) not in have and (p.name, m) not in NO_COMPANY_METHODS:
                            missing.append(f"{m.upper()} {route} ({p.name})")
        walk(get_resolver())
        self.assertEqual(missing, [], "Add these to CASES in test_two_companies.py")

    def test_everything_that_is_stored_has_a_company(self):
        lost = [m.__name__ for m, path in stored_models() if path is None]
        self.assertEqual(lost, [], "These models belong to no company")

    def test_the_two_companies_are_alike(self):
        """The check only means something when Zulu has something of everything Alfa has."""
        count = lambda org: {m.__name__: m.objects.filter(**{path: org}).count() for m, path in stored_models() if path}
        self.assertEqual(count(self.alfa.org), count(self.zulu.org))
        code, answer = self.knock_as_zulu("hr-employees")
        self.assertEqual(code, 200)
        self.assertIn("zulu", answer)                                            # Zulu's own people do see it
        self.assertIn("7654321", answer)

    def knock_as_zulu(self, name):
        client = APIClient()
        client.force_authenticate(self.zulu.owner)
        r = client.get(reverse(name))
        return r.status_code, text_of(r)

    def test_own_requests_work_and_leave_the_other_company_alone(self):
        for c in CASES:
            with self.subTest(f"{c['method']} {c['name']} {c['who']}"):
                code, answer = self.knock(c, self.alfa, self.alfa, self.alfa)
                self.assertIn(code, (200, 201, 204), f"{c['method']} {c['name']}: the test's own request is not right: {answer[:400]}")

    def test_an_id_of_the_other_company_does_not_exist(self):
        for c in CASES:
            if c["url"] is None:
                continue
            with self.subTest(f"{c['method']} {c['name']} {c['who']}"):
                code, answer = self.knock(c, self.alfa, self.zulu, self.zulu)
                if c["name"] not in ALREADY_GONE:
                    self.assertIn(code, (400, 403, 404), answer[:300])
                nobody = self.knock(c, self.alfa, Everything(), Everything())
                self.assertEqual((code, UUID.sub("", answer)), (nobody[0], UUID.sub("", nobody[1])),
                                 "It answers differently for an id that exists in another company")

    def test_the_other_companys_ids_in_the_data_are_refused(self):
        for c in CASES:
            if not (c["body"] or c["query"]):
                continue
            with self.subTest(f"{c['method']} {c['name']} {c['who']}"):
                self.knock(c, self.alfa, self.alfa, self.zulu)

    def test_the_staff_role_is_kept_in_too(self):
        """Every office address once more as Alfa's Staf HR."""
        for c in CASES:
            if c["who"] != "owner":
                continue
            with self.subTest(f"{c['method']} {c['name']}"):
                self.knock({**c, "who": "staff"}, self.alfa, self.zulu if c["url"] else self.alfa, self.zulu)

    def test_a_worker_never_gets_into_the_office(self):
        for c in CASES:
            if c["name"].startswith("hr-"):
                with self.subTest(f"{c['method']} {c['name']}"):
                    self.assertEqual(self.knock({**c, "who": "boss"}, self.alfa, self.alfa, self.alfa)[0], 403)
