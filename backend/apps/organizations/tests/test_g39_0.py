"""
G39-0 (23 Des 2026) — Akses pengguna: a staff role is Tidak / Lihat / Ubah per area (organizations/access.py).
Without a role a Staf HR keeps the built-in «Staf HR (tanpa uang)» = G38-1..3 (test_g38_1 checks every screen).
Made-up people: test_g38_1's PT Contoh Beton (Rina Staf is the staff login, Andi Kerja a worker).
"""
from django.test import SimpleTestCase

from apps.employees import hr_urls
from apps.organizations import access
from apps.organizations.models import AccessRole, Organization, OrganizationMembership
from apps.organizations.tests import test_g38_1 as g38
from apps.sites.models import Shift

HR = "/api/hr/"
MINE = "/api/organizations/mine/"


class CatalogTests(SimpleTestCase):
    def test_every_area_and_screen_is_real(self):
        names = {p.name for p in hr_urls.urlpatterns if getattr(p, "name", None)}
        self.assertFalse(set(access.URL_AREAS) - names, set(access.URL_AREAS) - names)
        areas = {a.key for a in access.AREAS}
        for spec in access.URL_AREAS.values():
            for a in (spec.values() if isinstance(spec, dict) else [spec]):
                self.assertIn(a, areas)
        for key, (name, levels) in access.TEMPLATES.items():
            self.assertEqual(set(levels), areas, key)
            for a in access.AREAS:
                self.assertIn(levels[a.key], a.levels, (key, a.key))

    def test_money_and_users_are_never_an_area(self):
        for name in access.URL_AREAS:
            for word in ("payroll", "loan", "kasbon", "slip", "member", "law", "bpjs", "tax", "pph"):
                self.assertNotIn(word, name)

    def test_unknown_values_fall_back(self):
        got = access.clean({"cuti": "none", "ringkasan": "edit", "nope": "edit", "absensi": "maybe"})
        self.assertEqual((got["cuti"], got["ringkasan"], got["absensi"]), ("none", "view", "edit"))
        self.assertEqual(access.clean(None), access.TEMPLATES[access.STAF_HR][1])
        self.assertEqual(access.clean("garbage")["karyawan_detail"], "edit")


class RoleTests(g38.StaffHrTests):
    def role(self, **levels):
        r = AccessRole.objects.create(organization=self.org, name="Peran uji", levels=levels)
        OrganizationMembership.objects.filter(user__email="rina@contoh.id").update(access_role=r)
        return r

    def test_without_a_role_nothing_changes(self):
        self.staff()
        r = self.client.get(MINE)
        self.assertEqual(r.data["access"], access.TEMPLATES[access.STAF_HR][1])
        self.assertEqual(r.data["access_role"], "Staf HR (tanpa uang)")
        self.assertEqual(self.client.get(f"{HR}employees/{self.andi.pk}/").status_code, 200)

    def test_detail_tidak_keeps_the_list_without_personal_data(self):
        self.staff()
        self.role(karyawan_detail="none")
        r = self.client.get(f"{HR}employees/")
        self.assertEqual(r.status_code, 200)
        andi = next(e for e in r.data["employees"] if e["full_name"] == "Andi Kerja")
        self.assertEqual((andi["employee_no"], andi["phone"], andi["email"]), ("K02", "", ""))
        self.assertNotIn("081277770002", self.text(r))
        d = self.client.get(f"{HR}employees/{self.andi.pk}/")
        self.assertEqual(d.status_code, 403)
        self.assertIn("Akses pengguna", str(d.data))
        self.assertEqual(self.client.post(f"{HR}employees/", {"employee_no": "K77", "full_name": "Baru"},
                                          format="json").status_code, 403)
        self.assertEqual(self.client.get(MINE).data["access"]["karyawan_detail"], "none")

    def test_lihat_reads_and_tidak_closes(self):
        self.staff()
        self.role(tinjau="view", cuti="none")
        self.assertNotEqual(self.client.get(f"{HR}attendance/review/").status_code, 403)
        r = self.client.post(f"{HR}attendance/days/{self.day.pk}/decide/", {}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("hanya bisa melihat", str(r.data))
        self.assertEqual(self.client.get(f"{HR}leave/").status_code, 403)
        self.assertNotEqual(self.client.get(f"{HR}attendance/daily/").status_code, 403)   # absensi: still Ubah

    def test_ubah_opens_a_screen_that_was_hr_only(self):
        self.staff()
        self.assertEqual(self.client.post(f"{HR}shifts/", {"name": "Malam"}, format="json").status_code, 403)
        self.role(shift="edit")
        r = self.client.post(f"{HR}shifts/", {"name": "Malam", "start_time": "20:00", "end_time": "05:00",
                                              "grace_minutes": 10, "working_days": "123456"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertTrue(Shift.objects.filter(organization=self.org, name="Malam").exists())

    def test_no_role_opens_money_or_users(self):
        self.staff()
        self.role(**{a.key: a.levels[-1] for a in access.AREAS})                  # everything at its highest
        self.assertEqual(self.client.get(g38.base.HR_SCREEN).status_code, 403)
        self.assertEqual(self.client.get(g38.base.MEMBERS).status_code, 403)
        r = self.client.get(f"{HR}employees/")
        for s in ("4321987", "778899001122", "3201999988887777"):
            self.assertNotIn(s, self.text(r))

    def test_another_companys_role_is_ignored(self):
        self.staff()
        other = Organization.objects.exclude(pk=self.org.pk).first() or Organization.objects.create(name="PT Lain")
        r = AccessRole.objects.create(organization=other, name="Lain", levels={"cuti": "none"})
        OrganizationMembership.objects.filter(user__email="rina@contoh.id").update(access_role=r)
        self.assertNotEqual(self.client.get(f"{HR}leave/").status_code, 403)


for _name in [n for n in dir(g38.StaffHrTests) if n.startswith("test_")]:                # they run in test_g38_1
    setattr(RoleTests, _name, None)
