"""
G45-3a (28 Des 2026): the change log says in which role somebody acted (Staf HR, HR, atasan), keeps it when the role
changes later, also logs employees, locations and shifts, and HR reads it in «Riwayat perubahan». Made-up people.
"""
import io
from datetime import timedelta
from importlib import import_module

from django.apps import apps as django_apps
from django.utils import timezone
from openpyxl import load_workbook

from apps.attendance.models import AttendanceDay
from apps.authentication.models import CustomUser
from apps.core.acting import acting_role
from apps.core.history_views import AREAS, PAGE, area_of, area_q
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.organizations.models import AccessRole, Organization, OrganizationMembership
from apps.organizations.tests import test_g22_1 as base
from apps.organizations.tests import test_g38_1 as staf

HR = "/api/hr/"
LOG = f"{HR}history/"


class HistoryTests(staf.StaffHrTests):
    def owner(self):
        self.login(base.OWNER["email"], base.OWNER["password"])

    def log(self, **params):
        r = self.client.get(LOG, params)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def edit(self, **data):
        r = self.client.patch(f"{HR}employees/{self.andi.pk}/", data, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    # ── the role ──
    def test_the_role_of_that_moment_stays(self):
        member = self.staff()
        self.edit(position="Mekanik")
        entry = AuditEntry.objects.get(action="employee.edit")
        self.assertEqual((entry.actor_role, entry.actor_name), ("staff", "Rina Staf"))
        self.owner()
        self.act(member["id"], "set_role", role="hr")                                 # Rina becomes HR, and marries
        CustomUser.objects.filter(email="rina@contoh.id").update(full_name="Rina Baru")
        row = next(e for e in self.log()["entries"] if e["action"] == "employee.edit")
        self.assertEqual((row["actor"], row["role"], row["role_label"]), ("Rina Staf", "staff", "Staf HR"))
        self.login("rina@contoh.id", staf.STAFF_PASSWORD)
        self.edit(position="Operator")
        self.assertEqual(AuditEntry.objects.filter(action="employee.edit").first().actor_role, "hr")

    def test_a_deleted_login_keeps_its_name(self):
        self.staff()
        self.edit(position="Mekanik")
        CustomUser.objects.get(email="rina@contoh.id").delete()
        self.owner()
        row = next(e for e in self.log()["entries"] if e["action"] == "employee.edit")
        self.assertEqual((row["actor"], row["role_label"]), ("Rina Staf", "Staf HR"))

    def test_every_kind_of_actor(self):
        self.staff()
        rina = CustomUser.objects.get(email="rina@contoh.id")
        role = AccessRole.objects.create(organization=self.org, name="Staf Absensi")
        OrganizationMembership.objects.filter(user=rina).update(access_role=role)
        fresh = lambda: CustomUser.objects.get(pk=rina.pk)
        self.assertEqual(acting_role(fresh(), self.org.pk), ("staff", "Staf Absensi"))
        self.assertEqual(acting_role(CustomUser.objects.get(email=base.OWNER["email"]), self.org.pk), ("owner", ""))
        phone = CustomUser.objects.create_user(email="p@x.id", password="x", full_name="Pak SPV", role="employee")
        self.assertEqual(acting_role(phone, self.org.pk), ("worker", ""))
        self.assertEqual(acting_role(None, self.org.pk), ("system", ""))
        other = Organization.objects.create(name="PT Lain")
        self.assertEqual(acting_role(fresh(), other.pk), ("", ""))                    # her role here says nothing there

    def test_a_bulk_write_is_stamped_too(self):
        self.staff()
        rina = CustomUser.objects.get(email="rina@contoh.id")
        with self.assertNumQueries(2):                                                # one look-up, one insert
            AuditEntry.objects.bulk_create([AuditEntry(organization=self.org, actor=rina, action="attendance.approve",
                                                       target_type="x", target_id=str(n), summary="x") for n in range(50)])
        self.assertEqual(AuditEntry.objects.filter(actor_role="staff", action="attendance.approve").count(), 50)

    # ── the days they decide ──
    def test_a_day_says_who_decided_it(self):
        member = self.staff()
        r = self.client.post(f"{HR}attendance/fix/", {"employee": str(self.andi.pk), "date": self.day.date.isoformat(),
                                                      "clock_in": "08:00", "clock_out": "17:00", "reason": "Lupa tap"},
                             format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["day"]["decided_by_label"], "Staf HR")
        self.assertEqual(r.data["day"]["audit"][0]["role_label"], "Staf HR")
        self.owner()
        self.act(member["id"], "set_role", role="hr")
        day = AttendanceDay.objects.get(pk=self.day.pk)
        day.decision_note = "Catatan lain"
        day.save()                                                                    # saved for another reason
        self.assertEqual(AttendanceDay.objects.get(pk=self.day.pk).decided_role, "staff")
        url = f"{HR}attendance/days/{self.day.pk}/decide/"
        r = self.client.post(url, {"action": "reject", "note": "Bukan hari kerja"}, format="json")
        self.assertEqual((r.data["day"]["decided_by_label"], AttendanceDay.objects.get(pk=self.day.pk).decided_role),
                         ("HR", "owner"))
        self.client.post(url, {"action": "reset"}, format="json")
        self.assertEqual(AttendanceDay.objects.get(pk=self.day.pk).decided_role, "")

    def test_a_partial_save_stores_the_role(self):
        self.staff()
        day = AttendanceDay.objects.get(pk=self.day.pk)
        day.decision, day.decided_by, day.decided_at = "approved", CustomUser.objects.get(email="rina@contoh.id"), timezone.now()
        day.save(update_fields=["decision", "decided_by", "decided_at"])
        self.assertEqual(AttendanceDay.objects.get(pk=day.pk).decided_role, "staff")

    def test_the_attendance_log_says_staf_hr(self):
        from apps.attendance.attendance_log import absent_days, rates_for
        from apps.payroll.models import PayrollSettings
        t = {"date": self.day.date, "day_id": "x", "first_in": None, "last_out": None, "unpaid_leave": False,
             "absent": True, "rejected": True}
        rates = rates_for(self.andi, PayrollSettings(organization=self.org))
        said = [absent_days([{**t, "decided_role": role}], rates)[0]["label"] for role in ("staff", "hr", "worker", "")]
        self.assertEqual(said, ["Ditolak Staf HR", "Ditolak HR", "Ditolak atasan", "Ditolak HR"])

    # ── what was not logged before ──
    def test_employee_changes_without_the_secret_numbers(self):
        self.edit(position="Mekanik", base_rate="4100000", bank_account_no="5566778899", nik="3201112223334444")
        entry = AuditEntry.objects.get(action="employee.edit")
        self.assertEqual({c["label"]: (c["before"], c["after"]) for c in entry.data["changes"]},
                         {"Jabatan": ("(kosong)", "Mekanik"), "Upah / gaji pokok": ("Rp 3.765.432", "Rp 4.100.000"),
                          "No. rekening": ("(kosong)", "••••8899"), "NIK": ("(kosong)", "••••4444")})
        self.assertNotIn("5566778899", str(entry.data) + entry.summary)
        self.assertNotIn("3201112223334444", str(entry.data) + entry.summary)
        self.edit(position="Mekanik")                                                 # nothing changed: no line
        self.assertEqual(AuditEntry.objects.filter(action="employee.edit").count(), 1)
        self.client.post(f"{HR}employees/", {"employee_no": "K31", "full_name": "Baru", "join_date": "2026-12-01"}, format="json")
        self.assertEqual(AuditEntry.objects.get(action="employee.add").summary, "Baru (K31) ditambah")

    def test_locations_and_shifts(self):
        site = self.client.post(f"{HR}sites/", {"name": "Plant", "latitude": 1.05, "longitude": 104.4, "radius_m": 100},
                                format="json").data["site"]
        self.client.patch(f"{HR}sites/{site['id']}/", {"name": "Plant A"}, format="json")
        self.client.post(f"{HR}sites/{site['id']}/pin/", {"latitude": 1.06, "longitude": 104.4, "radius_m": 200}, format="json")
        shift = self.client.post(f"{HR}shifts/", {"name": "Pagi", "start_time": "08:00", "end_time": "17:00",
                                                  "working_days": "12345"}, format="json").data["shift"]
        self.client.patch(f"{HR}shifts/{shift['id']}/", {"start_time": "07:30", "working_days": "123456"}, format="json")
        rows = self.log(area="pengaturan")["entries"]
        said = {r["action"]: r for r in reversed(rows)}                                  # the newest of each
        self.assertTrue({"site.add", "site.pin", "site.edit", "shift.add", "shift.edit"} <= set(said))
        self.assertEqual(said["shift.edit"]["changes"],
                         [{"label": "Jam mulai", "before": "08:00", "after": "07:30"},
                          {"label": "Hari kerja", "before": "Sen, Sel, Rab, Kam, Jum",
                           "after": "Sen, Sel, Rab, Kam, Jum, Sab"}])
        self.assertIn("radius 200 m", said["site.pin"]["changes"][0]["after"])

    # ── the page ──
    def test_only_hr_opens_it(self):
        self.staff()
        self.assertEqual(self.client.get(LOG).status_code, 403)
        self.assertEqual(self.client.get(LOG, {"download": "xlsx"}).status_code, 403)

    def test_choices(self):
        self.staff()
        self.edit(position="Mekanik")
        rina = str(CustomUser.objects.get(email="rina@contoh.id").pk)
        self.owner()
        self.edit(position="Operator")
        d = self.log(role="staff", area="karyawan")
        self.assertEqual([e["actor"] for e in d["entries"]], ["Rina Staf"])
        self.assertEqual(d["total"], 1)
        self.assertIn({"id": rina, "name": "Rina Staf", "role_label": "Staf HR"}, d["people"])
        self.assertEqual(len(self.log(actor=rina, area="karyawan")["entries"]), 1)
        self.assertEqual(len(self.log(role="office", q="andi jabatan")["entries"]), 1)
        self.assertEqual(self.log(q="andi tidakada")["entries"], [])
        for bad in ({"role": "x"}, {"area": "x"}, {"actor": "x"}, {"from": "x"}, {"from": "2020-01-01"}, {"before": "x"},
                    {"from": "2026-02-02", "to": "2026-02-01"}):
            self.assertEqual(self.client.get(LOG, bad).status_code, 400, bad)

    def test_another_company_is_never_shown(self):
        other = Organization.objects.create(name="PT Lain")
        AuditEntry.objects.create(organization=other, action="employee.edit", target_type="x", target_id="1", summary="Rahasia lain")
        self.assertNotIn("Rahasia lain", str(self.log()))

    def test_pages_miss_and_repeat_nothing(self):
        AuditEntry.objects.all().delete()
        AuditEntry.objects.bulk_create([AuditEntry(organization=self.org, action="leave.create", target_type="x",
                                                   target_id=str(n), summary=f"n{n}") for n in range(PAGE + 30)])
        AuditEntry.objects.update(created_at=timezone.now() - timedelta(minutes=5))          # all at the same moment
        one = self.log()
        two = self.log(before=one["next"])
        ids = [e["id"] for e in one["entries"] + two["entries"]]
        self.assertEqual((len(one["entries"]), len(ids), len(set(ids)), two["next"]), (PAGE, PAGE + 30, PAGE + 30, None))

    def test_every_action_has_one_area(self):
        actions = ["attendance.fix", "attendance.spl_create", "attendance.overtime_verify", "attendance.settings",
                   "leave.create", "leave.settings", "leave.annual_rule", "employee.edit", "employees.import",
                   "payroll.lock", "payroll.settings", "payroll.production_add", "payroll.fuel_add", "payroll.kasbon_ask",
                   "payroll.loan_create", "user.add", "access.role", "site.pin", "shift.edit", "sesuatu.baru"]
        AuditEntry.objects.all().delete()
        for a in actions:
            AuditEntry.objects.create(organization=self.org, action=a, target_type="x", target_id="1", summary=a)
        found = {k: set(AuditEntry.objects.filter(area_q(k)).values_list("action", flat=True)) for k in AREAS}
        self.assertEqual(sum(len(v) for v in found.values()), len(actions))           # each exactly once
        for a in actions:
            self.assertIn(a, found[area_of(a)])

    def test_the_excel(self):
        self.staff()
        self.edit(position="=1+1")
        self.owner()
        r = self.client.get(LOG, {"download": "xlsx", "area": "karyawan", "role": "staff"})
        self.assertEqual(r.status_code, 200)
        ws = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual([c.value for c in ws[5]][2:7],
                         ["Rina Staf", "Staf HR", "Karyawan", "Andi Kerja (K02): Jabatan diubah", "Jabatan: (kosong) → =1+1"])
        self.assertNotEqual(ws["G5"].data_type, "f")

    # ── the past ──
    def test_the_migration_fills_only_what_is_known(self):
        member = self.staff()
        self.edit(position="Mekanik")
        self.owner()
        self.act(member["id"], "set_role", role="hr")
        rina = CustomUser.objects.get(email="rina@contoh.id")
        now = timezone.now()
        for ago, note in ((0, "baru"), (30, "lama")):                                  # after and before the change of role
            e = AuditEntry.objects.create(organization=self.org, actor=rina, action="x", target_type="x", target_id="1", summary=note)
            AuditEntry.objects.filter(pk=e.pk).update(created_at=now + timedelta(minutes=1) - timedelta(days=ago))
        AttendanceDay.objects.filter(pk=self.day.pk).update(decided_by=rina, decided_at=now - timedelta(days=30), decided_role="")
        AuditEntry.objects.update(actor_role="", actor_name="")
        import_module("apps.core.migrations.0003_audit_actor_role").fill(django_apps, None)
        import_module("apps.attendance.migrations.0020_attendanceday_decided_role").fill(django_apps, None)
        got = dict(AuditEntry.objects.filter(action="x").values_list("summary", "actor_role"))
        self.assertEqual(got, {"baru": "hr", "lama": ""})
        self.assertEqual(set(AuditEntry.objects.filter(actor__isnull=False).exclude(actor_name="").values_list("actor_name", flat=True)),
                         {"Rina Staf", base.OWNER["full_name"]})
        self.assertEqual(AttendanceDay.objects.get(pk=self.day.pk).decided_role, "")


for _name in [n for n in dir(staf.StaffHrTests) if n.startswith("test_")]:
    if _name not in HistoryTests.__dict__:
        setattr(HistoryTests, _name, None)
