"""
G25-0 (29 Nov 2026) — getting ready for the supervisor flow: the same atasan (SPV) for many people at once (never
himself, never a circle), phone login for many people at once (each PIN shown once, never in the audit log), and
"Absen lewat HP" (off = the phone has no Masuk / Pulang and the clock is refused). Made-up people.
"""
from datetime import date, timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from apps.attendance.models import AttendanceSettings
from apps.core.models import AuditEntry
from apps.employees import crew
from apps.employees.models import Employee
from apps.employees.tests import test_hr_api as base

BULK_ATASAN = "/api/hr/employees/bulk/atasan/"
BULK_PHONE = "/api/hr/employees/bulk/phone-login/"
SETTINGS = "/api/hr/attendance/settings/"
TODAY = "/api/attendance/today/"
CLOCK = "/api/attendance/clock/"


class CrewRuleTests(SimpleTestCase):
    MAP = {"a": None, "b": "a", "c": "b", "d": None}          # a is b's atasan, b is c's; d stands alone

    def test_the_chain_goes_up_and_stops_at_a_loop(self):
        self.assertEqual(crew.chain("c", self.MAP), ["b", "a"])
        self.assertEqual(crew.chain("a", self.MAP), [])
        self.assertEqual(crew.chain("x", {"x": "y", "y": "x"}), ["y"])          # bad data never loops forever

    def test_no_circles(self):
        self.assertTrue(crew.would_loop("a", "c", self.MAP))     # a under c, while c is (indirectly) under a
        self.assertTrue(crew.would_loop("a", "a", self.MAP))
        self.assertFalse(crew.would_loop("d", "c", self.MAP))
        self.assertFalse(crew.would_loop("c", None, self.MAP))

    def test_many_at_once(self):
        self.assertEqual(crew.assign_problems(["a", "c", "d"], "c", self.MAP), {"a": crew.LOOP, "c": crew.SELF})
        self.assertEqual(crew.assign_problems(["b", "c"], None, self.MAP), {})


