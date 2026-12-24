"""
G39-1 (23 Des 2026) — Pengaturan → Akses pengguna and the role picker in Pengguna.
Made-up people: test_g38_1's PT Contoh Beton (Budi Pemilik, Rina Staf the staff login, Andi Kerja a worker).
"""
from apps.core.models import AuditEntry
from apps.organizations import access
from apps.organizations.models import AccessRole, OrganizationMembership
from apps.organizations.tests import test_g38_1 as g38

ACCESS = "/api/organizations/access/"
ROLES = ACCESS + "roles/"
HR = "/api/hr/"


class AccessPageTests(g38.StaffHrTests):
    def owner(self):
        self.login(g38.base.OWNER["email"], g38.base.OWNER["password"])

    def rina_login(self):                   # G39-1a: self.rina is her employee record (test_g38_1)
        return OrganizationMembership.objects.get(user__email="rina@contoh.id")

    def test_the_page_shows_the_builtin_role_as_today(self):
        member = self.add_staff(self.rina.pk)["member"]
        r = self.client.get(ACCESS)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["can_edit"])
        first = r.data["roles"][0]
        self.assertEqual((first["key"], first["name"], first["builtin"]), ("bawaan", "Staf HR (tanpa uang)", True))
        self.assertEqual(first["levels"], access.TEMPLATES[access.STAF_HR][1])
        self.assertEqual(first["people"], ["Rina Staf"])
        self.assertEqual(len(r.data["areas"]), len(access.AREAS))
        self.assertEqual(member["access_role"], {"key": "bawaan", "name": "Staf HR (tanpa uang)"})
        self.assertFalse(AccessRole.objects.exists())                       # reading writes nothing

    def test_anthony_sets_detail_karyawan_to_tidak(self):
        self.staff()
        self.owner()
        r = self.client.patch(ROLES + "bawaan/", {"levels": {"karyawan_detail": "none"}}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["roles"][0]["levels"]["karyawan_detail"], "none")
        role = AccessRole.objects.get(is_default=True)
        self.assertEqual(role.name, "Staf HR (tanpa uang)")
        entry = AuditEntry.objects.filter(action="access.role").latest("created_at")
        self.assertIn("Detail karyawan Ubah → Tidak", entry.summary)
        self.login("rina@contoh.id", g38.STAFF_PASSWORD)
        self.assertEqual(self.client.get(f"{HR}employees/{self.andi.pk}/").status_code, 403)
        self.assertEqual(self.client.get(f"{HR}employees/").status_code, 200)
        self.assertEqual(self.client.get("/api/organizations/mine/").data["access"]["karyawan_detail"], "none")
        self.assertEqual(self.client.get(ACCESS).status_code, 403)                    # never for a staff login
        self.assertEqual(self.client.patch(ROLES + "bawaan/", {"levels": {"karyawan_detail": "edit"}},
                                           format="json").status_code, 403)

    def test_wrong_input_changes_nothing(self):
        for body in ({"levels": {"ringkasan": "edit"}}, {"levels": {"nope": "view"}}, {"levels": "x"},
                     {"name": ""}, {"name": "x" * 61}):
            self.assertEqual(self.client.patch(ROLES + "bawaan/", body, format="json").status_code, 400, body)
        self.assertFalse(AccessRole.objects.exists())
        self.assertEqual(self.client.patch(ROLES + "1234/", {"name": "A"}, format="json").status_code, 404)

    def test_a_role_from_a_template_given_and_taken_back(self):
        self.staff()
        self.owner()
        r = self.client.post(ROLES, {"template": "staf_absensi"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        key = r.data["key"]
        self.assertEqual(self.client.post(ROLES, {"template": "staf_absensi"}, format="json").status_code, 400)  # name
        self.assertEqual(self.client.post(ROLES, {"template": "x"}, format="json").status_code, 400)
        m = self.client.patch(f"{g38.base.MEMBERS}{self.rina_login().pk}/", {"action": "set_access_role", "access_role": key},
                              format="json")
        self.assertEqual(m.status_code, 200, m.data)
        self.assertEqual(m.data["member"]["access_role"]["name"], "Staf Absensi")
        self.login("rina@contoh.id", g38.STAFF_PASSWORD)
        self.assertEqual(self.client.get(f"{HR}production/").status_code, 403)        # Staf Absensi: no Produksi
        self.owner()
        page = self.client.get(ACCESS).data
        self.assertEqual(next(x for x in page["roles"] if x["key"] == key)["people"], ["Rina Staf"])
        self.assertEqual(self.client.delete(ROLES + key + "/").status_code, 200)
        self.assertIsNone(self.rina_login().access_role_id)                                 # back to the built-in one
        self.assertEqual(self.client.delete(ROLES + "bawaan/").status_code, 400)
        self.login("rina@contoh.id", g38.STAFF_PASSWORD)
        self.assertNotEqual(self.client.get(f"{HR}production/").status_code, 403)

    def test_picker_refuses_other_roles_and_other_people(self):
        self.staff()
        self.owner()
        bad = self.client.patch(f"{g38.base.MEMBERS}{self.rina_login().pk}/", {"action": "set_access_role",
                                                                          "access_role": "nope"}, format="json")
        self.assertEqual(bad.status_code, 400)
        mine = OrganizationMembership.objects.get(user__email=g38.base.OWNER["email"])
        self.assertEqual(self.client.patch(f"{g38.base.MEMBERS}{mine.pk}/", {"action": "set_access_role"},
                                           format="json").status_code, 400)                # own account
        roles = self.client.get(g38.base.MEMBERS).data["access_roles"]
        self.assertEqual(roles[0], {"key": "bawaan", "name": "Staf HR (tanpa uang)"})


for _name in [n for n in dir(g38.StaffHrTests) if n.startswith("test_")]:                # they run in test_g38_1
    setattr(AccessPageTests, _name, None)
