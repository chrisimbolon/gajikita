"""
G45-3c (29 Des 2026): changed settings read in HR's words in «Riwayat perubahan», also the changes from before: which
tarif, from how much to how much, who was added; never a code name. Made-up people.
"""
import io

from openpyxl import load_workbook

from apps.core.models import AuditEntry
from apps.core.setting_words import DICTS, LISTS, NAMES, label_of, readable
from apps.core.tests.test_g45_3a import LOG, HistoryTests
from apps.leave.hr_views import SETTING_FIELDS
from apps.leave.models import LeaveSettings
from apps.payroll.models import PayrollSettings
from apps.payroll.payrun_views import SettingsSerializer

SETTINGS = "/api/hr/payroll/settings/"


class SettingWordsTests(HistoryTests):
    def save(self, **data):
        r = self.client.patch(SETTINGS, data, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return self.client.get(LOG, {"area": "pengaturan"}).data["entries"][0]

    def said(self, entry):
        return {c["label"]: (c["before"], c["after"]) for c in entry["changes"]}

    def rate(self, **more):
        return {"label": "Hari Fuso", "unit": "hari", "rate": "150000", "source": "produksi", **more}

    def test_every_setting_has_a_name(self):
        """A new setting without a verbose_name would show its code: give it one, or add it to NAMES."""
        for model, fields in ((PayrollSettings, SettingsSerializer().fields), (LeaveSettings, SETTING_FIELDS)):
            for name in fields:
                if name != "updated_at":
                    self.assertNotEqual(label_of(model, name).lower(), name.replace("_", " "), name)
        for name in [*NAMES, *DICTS, *LISTS]:
            PayrollSettings._meta.get_field(name)

    def test_simple_values(self):
        e = self.save(meal_rule="present_day", meal_allowance="25000", jkk_rate="0.0089", breakfast_before="06:30",
                      pph21_enabled=True, overtime_daily_cap_minutes=240)
        self.assertEqual(self.said(e), {
            "Uang makan": ("Tidak ada", "Per hari hadir"), "Nilai uang makan": ("Rp 0", "Rp 25.000"),
            "JKK (kelompok risiko)": ("0,24%", "0,89%"), "Sarapan jika masuk sebelum jam": ("07:00", "06:30"),
            "Hitung PPh 21 di slip": ("Tidak", "Ya"),
            "Batas lembur per hari kerja saat setujui massal (menit)": ("(kosong)", "240")})
        self.assertIn(" dan 2 lainnya", e["summary"])
        self.assertNotIn("_", e["summary"])

    def test_a_tarif(self):
        andi = str(self.andi.pk)
        e = self.save(piece_rates=[self.rate(eligible=[andi])])
        self.assertEqual(self.said(e), {"Tarif «Hari Fuso»": ("(belum ada)", "ditambah: Rp 150.000 per hari · Andi Kerja")})
        self.assertEqual(e["summary"], "Pengaturan payroll diubah: Tarif per satuan")
        code = PayrollSettings.objects.get(organization=self.org).piece_rates[0]["code"]
        e = self.save(piece_rates=[self.rate(code=code, rate="175000", ask_tool=True, own_rates={andi: "160000"}, eligible=[andi],
                                             per_day={"unit": "trip", "full_from": "2", "short": "half"})])
        self.assertEqual(self.said(e), {
            "Tarif «Hari Fuso»: tarif": ("Rp 150.000 per hari", "Rp 175.000 per hari"),
            "Tarif «Hari Fuso»: cara hitung": ("Apa adanya", "Mulai 2 trip = 1 hari, kurang = ½ hari"),
            "Tarif «Hari Fuso»: tanya alat / kendaraan": ("Tidak", "Ya"),
            "Tarif «Hari Fuso»: tarif sendiri": ("(kosong)", "Andi Kerja Rp 160.000")})
        e = self.save(piece_rates=[])
        self.assertEqual(self.said(e), {"Tarif «Hari Fuso»": ("Rp 175.000 per hari · Andi Kerja", "(dihapus)")})

    def test_routes(self):
        r = {"label": "Bagi hasil Fuso", "unit": "trip", "source": "bagi_hasil", "share": "30", "fuel_price": "18500",
             "eligible": [str(self.andi.pk)]}
        one = {"name": "Angkut Pasir", "fare": "450000", "liters": "15", "from": ""}
        self.save(piece_rates=[{**r, "routes": [one]}])
        code = PayrollSettings.objects.get(organization=self.org).piece_rates[0]["code"]
        e = self.save(piece_rates=[{**r, "code": code, "share": "35",
                                    "routes": [one, {**one, "fare": "500000", "from": "2027-01-26"}]}])
        self.assertEqual(self.said(e), {
            "Tarif «Bagi hasil Fuso»: bagian karyawan": ("30%", "35%"),
            "Tarif «Bagi hasil Fuso»: rute Angkut Pasir mulai 26-01-2027": ("(belum ada)", "Rp 500.000, 15 L")})

    def test_kasbon_and_slip(self):
        e = self.save(kasbon_requests={"enabled": True, "approver": "atasan_hr", "limit": {"kind": "rp", "value": "500000"}},
                      phone_slips={"enabled": True, "when": "pay_date", "time": "10:00", "since": "2026-11"})
        s = self.said(e)
        self.assertEqual(s["Kasbon dari HP: batas sebulan"], ("(kosong)", "Rp 500.000"))
        self.assertEqual(s["Kasbon dari HP: yang menyetujui"][1], "Atasan, lalu HR")
        self.assertEqual(s["Slip gaji di HP: muncul"][1], "Pada tanggal bayar")
        self.assertEqual(s["Slip gaji di HP: mulai payroll bulan"], ("(kosong)", "Nov 2026"))
        self.assertIn("Kasbon dari HP", e["summary"])
        self.assertIn("Slip gaji di HP", e["summary"])

    def test_leave_settings(self):
        r = self.client.patch("/api/hr/leave/settings/", {"menstrual_leave": False}, format="json")
        self.assertEqual(r.status_code, 200)
        e = self.client.get(LOG, {"area": "pengaturan"}).data["entries"][0]
        self.assertEqual(self.said(e), {"Cuti haid": ("Ya", "Tidak")})

    def test_a_change_from_before_is_readable_in_page_and_excel(self):
        AuditEntry.objects.all().delete()
        AuditEntry.objects.create(organization=self.org, action="payroll.settings", target_type="x", target_id="1",
                                  summary="Pengaturan payroll diubah: phone_slips",
                                  data={"before": {"phone_slips": {}}, "after": {"phone_slips": {"enabled": True}}})
        e = self.client.get(LOG).data["entries"][0]
        self.assertEqual((e["summary"], self.said(e)), ("Pengaturan payroll diubah: Slip gaji di HP",
                                                        {"Slip gaji di HP: ditampilkan": ("(kosong)", "Ya")}))
        ws = load_workbook(io.BytesIO(self.client.get(LOG, {"download": "xlsx"}).content)).active
        self.assertEqual(ws["G5"].value, "Slip gaji di HP: ditampilkan: (kosong) → Ya")

    def test_a_strange_value_never_breaks_the_page(self):
        AuditEntry.objects.all().delete()
        for before, after in (({}, {"piece_rates": "x"}), ({"piece_rates": [{"routes": [3]}]}, {"piece_rates": [{"routes": 5}]}),
                              ({}, {"late_rules": 7}), ({}, {"dulu_ada": 1}), ({}, {"jkk_rate": "abc"}), ([], {}), ({}, {"kasbon_requests": 3})):
            AuditEntry.objects.create(organization=self.org, action="payroll.settings", target_type="x", target_id="1",
                                      summary="lama", data={"before": before, "after": after})
        r = self.client.get(LOG)
        self.assertEqual((r.status_code, len(r.data["entries"])), (200, 7))

    def test_other_entries_are_left_alone(self):
        self.assertIsNone(readable(AuditEntry(action="employee.edit", data={"after": {"x": 1}})))

    def test_names_are_read_once(self):
        for rate in ("1000", "2000", "3000"):
            self.save(piece_rates=[self.rate(rate=rate, eligible=[str(self.andi.pk)])])
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as c:
            self.client.get(LOG, {"area": "pengaturan"})
        self.assertEqual(sum('SELECT "employees_employee"."id", "employees_employee"."full_name"' in q["sql"] for q in c), 1)


for _name in [n for n in dir(HistoryTests) if n.startswith("test_")]:
    if _name not in SettingWordsTests.__dict__:
        setattr(SettingWordsTests, _name, None)
del HistoryTests
