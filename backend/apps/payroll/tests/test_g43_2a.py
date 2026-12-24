"""
G43-2a (24 Des 2026): «Bagi hasil kendaraan» — (fares of the driver's trips - fuel put in) x share%, uang makan per
day with a trip (a «Hari kerja» rate counting it) where HR may add a day without a trip («klaim uang makan»).

The numbers are Ismet's real «Gaji Ismet 1126» (Fuso BP 9325 TU, 26 Okt - 25 Nov 2026): 23 trip = Rp 14.000.000,
solar 497 L x 18.500 = 9.194.500, kotor 4.805.500 x 30% = 1.441.650, uang makan 10 hari x 25.000 = 250.000. They are
moved one month back, because the made-up company (test_item_grid's PT Contoh Item, "today" 26 Okt 2026) has its
open payroll for 26 Sep - 25 Okt. Budi plays Ismet.
"""
import io
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.payroll import piece_rates as P
from apps.payroll.models import FuelFill, PayRun, PayRunLine, ProductionEntry
from apps.payroll.production import count_period, count_shares, share_warnings
from apps.payroll.tests import test_item_grid as base

SETTINGS = "/api/hr/payroll/settings/"
HR = "/api/hr/production/"
A = "11111111-1111-4111-8111-111111111111"
PASIR, BATU, ISI = "angkut_pasir_pt_tni_dkcb", "angkut_batu_3_4_pt_gmp_dkcb", "pindah_barang_pt_isi_dkcb"
ROUTES = [{"name": "Angkut Pasir (PT TNI - DKCB)", "fare": "450.000", "liters": "15", "from": ""},
          {"name": "Angkut Batu 3/4 (PT GMP - DKCB)", "fare": "950000", "liters": "35", "from": ""},
          {"name": "Pindah barang (PT ISI - DKCB)", "fare": "600000", "liters": "25", "from": ""}]
# Ismet, November 2026, one month back: (date, route, trips) and (date, liters)
TRIPS = [(date(2026, 9, 28), PASIR, 3), (date(2026, 9, 29), PASIR, 3), (date(2026, 9, 30), PASIR, 4),
         (date(2026, 10, 1), PASIR, 4), (date(2026, 10, 6), PASIR, 1), (date(2026, 10, 16), ISI, 1),
         (date(2026, 10, 20), BATU, 2), (date(2026, 10, 21), BATU, 1), (date(2026, 10, 23), BATU, 2),
         (date(2026, 10, 24), BATU, 2)]
FILLS = [(date(2026, 9, 26), 80), (date(2026, 9, 28), 25), (date(2026, 9, 29), 25), (date(2026, 9, 30), 45),
         (date(2026, 10, 1), 60), (date(2026, 10, 2), 60), (date(2026, 10, 20), 72), (date(2026, 10, 21), 25),
         (date(2026, 10, 23), 35), (date(2026, 10, 24), 70)]


def rates_json(ismet, routes=None):
    return [
        {"label": "Bagi hasil Fuso", "unit": "trip", "source": "bagi_hasil", "share": "30", "fuel_price": "18.500",
         "eligible": [ismet], "ask_tool": True, "routes": routes or ROUTES},
        {"label": "Uang makan harian", "unit": "hari", "rate": "25000", "source": "hari_kerja", "eligible": [ismet],
         "from_codes": ["bagi_hasil_fuso"]},
    ]


