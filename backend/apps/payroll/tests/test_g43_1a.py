"""
G43-1a (24 Des 2026): "Dicatat per hari" for everyone — «Jadi hari» (2 trip = 1 hari, 1 trip = ½ hari), the vehicle
or machine of each entry, a person's own rate, «Hari kerja dari catatan harian», and HR counting one date by hand.

The numbers are Basri's real Rekapan Supir Cadangan for November 2026 (26 Okt - 25 Nov): 21 trip = 7,5 hari x 175.000
= 1.312.500 and 27 jam x 35.000 = 945.000, total 2.257.500. They are moved one month back here, because the made-up
company (test_item_grid's PT Contoh Item, "today" 26 Okt 2026) has its open payroll for 26 Sep - 25 Okt. Budi plays
Basri; Andi plays an operator paid by the hour at his own rate with uang makan per hari kerja.
"""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.payroll import piece_rates as P
from apps.payroll.models import PayRun, PayRunLine, ProductionDayFix, ProductionEntry
from apps.payroll.production import count_period, parse_day_value
from apps.payroll.tests import test_item_grid as base

SETTINGS = "/api/hr/payroll/settings/"
HR = "/api/hr/production/"
A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
FUSO, JAM = "Fuso BP 8850 BU", "XCMG XE75DA"
# Basri, November 2026, one month back: (date, trips) and (date, hours)
TRIPS = [(date(2026, 9, 28), "2"), (date(2026, 9, 29), "4"), (date(2026, 9, 30), "4"), (date(2026, 10, 1), "4"),
         (date(2026, 10, 16), "1"), (date(2026, 10, 20), "1"), (date(2026, 10, 21), "1"), (date(2026, 10, 23), "2"),
         (date(2026, 10, 24), "2")]
HOURS = [(date(2026, 10, 4), "3"), (date(2026, 10, 5), "4"), (date(2026, 10, 6), "4"), (date(2026, 10, 17), "4"),
         (date(2026, 10, 19), "4"), (date(2026, 10, 25), "8")]


def rates_json(budi, andi):
    return [
        {"label": "Hari Fuso", "unit": "hari", "rate": "175000", "source": "produksi", "eligible": [budi],
         "per_day": {"unit": "trip", "full_from": "2", "short": "half"}, "ask_tool": True},
        {"label": "Jam alat berat", "unit": "jam", "rate": "35000", "source": "produksi", "eligible": [budi, andi],
         "ask_tool": True, "own_rates": {andi: "20.000", budi: ""}},
        {"label": "Uang makan harian", "unit": "hari", "rate": "25000", "source": "hari_kerja", "eligible": [andi],
         "from_codes": ["jam_alat_berat"]},
    ]