class G25SetupTests(base.HrTestCase):
    def setUp(self):
        super().setUp()

        def emp(no, name, phone=""):
            return Employee.objects.create(organization=self.org, employee_no=no, full_name=name,
                                           join_date=date(2025, 1, 6), phone=phone)
        self.hadi = emp("K-1", "Hadi", "081200000001")
        self.arief = emp("K-2", "Arief", "081200000002")
        self.ganda = emp("K-3", "Ganda")                                         # no phone number
        self.edi = emp("K-4", "Edi", "081200000004")

    def ids(self, *people):
        return [str(p.pk) for p in people]

    def test_the_same_atasan_for_many(self):
        r = self.client.post(BULK_ATASAN, {"ids": self.ids(self.arief, self.ganda, self.hadi),
                                           "atasan": str(self.hadi.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([x["full_name"] for x in r.data["changed"]], ["Arief", "Ganda"])
        self.assertEqual([x["full_name"] for x in r.data["skipped"]], ["Hadi"])            # not his own atasan
        self.arief.refresh_from_db()
        self.assertEqual(self.arief.mandor_id, self.hadi.pk)
        self.assertEqual(AuditEntry.objects.filter(organization=self.org, action="employee.atasan").count(), 2)
        again = self.client.post(BULK_ATASAN, {"ids": self.ids(self.arief), "atasan": str(self.hadi.pk)}, format="json")
        self.assertEqual((again.data["changed"], again.data["unchanged"]), ([], 1))

    def test_no_circle_from_the_list_or_the_form(self):
        Employee.objects.filter(pk=self.arief.pk).update(mandor=self.hadi)                 # Arief is under Hadi
        r = self.client.post(BULK_ATASAN, {"ids": self.ids(self.hadi), "atasan": str(self.arief.pk)}, format="json")
        self.assertEqual((r.status_code, r.data["changed"]), (200, []))
        self.assertIn("melingkar", r.data["skipped"][0]["reason"])
        r = self.client.patch(f"{base.EMP}{self.hadi.pk}/", {"mandor": str(self.arief.pk)}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("melingkar", str(r.data))
        self.hadi.refresh_from_db()
        self.assertIsNone(self.hadi.mandor_id)

    def test_remove_the_atasan_and_refuse_one_who_left(self):
        Employee.objects.filter(pk=self.arief.pk).update(mandor=self.hadi)
        r = self.client.post(BULK_ATASAN, {"ids": self.ids(self.arief), "atasan": None}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.arief.refresh_from_db()
        self.assertIsNone(self.arief.mandor_id)
        Employee.objects.filter(pk=self.edi.pk).update(end_date=timezone.localdate() - timedelta(days=1))
        r = self.client.post(BULK_ATASAN, {"ids": self.ids(self.arief), "atasan": str(self.edi.pk)}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_another_company_is_a_404_and_nothing_changes(self):
        other = Employee.objects.create(organization=self.other, employee_no="X-1", full_name="Orang Lain",
                                        join_date=date(2025, 1, 6), phone="081299999999")
        r = self.client.post(BULK_ATASAN, {"ids": self.ids(self.arief, other), "atasan": str(self.hadi.pk)}, format="json")
        self.assertEqual(r.status_code, 404)
        r = self.client.post(BULK_ATASAN, {"ids": self.ids(self.arief), "atasan": str(other.pk)}, format="json")
        self.assertEqual(r.status_code, 404)
        r = self.client.post(BULK_PHONE, {"ids": self.ids(other)}, format="json")
        self.assertEqual(r.status_code, 404)
        self.arief.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((self.arief.mandor_id, other.user_id), (None, None))

    def test_phone_login_for_many_with_each_pin_once(self):
        r = self.client.post(BULK_PHONE, {"ids": self.ids(self.hadi, self.arief, self.ganda)}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r["Cache-Control"], "no-store")
        done = {x["full_name"]: x for x in r.data["done"]}
        self.assertEqual(sorted(done), ["Arief", "Hadi"])
        self.assertRegex(done["Hadi"]["pin"], r"^\d{6}$")
        self.assertEqual([(x["full_name"], x["reason"]) for x in r.data["skipped"]], [("Ganda", "No. HP belum diisi")])
        self.hadi.refresh_from_db()
        self.assertTrue(self.hadi.must_change_pin)
        entries = AuditEntry.objects.filter(organization=self.org, action="employee.phone_login")
        self.assertEqual(entries.count(), 2)
        for entry in entries:                                             # who got a login, never the PIN
            for slip in done.values():
                self.assertNotIn(slip["pin"], entry.summary + str(entry.data))

    def test_active_logins_keep_their_pin_unless_asked(self):
        self.client.post(BULK_PHONE, {"ids": self.ids(self.hadi)}, format="json")
        r = self.client.post(BULK_PHONE, {"ids": self.ids(self.hadi)}, format="json")
        self.assertEqual((r.data["done"], r.data["skipped"][0]["reason"]), ([], "Sudah aktif (PIN tidak diubah)"))
        r = self.client.post(BULK_PHONE, {"ids": self.ids(self.hadi), "reset": True}, format="json")
        self.assertEqual([(x["full_name"], x["reset"]) for x in r.data["done"]], [("Hadi", True)])

    def test_no_login_for_people_who_left_or_share_a_number(self):
        Employee.objects.filter(pk=self.edi.pk).update(status="resigned")
        Employee.objects.filter(pk=self.ganda.pk).update(phone="081200000001")            # Hadi's number
        self.client.post(BULK_PHONE, {"ids": self.ids(self.hadi)}, format="json")
        r = self.client.post(BULK_PHONE, {"ids": self.ids(self.edi, self.ganda)}, format="json")
        reasons = {x["full_name"]: x["reason"] for x in r.data["skipped"]}
        self.assertEqual(reasons["Edi"], "Sudah keluar")
        self.assertIn("sudah dipakai", reasons["Ganda"])
        self.assertEqual(r.data["done"], [])

    def test_absen_lewat_hp_off(self):
        r = self.client.get(SETTINGS)
        self.assertEqual((r.data["settings"]["phone_clock"], r.data["settings"]["employees"]), (True, 4))
        self.assertEqual(self.client.patch(SETTINGS, {"phone_clock": "maybe"}, format="json").status_code, 400)
        r = self.client.patch(SETTINGS, {"phone_clock": False}, format="json")
        self.assertEqual((r.status_code, r.data["settings"]["phone_clock"]), (200, False))
        self.assertFalse(AttendanceSettings.for_org(self.org).phone_clock)
        self.client.patch(SETTINGS, {"phone_clock": False}, format="json")                # no change, no entry
        self.assertEqual(AuditEntry.objects.filter(organization=self.org, action="attendance.settings").count(), 1)
        # the worker's phone: no Masuk / Pulang, and a tap is refused
        self.client.post(BULK_PHONE, {"ids": self.ids(self.arief)}, format="json")
        self.arief.refresh_from_db()
        self.client.force_authenticate(self.arief.user)
        self.assertIs(self.client.get(TODAY).data["phone_clock"], False)
        r = self.client.post(CLOCK, {"kind": "in"}, format="json")
        self.assertEqual((r.status_code, r.data["code"]), (403, "phone_clock_off"))

    def test_absen_lewat_hp_on_by_default(self):
        self.client.post(BULK_PHONE, {"ids": self.ids(self.arief)}, format="json")
        self.arief.refresh_from_db()
        self.client.force_authenticate(self.arief.user)
        self.assertIs(self.client.get(TODAY).data["phone_clock"], True)