class ShareRuleTests(SimpleTestCase):
    def test_the_rate_is_read_and_checked(self):
        fuso, makan = P.parse_rates(rates_json(A))
        self.assertEqual((fuso.shared, fuso.from_production, fuso.made, fuso.share, fuso.fuel_price, fuso.rate),
                         (True, True, True, Decimal("30.00"), Decimal("18500.00"), Decimal("0.00")))
        self.assertEqual(fuso.route_list(), [(PASIR, "Angkut Pasir (PT TNI - DKCB)"),
                                             (BATU, "Angkut Batu 3/4 (PT GMP - DKCB)"), (ISI, "Pindah barang (PT ISI - DKCB)")])
        self.assertEqual(fuso.as_json()["routes"][0], {"code": PASIR, "name": "Angkut Pasir (PT TNI - DKCB)",
                                                       "fare": "450000.00", "liters": "15.00", "from": ""})
        newer = P.parse_rates(rates_json(A, ROUTES + [{"name": "Angkut Pasir (PT TNI - DKCB)", "fare": "500000",
                                                        "liters": "15", "from": "2026-12-01"}]))[0]
        self.assertEqual((newer.route_on(PASIR, date(2026, 11, 30)).fare, newer.route_on(PASIR, date(2026, 12, 1)).fare),
                         (Decimal("450000.00"), Decimal("500000.00")))                  # old trips keep the old fare
        self.assertIsNone(newer.route_on("lain", date(2026, 12, 1)))
        self.assertEqual((fuso.share_of(Decimal("4805500")), fuso.share_of(Decimal("-1"))), (Decimal("1441650"), 0))
        self.assertIn("from_codes", makan.as_json())
        bad = [({"share": "0"}, "dalam persen"), ({"share": "101"}, "dalam persen"), ({"fuel_price": ""}, "harga solar"),
               ({"routes": []}, "paling sedikit satu rute"), ({"routes": [{**ROUTES[0], "fare": "0"}]}, "ongkos per trip"),
               ({"routes": [{**ROUTES[0], "name": ""}]}, "belum diberi nama"),
               ({"routes": [ROUTES[0], {**ROUTES[0], "fare": "500000"}]}, "ada dua kali"),
               ({"routes": [{**ROUTES[0], "from": "31-12-2026"}]}, "berlaku mulai"),
               ({"own_rates": {A: "1"}}, "tidak memakai tarif sendiri"),
               ({"per_day": {"unit": "rit", "full_from": "2"}}, "Jadi hari")]
        for change, words in bad:
            with self.assertRaises(P.RateError) as e:
                P.parse_rates([{**rates_json(A)[0], **change}])
            self.assertIn(words, str(e.exception), change)

    def test_ismet_november_is_worked_out_exactly(self):
        fuso, makan = P.parse_rates(rates_json(A))
        rates = {"bagi_hasil_fuso": fuso, "uang_makan_harian": makan}
        trips = [(A, "bagi_hasil_fuso", r, d, Decimal(q)) for d, r, q in TRIPS]
        fills = [(A, "bagi_hasil_fuso", Decimal(l), Decimal("18500")) for _, l in FILLS]
        s = count_shares(rates, trips, fills)[(A, "bagi_hasil_fuso")]
        self.assertEqual((s.trips, s.fares, s.fuel_liters, s.fuel_cost, s.net, s.amount, s.route_liters),
                         (Decimal("23.00"), Decimal("14000000"), Decimal("497.00"), Decimal("9194500"),
                          Decimal("4805500"), Decimal("1441650"), Decimal("495.00")))   # his sheet, to the rupiah
        self.assertEqual(share_warnings(fuso, s), [])
        poor = count_shares(rates, trips[:1], [(A, "bagi_hasil_fuso", Decimal("80"), Decimal("18500"))])
        p = poor[(A, "bagi_hasil_fuso")]
        self.assertEqual((p.net, p.amount), (Decimal("-130000"), Decimal("0")))          # never below 0
        self.assertIn("bagian karyawan 0", share_warnings(fuso, p)[0])
        lost = count_shares(rates, [(A, "bagi_hasil_fuso", "rute_lama", date(2026, 10, 1), Decimal("1"))], [])
        self.assertIn("tidak ada ongkosnya", share_warnings(fuso, lost[(A, "bagi_hasil_fuso")])[0])

    def test_meal_days_follow_trips_and_hr(self):
        fuso, makan = P.parse_rates(rates_json(A))
        rates = {"bagi_hasil_fuso": fuso, "uang_makan_harian": makan}
        day_totals = {(A, "bagi_hasil_fuso", d): Decimal(q) for d, _, q in TRIPS}
        self.assertEqual(count_period(rates, day_totals, {})[(A, "uang_makan_harian")].quantity, Decimal("10.00"))
        fixes = {(A, "uang_makan_harian", date(2026, 10, 2)): Decimal("1"),            # «klaim uang makan», no trip
                 (A, "uang_makan_harian", date(2026, 10, 6)): Decimal("0")}            # a trip day taken away
        self.assertEqual(count_period(rates, day_totals, fixes)[(A, "uang_makan_harian")].quantity, Decimal("10.00"))
        fixes.pop((A, "uang_makan_harian", date(2026, 10, 6)))
        self.assertEqual(count_period(rates, day_totals, fixes)[(A, "uang_makan_harian")].quantity, Decimal("11.00"))