class DayRuleTests(SimpleTestCase):
    def test_the_options_are_read_and_checked(self):
        hari, jam, makan = P.parse_rates(rates_json(A, B))
        self.assertEqual((hari.per_day, hari.ask_tool, hari.entry_unit, hari.unit),
                         (P.PerDay("trip", Decimal("2.00"), "half"), True, "trip", "hari"))
        self.assertEqual((jam.per_day, jam.rate_for(B), jam.rate_for(A), jam.entry_unit),
                         (None, Decimal("20000.00"), Decimal("35000.00"), "jam"))           # empty own rate = the rate
        self.assertEqual((makan.counted, makan.made, makan.from_production, makan.from_codes),
                         (True, True, False, ("jam_alat_berat",)))
        self.assertEqual(P.parse_rates(rates_json(A, B))[0].as_json()["per_day"],
                         {"unit": "trip", "full_from": "2.00", "short": "half"})
        old = P.parse_rates([{"label": "Kubikasi TM", "unit": "m3", "rate": "6000"}])[0]   # saved before G43: as before
        self.assertEqual((old.per_day, old.ask_tool, old.own_rates, old.made, old.rate_for(A)),
                         (None, False, (), False, Decimal("6000.00")))
        bad = [
            ({**rates_json(A, B)[0], "per_day": {"unit": "hari", "full_from": "2"}}, "harus beda"),
            ({**rates_json(A, B)[0], "per_day": {"unit": "trip", "full_from": "0"}}, "lebih dari 0"),
            ({**rates_json(A, B)[0], "per_day": {"unit": "trip", "full_from": "2", "short": "nol"}}, "tidak dihitung"),
            ({**rates_json(A, B)[0], "source": "manual"}, "hanya untuk tarif yang dicatat per hari"),
            ({**rates_json(A, B)[1], "own_rates": {"22222222-2222-4222-8222-999999999999": "1"}}, "daftar yang berhak"),
            ({**rates_json(A, B)[1], "own_rates": {B: "-5"}}, "lebih dari 0"),
            ({**rates_json(A, B)[2], "from_codes": []}, "dari catatan harian mana"),
            ({**rates_json(A, B)[2], "operators": [A]}, "tanpa operator"),
        ]
        for row, words in bad:
            rows = [row if r["label"] == row["label"] else r for r in rates_json(A, B)]
            with self.assertRaises(P.RateError) as e:
                P.parse_rates(rows)
            self.assertIn(words, str(e.exception), row)
        with self.assertRaises(P.RateError) as e:                                            # counts a rate that is not daily
            P.parse_rates([rates_json(A, B)[2], {"label": "Jam alat berat", "unit": "jam", "rate": "35000"}])
        self.assertIn("tidak dicatat per hari", str(e.exception))

    def test_basri_november_is_worked_out_exactly(self):
        hari, jam, makan = P.parse_rates(rates_json(A, B))
        rates = {"hari_fuso": hari, "jam_alat_berat": jam, "uang_makan_harian": makan}
        day_totals = {(A, "hari_fuso", d): Decimal(q) for d, q in TRIPS}
        day_totals |= {(A, "jam_alat_berat", d): Decimal(q) for d, q in HOURS}
        out = count_period(rates, day_totals, {})
        fuso, hours = out[(A, "hari_fuso")], out[(A, "jam_alat_berat")]
        self.assertEqual((fuso.recorded, fuso.quantity, len(fuso.days)), (Decimal("21.00"), Decimal("7.50"), 9))
        self.assertEqual((hours.recorded, hours.quantity), (Decimal("27.00"), Decimal("27.00")))
        self.assertEqual(P.amount(fuso.quantity, hari.rate) + P.amount(hours.quantity, jam.rate), Decimal("2257500"))
        self.assertNotIn((A, "uang_makan_harian"), out)                                       # Basri: no uang makan
        out = count_period(rates, day_totals, {(A, "hari_fuso", date(2026, 10, 16)): Decimal("1")})   # HR: 1 trip = 1
        self.assertEqual(out[(A, "hari_fuso")].quantity, Decimal("8.00"))
        self.assertEqual([hari.per_day.value(Decimal(x)) for x in ("0", "1", "1.5", "2", "4")],
                         [Decimal("0"), Decimal("0.5"), Decimal("0.5"), Decimal("1"), Decimal("1")])
        self.assertEqual(hari.per_day.words("hari"), "mulai 2 trip = 1 hari · kurang = ½ hari")
        self.assertEqual([parse_day_value(x) for x in ("1", "0,5", "½", "0", "", "2", "abc")],
                         [Decimal("1"), Decimal("0.5"), Decimal("0.5"), Decimal("0"), None, False, False])

    def test_working_days_count_each_date_once(self):
        hari, jam, makan = P.parse_rates(rates_json(A, B))
        strict = P.PieceRate("hari_fuso", "Hari Fuso", "hari", Decimal("175000"), "produksi", (), (B,),
                             P.PerDay("trip", Decimal("2"), "none"))
        both = P.PieceRate("makan", "Uang makan", "hari", Decimal("25000"), "hari_kerja", (), (B,),
                           from_codes=("hari_fuso", "jam_alat_berat"))
        rates = {"hari_fuso": strict, "jam_alat_berat": jam, "makan": both}
        d1, d2, d3 = date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 3)
        day_totals = {(B, "hari_fuso", d1): Decimal("2"), (B, "jam_alat_berat", d1): Decimal("4"),   # one date, twice
                      (B, "hari_fuso", d2): Decimal("1"),                                          # «tidak dihitung»
                      (B, "jam_alat_berat", d3): Decimal("8"), (A, "jam_alat_berat", d3): Decimal("8")}
        out = count_period(rates, day_totals, {})
        self.assertEqual(out[(B, "makan")].quantity, Decimal("2.00"))                          # d1 and d3, not d2
        self.assertEqual(out[(B, "hari_fuso")].quantity, Decimal("1.00"))
        self.assertNotIn((A, "makan"), out)                                                    # not eligible
        self.assertNotIn((B, "makan"), count_period(rates, day_totals, {}, employee_ids={A}))


