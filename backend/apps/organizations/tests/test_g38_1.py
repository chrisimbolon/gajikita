"""
G38-1 (22 Des 2026) — "Staf HR (tanpa uang)": attendance and employee data, never money; never deciding about
themselves. Closed by default: every /api/hr/ screen refuses Staf HR unless it is in OPEN / READ below, and the
opened ones are searched for the wage, NIK, NPWP, bank and BPJS numbers of the made-up people (PT Contoh Beton).
When a new /api/hr/ screen is added it is closed for Staf HR, and this test keeps it that way until it is checked.
"""
import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.urls import URLPattern
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework import status

from apps.attendance.models import AttendanceDay
from apps.core.models import AuditEntry
from apps.employees import hr_urls
from apps.employees.models import Employee
from apps.organizations.models import OrganizationMembership
from apps.organizations.permissions import NO_LINK, OWN
from apps.organizations.tests import test_g22_1 as base

HR = "/api/hr/"
# opened for Staf HR (every method) — by URL name
OPEN = {"hr-employees", "hr-employee", "hr-employee-pin-email", "hr-employees-bulk-atasan", "hr-fingerprint-import",
        "hr-fingerprint-link", "hr-employee-machine-ids", "hr-att-rekap", "hr-att-rekap-export", "hr-att-daily",
        "hr-att-day", "hr-att-selfie", "hr-leave", "hr-leave-decide", "hr-leave-waiting", "hr-leave-attachment",
        "hr-leave-balance", "hr-leave-preview", "hr-leave-half-day", "hr-leave-half-day-cancel",
        # G38-2: Perlu Tinjau, Catatan HR, Kejadian, Lembur, Log (answers without money: organizations/money.py)
        "hr-att-checklist", "hr-att-checklist-dismiss", "hr-att-review", "hr-att-review-period", "hr-att-review-bulk",
        "hr-att-review-undo", "hr-att-decide", "hr-att-fix", "hr-att-day-resolve", "hr-att-meals", "hr-note-decisions",
        "hr-note-decisions-apply", "hr-note-decisions-undo", "hr-att-overtime-import", "hr-day-notes-import",
        "hr-day-notes-delete", "hr-att-hr-notes-template", "hr-att-hr-notes-import", "hr-events", "hr-event", "hr-spl",
        "hr-spl-detail", "hr-spl-cancel", "hr-spl-attachment", "hr-att-log", "hr-overtime",
        "hr-leave-annual-balances", "hr-leave-annual-ledger"}                     # G41c: Sisa cuti (days only)
READ = {"hr-fp-machines", "hr-sites", "hr-shifts",                     # Staf HR reads, HR changes
        # G38-3: Ringkasan, Produksi (no rupiah), Lokasi, Pengaturan cuti
        "hr-summary", "hr-summary-period", "hr-production", "hr-site", "hr-leave-settings", "hr-leave-annual",
        # G39-0: changing screens of those areas, reachable with «Ubah» (access.py); with the built-in role only
        # «Lihat», so reading answers (405: they have nothing to read) and every change is refused
        "hr-production-day", "hr-production-entry", "hr-site-pin", "hr-fp-machine-main", "hr-fp-machine-fill-site",
        "hr-fp-machine", "hr-shift", "hr-leave-annual-rule", "hr-leave-annual-rule-cancel", "hr-leave-annual-opening",
        "hr-production-person", "hr-production-day-fix",                          # G43-1a: Produksi «Per karyawan»
        "hr-production-fuel", "hr-production-fuel-entry",                         # G43-2a: Isi solar
        "hr-production-bulk", "hr-production-bulk-template", "hr-production-bulk-uploads",   # G45-2a: Isi sekaligus
        "hr-production-bulk-undo",
        "hr-contracts"}                                                           # G43-3a: kontrak (names, dates)
# the made-up people's secrets: none of these may reach a Staf HR
SECRETS = ["4321987", "4.321.987", "3765432", "3.765.432", "778899001122", "3201999988887777", "123456789012345",
           "99887766554", "rina.staf@gmail.com", "Rp ", "Rp\u00a0", "base_rate", "bank_account", "npwp", "\"nik\""]
STAFF_PASSWORD = "Rina-Staf-2026"


def _route(p):
    return str(p.pattern).replace("<uuid:pk>", str(uuid.uuid4())).replace("<uuid:line_id>", str(uuid.uuid4())) \
        .replace("<uuid:item_id>", str(uuid.uuid4())).replace("<uuid:employee_id>", str(uuid.uuid4()))