class ShareTests(base.ItemGridTests):
    def setUp(self):
        super().setUp()
        self.ismet_line = self.budi
        self.ismet = Employee.objects.get(employee_no="I-2")
        self.other = Employee.objects.get(employee_no="I-1")
        self.set_rates(rates_json(str(self.ismet.pk)))

    # ── helpers ──
    def set_rates(self, rates):
        r = self.client.patch(SETTINGS, {"piece_rates": rates}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def trip(self, d, route, trips, status=201, **extra):
        body = {"code": "bagi_hasil_fuso", "date": d.isoformat(), "employee": str(self.ismet.pk), "quantity": str(trips),
                "route": route, "tool": "Fuso BP 9325 TU", **extra}
        r = self.client.post(HR, body, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def fill(self, d, liters, status=201, **extra):
        body = {"code": "bagi_hasil_fuso", "date": d.isoformat(), "employee": str(self.ismet.pk), "liters": str(liters),
                "tool": "Fuso BP 9325 TU", **extra}
        r = self.client.post(f"{HR}fuel/", body, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def record_ismet(self):
        for d, route, q in TRIPS:
            self.trip(d, route, q)
        for d, liters in FILLS:
            self.fill(d, liters)

    def lines(self):
        result = PayRunLine.objects.get(pk=self.ismet_line).result
        return {e["code"]: e for e in result["earnings"]}, result["warnings"]

    def day_fix(self, status=200, **body):
        data = {"code": "uang_makan_harian", "employee": str(self.ismet.pk), "date": "2026-10-02", **body}
        r = self.client.post(f"{HR}day-fix/", data, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    # ── tests ──
    def test_ismet_from_trips_and_fuel_to_the_slip(self):
        self.record_ismet()
        x = ProductionEntry.objects.get(date=date(2026, 10, 16))
        self.assertEqual((x.route, x.unit, x.tool, x.quantity), (ISI, "trip", "Fuso BP 9325 TU", Decimal("1.00")))
        f = FuelFill.objects.get(date=date(2026, 10, 20))
        self.assertEqual((f.liters, f.price), (Decimal("72.00"), Decimal("18500.00")))      # the price from Pengaturan
        mine, warnings = self.lines()
        share = mine["bagi_hasil_fuso"]
        self.assertEqual((share["label"], share["quantity"], share["unit"], share["amount"]),
                         ("Bagi hasil Fuso (30% × 4.805.500)", "23.00", "trip", "1441650"))
        self.assertEqual((mine["uang_makan_harian"]["quantity"], mine["uang_makan_harian"]["amount"]), ("10.00", "250000"))
        self.assertFalse([w for w in warnings if "Bagi hasil" in w])

        j = next(j for j in self.client.get(HR, {"month": "2026-10"}).data["jenis"] if j["code"] == "bagi_hasil_fuso")
        self.assertEqual((j["shared"], j["unit"], [r["code"] for r in j["routes"]], j["total_amount"]),
                         (True, "trip", [PASIR, BATU, ISI], "1441650"))
        g = self.client.get(self.url).data                                                  # Item manual: read-only
        row = next(r for r in g["rows"] if r["line"] == self.ismet_line)
        self.assertEqual((row["cells"]["bagi_hasil_fuso"], row["qty"]["bagi_hasil_fuso"]), ("1441650.00", "23.00"))
        self.assertNotIn("bagi_hasil_fuso", row["rate_used"])

        p = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.ismet.pk)}).data["person"]
        s = next(s for s in p["summary"] if s["code"] == "bagi_hasil_fuso")
        self.assertEqual((s["fares_amount"], s["fuel_amount"], s["net_amount"], s["amount"], s["fuel_liters"],
                          s["route_liters"], s["share"]),
                         ("14000000", "9194500", "4805500", "1441650", "497.00", "495.00", "30.00"))
        self.assertEqual((len(p["fuel"]), p["fuel"][0]["liters"], p["fuel"][0]["amount"]), (10, "80.00", "1480000"))
        self.assertEqual(p["total_amount"], "1691650")                                      # 1.441.650 + 250.000

        r = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.ismet.pk), "download": "xlsx"})
        rows = [[c for c in r if c is not None] for r in load_workbook(io.BytesIO(r.content)).active.iter_rows(values_only=True)]
        report = {x[0]: x[1:] for x in rows if x and isinstance(x[0], str)}
        self.assertEqual((report["Total ongkos (23 trip)"], report["Total BBM (497 L)"], report["Penghasilan kotor"]),
                         ([14000000], [-9194500], [4805500]))
        self.assertEqual(report["Bagi hasil Fuso"][-1], 1441650)
        self.assertIn("Isi solar", report)

    def test_routes_and_fuel_are_checked(self):
        self.assertIn("Pilih rutenya", self.trip(date(2026, 10, 1), "", 1, status=400)["message"])
        self.assertIn("Pilih rutenya", self.trip(date(2026, 10, 1), "rute_lain", 1, status=400)["message"])
        self.set_rates(rates_json(str(self.ismet.pk), ROUTES + [
            {"name": "Angkut Tetrapod (DKCB - Lagoi)", "fare": "600000", "liters": "27", "from": "2026-10-10"},
            {"name": "Angkut Pasir (PT TNI - DKCB)", "fare": "500000", "liters": "15", "from": "2026-10-20"}]))
        self.assertIn("baru berlaku mulai 10-10-2026",
                      self.trip(date(2026, 10, 9), "angkut_tetrapod_dkcb_lagoi", 1, status=400)["message"])
        self.trip(date(2026, 10, 19), PASIR, 1)
        self.trip(date(2026, 10, 21), PASIR, 1)                                              # the new fare
        self.assertEqual(self.lines()[0]["bagi_hasil_fuso"]["amount"], "285000")             # (450.000 + 500.000) x 30%
        r = self.client.post(f"{HR}day/", {"code": "bagi_hasil_fuso", "date": "2026-10-01",
                                           "rows": [{"employee": str(self.ismet.pk), "quantity": "2"}]}, format="json")
        self.assertIn("dengan rute", r.data["message"])

        self.assertIn("lebih dari 0", self.fill(date(2026, 10, 1), 0, status=400)["message"])
        self.assertIn("tidak ada di daftar", self.fill(date(2026, 10, 1), 10, status=400,
                                                        employee=str(self.other.pk))["message"])
        self.assertIn("belum lewat", self.fill(date(2026, 10, 27), 10, status=400)["message"])
        fid = self.fill(date(2026, 10, 2), 10, price="20.000")["id"]                         # its own price
        self.assertEqual(FuelFill.objects.get(pk=fid).price, Decimal("20000.00"))
        self.assertEqual(self.lines()[0]["bagi_hasil_fuso"]["amount"], "225000")             # (950.000 - 200.000) x 30%
        self.assertEqual(self.client.delete(f"{HR}fuel/{fid}/").status_code, 200)
        self.assertEqual(self.lines()[0]["bagi_hasil_fuso"]["amount"], "285000")
        self.assertEqual(AuditEntry.objects.filter(action__in=["payroll.fuel_add", "payroll.fuel_delete"]).count(), 2)
        PayRun.objects.filter(organization=self.org).update(status=PayRun.Status.LOCKED)
        self.assertIn("dikunci", self.fill(date(2026, 10, 2), 10, status=400)["message"])

    def test_hr_adds_a_meal_day_without_a_trip(self):
        self.record_ismet()
        self.assertIn("Tulis alasannya", self.day_fix(400, value="1")["message"])
        self.assertIn("atau 0 (tidak dihitung)", self.day_fix(400, value="0,5", reason="x")["message"])
        self.assertIn("tidak ada di daftar", self.day_fix(400, employee=str(self.other.pk), value="1",
                                                          reason="x")["message"])
        self.assertIn("dihitung 1 hari", self.day_fix(value="1", reason="klaim uang makan, menunggu muatan")["message"])
        self.assertEqual(self.lines()[0]["uang_makan_harian"]["quantity"], "11.00")
        p = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.ismet.pk)}).data["person"]
        added = next(d for d in p["days"] if d["code"] == "uang_makan_harian" and d["date"] == "2026-10-02")
        self.assertEqual((added["rule"], added["value"], added["fix"]["reason"]),
                         ("0.00", "1.00", "klaim uang makan, menunggu muatan"))
        self.assertIn("kembali ke aturan", self.day_fix(value="")["message"])               # no reason needed
        self.assertEqual(self.lines()[0]["uang_makan_harian"]["quantity"], "10.00")
        self.day_fix(date="2026-10-06", value="0", reason="tidak makan di lokasi")          # a trip day taken away
        self.assertEqual(self.lines()[0]["uang_makan_harian"]["quantity"], "9.00")

    def test_fuel_dearer_than_the_fares_pays_nothing_and_says_so(self):
        self.trip(date(2026, 10, 1), PASIR, 1)
        self.fill(date(2026, 10, 1), 30)                                                     # 555.000 > 450.000
        mine, warnings = self.lines()
        self.assertNotIn("bagi_hasil_fuso", mine)
        self.assertEqual(mine["uang_makan_harian"]["amount"], "25000")                       # the day still counts
        self.assertTrue(any("ongkos 450.000 − solar 555.000 = -105.000; bagian karyawan 0" in w for w in warnings),
                        warnings)


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:
    setattr(ShareTests, _name, None)