class DailyRecordTests(base.ItemGridTests):
    def setUp(self):
        super().setUp()
        self.hr = CustomUser.objects.get(email="hr@item.id")
        self.andi_line_pk, self.basri_line = self.andi, self.budi                      # the payroll lines
        self.andi = Employee.objects.get(employee_no="I-1")
        self.basri = Employee.objects.get(employee_no="I-2")
        r = self.client.patch(SETTINGS, {"piece_rates": rates_json(str(self.basri.pk), str(self.andi.pk))},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)

    # ── helpers ──
    def record(self, code, d, quantity, emp=None, status=201, **extra):
        body = {"code": code, "date": d.isoformat(), "employee": str((emp or self.basri).pk), "quantity": quantity,
                "tool": FUSO if code == "hari_fuso" else JAM, **extra}
        r = self.client.post(HR, body, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def record_basri(self):
        for d, q in TRIPS:
            self.record("hari_fuso", d, q, note="Angkut Pasir Cor (PT TNI - DKCB)")
        for d, q in HOURS:
            self.record("jam_alat_berat", d, q, note="Bawa alat berat, Pek. PT BSP Lobam")

    def lines(self, line_pk):
        result = PayRunLine.objects.get(pk=line_pk).result
        return {e["code"]: e for e in result["earnings"]}

    def fix(self, status=200, **body):
        data = {"code": "hari_fuso", "employee": str(self.basri.pk), "date": "2026-10-16", **body}
        r = self.client.post(f"{HR}day-fix/", data, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    # ── tests ──
    def test_basri_november_from_entries_to_the_slip(self):
        saved = self.client.get(SETTINGS).data["settings"]["piece_rates"]
        self.assertEqual((saved[0]["per_day"]["unit"], saved[1]["own_rates"], saved[2]["from_codes"]),
                         ("trip", {str(self.andi.pk): "20000.00"}, ["jam_alat_berat"]))
        self.record_basri()
        x = ProductionEntry.objects.get(code="hari_fuso", date=date(2026, 9, 28))
        self.assertEqual((x.unit, x.tool, x.quantity), ("trip", FUSO, Decimal("2.00")))      # entered in trips
        mine = self.lines(self.basri_line)
        self.assertEqual((mine["hari_fuso"]["label"], mine["hari_fuso"]["quantity"], mine["hari_fuso"]["unit"],
                          mine["hari_fuso"]["amount"]), ("Hari Fuso (21 trip)", "7.50", "hari", "1312500"))
        self.assertEqual((mine["jam_alat_berat"]["quantity"], mine["jam_alat_berat"]["amount"]), ("27.00", "945000"))
        self.assertEqual(Decimal(mine["hari_fuso"]["amount"]) + Decimal(mine["jam_alat_berat"]["amount"]),
                         Decimal("2257500"))                                                  # his paper rekapan
        self.assertNotIn("uang_makan_harian", mine)

        j = {j["code"]: j for j in self.client.get(HR, {"month": "2026-10"}).data["jenis"]}
        fuso = j["hari_fuso"]
        self.assertEqual((fuso["unit"], fuso["paid_unit"], fuso["rule"], fuso["ask_tool"], fuso["total_amount"]),
                         ("trip", "hari", "mulai 2 trip = 1 hari · kurang = ½ hari", True, "1312500"))
        self.assertEqual([(p["quantity"], p["paid_quantity"], p["amount"]) for p in fuso["people"]],
                         [("21.00", "7.50", "1312500")])
        self.assertEqual(fuso["entries"][0]["tool"], FUSO)

        g = self.client.get(self.url).data                                                  # Item manual: read-only
        cols = {c["code"]: c for c in g["columns"]}
        self.assertTrue(cols["hari_fuso"]["made"] and cols["uang_makan_harian"]["made"])
        row = next(r for r in g["rows"] if r["line"] == self.basri_line)
        self.assertEqual((row["qty"]["hari_fuso"], row["cells"]["hari_fuso"]), ("7.50", "1312500.00"))
        r = self.client.post(self.url, {"cells": [{"line": self.andi_line(), "code": "uang_makan_harian",
                                                    "quantity": "9"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("hari kerja", r.data["message"])

    def andi_line(self):
        return self.andi_line_pk

    def test_own_rate_and_uang_makan_per_working_day(self):
        self.record("jam_alat_berat", date(2026, 10, 5), "8", emp=self.andi)
        self.record("jam_alat_berat", date(2026, 10, 5), "2,5", emp=self.andi)               # same date: one day
        self.record("jam_alat_berat", date(2026, 10, 6), "7,5", emp=self.andi)
        his = self.lines(self.andi_line())
        self.assertEqual((his["jam_alat_berat"]["quantity"], his["jam_alat_berat"]["amount"]), ("18.00", "360000"))
        self.assertEqual((his["uang_makan_harian"]["label"], his["uang_makan_harian"]["quantity"],
                          his["uang_makan_harian"]["amount"]), ("Uang makan harian", "2.00", "50000"))
        x = ProductionEntry.objects.get(employee=self.andi, date=date(2026, 10, 6))
        self.assertEqual(self.client.delete(f"{HR}{x.pk}/").status_code, 200)                 # a day less
        his = self.lines(self.andi_line())
        self.assertEqual((his["uang_makan_harian"]["quantity"], his["uang_makan_harian"]["amount"]), ("1.00", "25000"))
        self.assertIn("tidak ada di daftar", self.record("hari_fuso", date(2026, 10, 7), "2", emp=self.andi,
                                                         status=400)["message"])              # not his rate

    def test_the_vehicle_is_asked_and_the_day_grid_refuses(self):
        self.assertIn("alat / kendaraan", self.record("hari_fuso", date(2026, 10, 1), "2", tool="", status=400)["message"])
        self.assertIn("paling panjang", self.record("hari_fuso", date(2026, 10, 1), "2", tool="x" * 61,
                                                     status=400)["message"])
        r = self.client.post(f"{HR}day/", {"code": "hari_fuso", "date": "2026-10-01",
                                           "rows": [{"employee": str(self.basri.pk), "quantity": "2"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("satu per satu", r.data["message"])
        self.assertFalse(ProductionEntry.objects.exists())

    def test_hr_counts_one_date_by_hand(self):
        self.record_basri()
        self.assertIn("Tulis alasannya", self.fix(400, value="1")["message"])
        self.assertIn("Pilih 1 hari", self.fix(400, value="2", reason="x")["message"])
        self.assertIn("Belum ada catatan", self.fix(400, date="2026-10-02", value="1", reason="x")["message"])
        self.assertIn("apa adanya", self.fix(400, code="jam_alat_berat", value="1", reason="x")["message"])
        d = self.fix(value="1", reason="hari pertama, disetujui Pak Anthony")
        self.assertIn("dihitung 1 hari", d["message"])
        fuso = self.lines(self.basri_line)["hari_fuso"]
        self.assertEqual((fuso["quantity"], fuso["amount"]), ("8.00", "1400000"))
        audit = AuditEntry.objects.filter(action="payroll.production_day_fix").get()
        self.assertIn("1 trip dihitung 1 hari (aturan: 0,5)", audit.summary)

        p = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.basri.pk)}).data["person"]
        day = next(x for x in p["days"] if x["code"] == "hari_fuso" and x["date"] == "2026-10-16")
        self.assertEqual((day["recorded"], day["rule"], day["value"], day["can_fix"], day["fix"]["reason"]),
                         ("1.00", "0.50", "1.00", True, "hari pertama, disetujui Pak Anthony"))

        self.assertIn("kembali ke aturan", self.fix(value="0,5")["message"])                 # = the rule: no reason, count goes
        self.assertFalse(ProductionDayFix.objects.exists())
        self.assertEqual(self.lines(self.basri_line)["hari_fuso"]["quantity"], "7.50")
        self.assertIn("sudah mengikuti aturan", self.fix(value="")["message"])

        self.fix(value="0", reason="trip dibatalkan")                                         # the entry goes -> so does the count
        x = ProductionEntry.objects.get(code="hari_fuso", date=date(2026, 10, 16))
        self.assertEqual(self.client.delete(f"{HR}{x.pk}/").status_code, 200)
        self.assertFalse(ProductionDayFix.objects.exists())
        self.assertIn("ikut dihapus", AuditEntry.objects.filter(action="payroll.production_delete").get().summary)

        PayRun.objects.filter(organization=self.org).update(status=PayRun.Status.LOCKED)
        self.assertIn("dikunci", self.fix(400, date="2026-10-20", value="1", reason="x")["message"])

    def test_per_karyawan_reads_like_his_rekapan(self):
        self.record_basri()
        d = self.client.get(f"{HR}person/", {"month": "2026-10"}).data
        self.assertIsNone(d["person"])
        self.assertEqual([p["full_name"] for p in d["people"]], ["Andi Contoh", "Budi Contoh"])
        p = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.basri.pk)}).data["person"]
        self.assertEqual(len(p["entries"]), 15)
        self.assertEqual((p["entries"][0]["date"], p["entries"][0]["tool"], p["entries"][0]["note"]),
                         ("2026-09-28", FUSO, "Angkut Pasir Cor (PT TNI - DKCB)"))
        s = {x["code"]: x for x in p["summary"]}
        self.assertEqual((s["hari_fuso"]["recorded"], s["hari_fuso"]["quantity"], s["hari_fuso"]["amount"]),
                         ("21.00", "7.50", "1312500"))
        self.assertEqual((s["jam_alat_berat"]["quantity"], s["jam_alat_berat"]["own_rate"]), ("27.00", False))
        self.assertNotIn("uang_makan_harian", s)                                              # not his
        self.assertEqual((p["total_amount"], p["payroll"]["loan_deduction"]), ("2257500", "0"))
        halves = [x["date"] for x in p["days"] if x["value"] == "0.50"]
        self.assertEqual(halves, ["2026-10-16", "2026-10-20", "2026-10-21"])
        bad = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": A})
        self.assertEqual(bad.status_code, 404)


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:
    setattr(DailyRecordTests, _name, None)