class StaffHrTests(base.UsersTests):
    def setUp(self):
        super().setUp()
        self.org = OrganizationMembership.objects.get(user__email=base.OWNER["email"]).organization
        mk = lambda no, name, rate, **kw: Employee.objects.create(organization=self.org, employee_no=no, full_name=name,
                                                                  join_date=date(2025, 1, 6), base_rate=Decimal(rate), **kw)
        self.rina = mk("K16", "Rina Staf", "4321987", email="rina.staf@gmail.com", nik="3201999988887777",
                       npwp="123456789012345", bank_account_no="778899001122", bank_name="BCA", phone="081277770016")
        self.andi = mk("K02", "Andi Kerja", "3765432", bpjs_tk_no="99887766554", phone="081277770002",
                       email="andi.k@gmail.com")
        self.left = mk("K09", "Dewi Keluar", "3000000", status=Employee.Status.RESIGNED)
        yesterday = timezone.localdate() - timedelta(days=1)
        self.day = AttendanceDay.objects.create(organization=self.org, employee=self.andi, date=yesterday)

    def staff(self, employee=None):
        """Owner adds Rina as Staf HR (tied to her record), she logs in and chooses her password."""
        data = self.add_staff(employee=employee or self.rina.pk)
        self.login("rina@contoh.id", data["temp_password"])
        r = self.client.post(base.PASSWORD, {"old_password": data["temp_password"], "new_password": STAFF_PASSWORD},
                             format="json")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['tokens']['access']}")
        return data["member"]

    def add_staff(self, employee, email="rina@contoh.id", expect=status.HTTP_201_CREATED):
        r = self.client.post(base.MEMBERS, {"email": email, "full_name": "Rina Staf", "role": "staff",
                                            "employee": str(employee) if employee else ""}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def text(self, r):
        if "spreadsheetml" in r.get("Content-Type", ""):
            ws = load_workbook(io.BytesIO(r.content)).active
            return " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
        return r.content.decode("utf-8", "replace")

    # ── Pengguna ──
    def test_a_staf_hr_is_always_tied_to_their_own_record(self):
        self.assertIn("Pilih data karyawan", self.add_staff(None, expect=400)["message"])
        self.assertIn("sudah keluar", self.add_staff(self.left.pk, expect=400)["message"])
        self.assertIn("tidak ditemukan", self.add_staff(uuid.uuid4(), expect=400)["message"])
        member = self.add_staff(self.rina.pk)["member"]
        self.assertEqual((member["role"], member["role_label"], member["employee"]["employee_no"]), ("staff", "Staf HR", "K16"))
        self.assertIn("sudah terhubung", self.add_staff(self.rina.pk, email="lain@contoh.id", expect=400)["message"])
        options = [o["employee_no"] for o in self.client.get(base.MEMBERS).data["employee_options"]]
        self.assertEqual(options, ["K02"])                                         # not Rina (tied), not Dewi (left)
        sari = self.add(email="sari@contoh.id")["member"]
        self.assertIn("Pilih data karyawan", self.act(sari["id"], "set_role", role="staff", expect=400)["message"])
        self.assertEqual(self.act(sari["id"], "set_role", role="staff", employee=str(self.andi.pk))["member"]["employee"]["full_name"],
                         "Andi Kerja")
        self.assertEqual(self.act(member["id"], "set_role", role="hr")["member"]["role"], "hr")
        self.assertIn("hanya dihubungkan untuk Staf HR",
                      self.act(member["id"], "set_employee", employee=str(self.andi.pk), expect=400)["message"])

    # ── closed by default ──
    def test_every_other_office_screen_is_closed(self):
        self.staff()
        names = set()
        for p in hr_urls.urlpatterns:
            if not isinstance(p, URLPattern):
                continue
            names.add(p.name)
            url = HR + _route(p)
            if p.name in OPEN or p.name in READ:
                self.assertNotEqual(self.client.get(url).status_code, 403, p.name)
                if p.name in READ:
                    self.assertEqual(self.client.post(url, {}, format="json").status_code, 403, p.name)
            else:
                r = self.client.get(url)
                self.assertEqual(r.status_code, 403, p.name)
        self.assertTrue((OPEN | READ) <= names, (OPEN | READ) - names)            # the lists name real screens
        r = self.client.get(base.HR_SCREEN)
        self.assertIn("hanya untuk HR", str(r.data))
        self.assertEqual(self.client.get(base.MEMBERS).status_code, 403)            # no Pengguna either

    # ── no money ──
    def test_nothing_opened_shows_money_or_numbers(self):
        self.client.get(f"{HR}employees/")                                          # HR sees them (the test is real)
        hr_text = self.text(self.client.get(f"{HR}employees/"))
        for s in ("4321987", "778899001122", "3201999988887777"):
            self.assertIn(s, hr_text)
        self.staff()
        a, d = self.andi.pk, self.day.pk
        for url in [f"{HR}employees/", f"{HR}employees/{a}/", f"{HR}employees/{self.rina.pk}/",
                    f"{HR}employees/{a}/machine-ids/", f"{HR}fingerprint/machines/", f"{HR}sites/", f"{HR}shifts/",
                    f"{HR}attendance/daily/", f"{HR}attendance/days/{d}/", f"{HR}attendance/rekap/",
                    f"{HR}attendance/rekap/export/", f"{HR}leave/?status=all", f"{HR}leave/waiting/",
                    f"{HR}leave/balance/{a}/", f"{HR}leave/preview/?employee={a}", f"{HR}leave/half-day/",
                    f"{HR}leave/annual/balances/", f"{HR}leave/annual/balances/{a}/",            # G41c
                    f"{HR}attendance/meals/?employee={a}&date={self.day.date.isoformat()}",                 # G46a
                    f"{HR}production/bulk/", f"{HR}production/bulk/uploads/",                             # G45-2a
                    f"{HR}summary/", f"{HR}production/", f"{HR}leave/settings/", f"{HR}leave/annual/"]:   # G38-3
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            body = self.text(r)
            for s in SECRETS:
                self.assertNotIn(s, body, f"{s!r} in {url}")
        me = self.client.get(f"{HR}employees/{self.rina.pk}/").data["employee"]
        self.assertEqual((me["email"], me["pay_missing"]), ("r•••@gmail.com", False))
        day = self.client.get(f"{HR}attendance/days/{d}/").data["day"]
        self.assertEqual((day.get("overtime_pay"), day["audit"], day["read_only"]), (None, [], False))   # G38-2: decides

    # ── what Staf HR does ──
    def test_adds_a_new_person_without_a_wage(self):
        self.staff()
        body = {"employee_no": "K30", "full_name": "Budi Baru", "join_date": "2026-12-21", "position": "Operator"}
        r = self.client.post(f"{HR}employees/", {**body, "base_rate": "5000000"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("base_rate", r.data["fields"])
        r = self.client.post(f"{HR}employees/", body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data["employee"]["pay_missing"])
        self.assertEqual(Employee.objects.get(employee_no="K30").base_rate, 0)
        self.assertTrue(AuditEntry.objects.filter(action="employee.add_by_staff").exists())

    def test_edits_people_but_not_money_and_never_herself(self):
        self.staff()
        url = f"{HR}employees/{self.andi.pk}/"
        self.assertEqual(self.client.patch(url, {"position": "Mekanik", "phone": "081277779999"}, format="json").status_code, 200)
        self.assertEqual(Employee.objects.get(pk=self.andi.pk).position, "Mekanik")
        for money in ({"base_rate": "1"}, {"bank_account_no": "1"}, {"email": "rina.staf@gmail.com"},
                      {"status": "resigned"}, {"nik": "1"}):
            self.assertEqual(self.client.patch(url, money, format="json").status_code, 403, money)
        andi = Employee.objects.get(pk=self.andi.pk)
        self.assertEqual((andi.base_rate, andi.email, andi.status), (Decimal("3765432"), "andi.k@gmail.com", "active"))
        r = self.client.patch(f"{HR}employees/{self.rina.pk}/", {"position": "Manager"}, format="json")
        self.assertEqual((r.status_code, r.data["message"]), (403, OWN))
        r = self.client.patch(url, {"mandor": str(self.rina.pk)}, format="json")          # herself as atasan: no
        self.assertEqual(r.status_code, 403)
        bulk = f"{HR}employees/bulk/atasan/"
        self.assertEqual(self.client.post(bulk, {"ids": [str(self.rina.pk)], "atasan": str(self.andi.pk)}, format="json").status_code, 403)
        self.assertEqual(self.client.post(bulk, {"ids": [str(self.andi.pk)], "atasan": str(self.rina.pk)}, format="json").status_code, 403)
        self.assertEqual(self.client.post(bulk, {"ids": [str(self.andi.pk)], "atasan": ""}, format="json").status_code, 200)
        for own in [self.client.post(f"{HR}employees/{self.rina.pk}/login/email/", {}, format="json"),
                    self.client.put(f"{HR}employees/{self.rina.pk}/machine-ids/", {"machine_ids": []}, format="json"),
                    self.client.post(f"{HR}leave/", {"employee": str(self.rina.pk), "kind": "sick",
                                                     "start_date": "2026-12-21", "end_date": "2026-12-21",
                                                     "reason": "Demam"}, format="multipart"),
                    self.client.post(f"{HR}leave/half-day/", {"employee": str(self.rina.pk), "date": "2026-12-21",
                                                              "kind": "paid", "reason": "Urusan"}, format="json")]:
            self.assertEqual((own.status_code, own.data["message"]), (403, OWN))
        self.assertEqual(self.client.post(f"{HR}employees/{self.rina.pk}/login/", {}, format="json").status_code, 403)

    def test_a_staf_hr_without_a_record_is_let_in_nowhere(self):
        self.staff()
        OrganizationMembership.objects.filter(role="staff").update(employee=None)
        r = self.client.get(f"{HR}employees/")
        self.assertEqual((r.status_code, r.data["detail"]), (403, NO_LINK))

    def test_my_company_says_staff(self):
        self.staff()
        self.assertEqual(self.client.get("/api/organizations/mine/").data["role"], "staff")


for _name in [n for n in dir(base.UsersTests) if n.startswith("test_")]:
    if _name not in StaffHrTests.__dict__:
        setattr(StaffHrTests, _name, None)
