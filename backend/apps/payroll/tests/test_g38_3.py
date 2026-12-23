"""
G38-3 (23 Des 2026): Staf HR reads Ringkasan, Produksi, Lokasi, Shift and Pengaturan cuti; changing them stays with HR,
and no rupiah reaches her (rates, amounts, the overtime money on Ringkasan).
Made-up people: test_g26_2's PT Contoh Item (Feny the operator, Riduan entitled to "Bongkar Semen" at Rp 200.000/truk).
"""
import json
from decimal import Decimal

from apps.authentication.models import CustomUser
from apps.organizations.models import OrganizationMembership
from apps.payroll.tests import test_g26_2 as base
from apps.sites.models import Site

HR = "/api/hr/"


class StaffReadsTests(base.ProductionTests):
    def setUp(self):
        super().setUp()
        self.staf = CustomUser.objects.create_user(email="staf@item.id", password="Staf-Item-2026", full_name="Staf Item")
        OrganizationMembership.objects.create(organization=self.feny.organization, user=self.staf, role="staff",
                                              employee=self.feny)

    def as_staff(self):
        self.client.force_authenticate(self.staf)

    def text(self, r):
        return json.dumps(r.data, default=str)

    def test_produksi_quantities_without_rupiah(self):
        self.enter()
        self.as_(self.hr)
        hr = self.client.get(HR + "production/?month=2026-10").data
        self.assertIn("200000", str(hr["jenis"][0]["rate"]))                     # HR sees the money (the test is real)
        self.assertTrue(any(Decimal(p["amount"]) == 400000 for p in hr["jenis"][0]["people"]))
        self.as_staff()
        r = self.client.get(HR + "production/?month=2026-10")
        self.assertEqual(r.status_code, 200)
        j = r.data["jenis"][0]
        self.assertEqual((j["label"], Decimal(j["total_quantity"])), ("Bongkar Semen", 2))
        self.assertNotIn("rate", j)
        self.assertNotIn("total_amount", j)
        self.assertNotIn("amount", j["people"][0])
        self.assertFalse(any(x["can_delete"] for x in j["entries"]))
        for s in ("200000", "400000", "Rp"):
            self.assertNotIn(s, self.text(r))
        body = {"code": "bongkar_semen", "date": "2026-10-21", "employee": str(self.riduan.pk), "quantity": "1"}
        self.assertEqual(self.client.post(HR + "production/", body, format="json").status_code, 403)
        self.assertEqual(self.client.post(HR + "production/day/", {}, format="json").status_code, 403)
        entry = r.data["jenis"][0]["entries"][0]["id"]
        self.assertEqual(self.client.delete(HR + f"production/{entry}/").status_code, 403)

    def test_ringkasan_without_overtime_money(self):
        self.as_(self.hr)
        self.assertIn("amount", self.client.get(HR + "summary/").data["overtime"])
        self.as_staff()
        r = self.client.get(HR + "summary/")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("amount", r.data["overtime"])
        self.assertIn("minutes", r.data["overtime"])
        self.assertNotIn("Rp", self.text(r))

    def test_lokasi_shift_and_cuti_rules_are_read_only(self):
        site = Site.objects.filter(organization=self.feny.organization).first() \
            or Site.objects.create(organization=self.feny.organization, name="Kantor Item")
        self.as_staff()
        for url in (f"sites/{site.pk}/", "sites/", "shifts/", "leave/settings/", "leave/annual/"):
            self.assertEqual(self.client.get(HR + url).status_code, 200, url)
        self.assertEqual(self.client.patch(HR + f"sites/{site.pk}/", {"name": "X"}, format="json").status_code, 403)
        self.assertEqual(self.client.post(HR + f"sites/{site.pk}/pin/", {}, format="json").status_code, 403)
        self.assertEqual(self.client.patch(HR + "leave/settings/", {}, format="json").status_code, 403)
        self.assertEqual(self.client.post(HR + "leave/annual/rule/", {}, format="json").status_code, 403)
        self.assertEqual(self.client.post(HR + "leave/annual/opening/", {}, format="json").status_code, 403)
        self.assertEqual(self.client.post(HR + "shifts/", {}, format="json").status_code, 403)
        site.refresh_from_db()
        self.assertNotEqual(site.name, "X")


for _name in [n for n in dir(base.ProductionTests) if n.startswith("test_")]:             # they run in test_g26_2
    setattr(StaffReadsTests, _name, None)
