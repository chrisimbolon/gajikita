"""
G48a (30 Des 2026): a tarif by calendar month («Periode: Bulan kalender»), a second meal above 18 hours, and moving
entries to another tarif.

The made-up company of test_item_grid: "today" is 26 Okt 2026, open payroll Oktober = 26 Sep - 25 Okt. Budi works at a
site that is paid 1 - 31 Okt (Jam alat proyek), Andi with the same machine by the company's period (Jam alat berat).
Every number of the company's own period must stay what it was before G48.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.core.setting_words import _rate_lines
from apps.employees.models import Employee
from apps.organizations.models import OrganizationMembership
from apps.payroll import piece_rates as P
from apps.payroll import production as PR
from apps.payroll.models import PayRun, PayRunLine, ProductionDayFix, ProductionEntry
from apps.payroll.tests import test_item_grid as base

SETTINGS, HR = "/api/hr/payroll/settings/", "/api/hr/production/"
BULK, MOVE, RUNS = f"{HR}bulk/", f"{HR}move/", "/api/hr/payroll/runs/"
A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
D, WIB = date, ZoneInfo("Asia/Jakarta")
ALAT = "Excavator EX 200"


def rates_json(andi, budi, **site):
    return [
        {"label": "Jam alat berat", "unit": "jam", "rate": "35000", "source": "produksi", "eligible": [andi, budi], "ask_tool": True},
        {"label": "Uang makan harian", "unit": "hari", "rate": "25000", "source": "hari_kerja", "eligible": [andi, budi],
         "from_codes": ["jam_alat_berat"]},
        {"label": "Jam alat proyek", "unit": "jam", "rate": "35000", "source": "produksi", "eligible": [budi],
         "ask_tool": True, "period": "calendar", **site},
        {"label": "Uang makan proyek", "unit": "hari", "rate": "25000", "source": "hari_kerja", "eligible": [budi],
         "from_codes": ["jam_alat_proyek"], "extra_over": "18"}]


class RuleTests(SimpleTestCase):
    def test_the_settings_are_read_and_checked(self):
        jam, makan, proyek, makan2 = P.parse_rates(rates_json(A, B))
        self.assertEqual([r.calendar for r in (jam, makan, proyek, makan2)], [False, False, True, True])   # makan follows
        self.assertEqual(makan2.extra_over, Decimal("18.00"))
        self.assertNotIn("period", jam.as_json())                               # an old rate is saved as it was
        self.assertNotIn("extra_over", makan.as_json())
        self.assertEqual((proyek.as_json()["period"], makan2.as_json()["extra_over"]), ("calendar", "18.00"))
        self.assertNotIn("period", makan2.as_json())
        self.assertEqual([r.as_json() for r in P.parse_rates([r.as_json() for r in (jam, makan, proyek, makan2)])],
                         [r.as_json() for r in (jam, makan, proyek, makan2)])
        for change, word in (({"period": "minggu"}, "periodenya"), ({"extra_over": "18"}, "Tambah 1x")):
            with self.assertRaisesRegex(P.RateError, word):
                P.parse_rates(rates_json(A, B, **change))
        rows = rates_json(A, B)
        rows[3]["from_codes"] = ["jam_alat_berat", "jam_alat_proyek"]                           # two periods in one count
        with self.assertRaisesRegex(P.RateError, "bulan kalender"):
            P.parse_rates(rows)
        rows = rates_json(A, B)
        rows[3]["period"] = "calendar"
        with self.assertRaisesRegex(P.RateError, "mengikuti"):
            P.parse_rates(rows)
        for bad in ("0", "abc"):
            rows = rates_json(A, B)
            rows[3]["extra_over"] = bad
            with self.assertRaisesRegex(P.RateError, "18"):
                P.parse_rates(rows)

    def test_the_dates_a_rate_pays(self):
        jam, _, proyek, _ = P.parse_rates(rates_json(A, B))
        for (s, e), want in (((D(2026, 11, 26), D(2026, 12, 25)), (D(2026, 12, 1), D(2026, 12, 31))),
                             ((D(2027, 1, 26), D(2027, 2, 25)), (D(2027, 2, 1), D(2027, 2, 28))),
                             ((D(2028, 1, 26), D(2028, 2, 25)), (D(2028, 2, 1), D(2028, 2, 29))),
                             ((D(2026, 6, 1), D(2026, 6, 30)), (D(2026, 6, 1), D(2026, 6, 30)))):
            self.assertEqual((jam.span(s, e), proyek.span(s, e)), ((s, e), want))
        s = PR.span_text(proyek, D(2026, 11, 26), D(2026, 12, 25))
        self.assertEqual((s, PR.span_text(jam, D(2026, 11, 26), D(2026, 12, 25))), ("1–31 Des", ""))

    def test_every_date_belongs_to_exactly_one_payroll(self):
        """Two years of days: no gap and no overlap, for both periods."""
        from apps.payroll import engine
        jam, _, proyek, _ = P.parse_rates(rates_json(A, B))
        for rate in (jam, proyek):
            for first_day in (1, 16, 26):
                seen = [d for y in (2026, 2027) for m in range(1, 13)
                        for a, b in [rate.span(*engine.period_for(y, m, first_day))]
                        for d in (a + timedelta(n) for n in range((b - a).days + 1))]
                self.assertEqual(len(seen), len(set(seen)))
                self.assertEqual(seen, [min(seen) + timedelta(n) for n in range(len(seen))])

    def test_the_second_meal(self):
        rates = {r.code: r for r in P.parse_rates(rates_json(A, B))}
        d = lambda n: D(2026, 10, n)
        totals = {(B, "jam_alat_proyek", d(1)): Decimal("8"), (B, "jam_alat_proyek", d(2)): Decimal("18"),
                  (B, "jam_alat_proyek", d(3)): Decimal("18.5"), (B, "jam_alat_proyek", d(4)): Decimal("24")}
        meal = lambda fixes: PR.count_period(rates, totals, fixes).get((B, "uang_makan_proyek"))
        self.assertEqual((meal({}).quantity, len(meal({}).days), meal({}).twice), (Decimal("6.00"), 4, 2))
        key = lambda n: (B, "uang_makan_proyek", d(n))
        x = meal({key(4): Decimal("1"), key(3): Decimal("0"), key(1): Decimal("2"), key(9): Decimal("1")})     # HR wins
        self.assertEqual((x.quantity, len(x.days), x.twice), (Decimal("5.00"), 4, 1))


class CalendarTests(base.ItemGridTests):
    def setUp(self):
        super().setUp()
        self.clock(datetime(2026, 10, 31, 20, tzinfo=WIB))
        self.org_run = PayRun.objects.get(pk=self.run["id"])
        self.a = Employee.objects.get(employee_no="I-1")
        self.b = Employee.objects.get(employee_no="I-2")
        Employee.objects.filter(pk__in=[self.a.pk, self.b.pk]).update(pay_type="piece", base_rate=0)
        self.a_line, self.b_line = self.andi, self.budi
        self.rates()

    def clock(self, now):
        p = mock.patch("django.utils.timezone.now", return_value=now)
        p.start()
        self.addCleanup(p.stop)

    def rates(self, status=200, change=None):
        rows = rates_json(str(self.a.pk), str(self.b.pk))
        (change or (lambda r: None))(rows)
        r = self.client.patch(SETTINGS, {"piece_rates": rows}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def add(self, code, emp, d, q, status=201):
        r = self.client.post(HR, {"code": code, "employee": str(emp.pk), "date": d.isoformat(), "quantity": str(q),
                                  "tool": ALAT, "note": "Gali"}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def slip(self, line):
        return {e["code"]: (e["label"], Decimal(e["quantity"] or 0), Decimal(e["amount"]))
                for e in PayRunLine.objects.get(pk=line).result["earnings"] if Decimal(e["amount"])}

    def test_two_periods_with_the_same_machine(self):
        """Work on 26-30 Sep and 27-29 Okt: the company's period pays the first, the site's month the second."""
        for emp, code in ((self.a, "jam_alat_berat"), (self.b, "jam_alat_proyek")):
            for d, q in ((D(2026, 9, 28), 5), (D(2026, 10, 2), 8), (D(2026, 10, 24), 24), (D(2026, 10, 27), "7,5"), (D(2026, 10, 29), 6)):
                self.add(code, emp, d, q)
        self.assertEqual(self.slip(self.a_line), {
            "jam_alat_berat": ("Jam alat berat", Decimal("37"), Decimal("1295000")),                      # 5 + 8 + 24
            "uang_makan_harian": ("Uang makan harian", Decimal("3"), Decimal("75000"))})
        self.assertEqual(self.slip(self.b_line), {
            "jam_alat_proyek": ("Jam alat proyek (1–31 Okt)", Decimal("45.5"), Decimal("1592500")),        # 8 + 24 + 7,5 + 6
            "uang_makan_proyek": ("Uang makan proyek (1–31 Okt, 1 hari dihitung 2×)", Decimal("5"), Decimal("125000"))})
        # the next payroll starts where this one stopped, for both
        nov = self.client.post(RUNS, {"month": "2026-11"}, format="json").data["run"]
        line = lambda e: PayRunLine.objects.get(run_id=nov["id"], employee=e).pk
        self.assertEqual(self.slip(line(self.a))["jam_alat_berat"][1], Decimal("13.5"))
        self.assertEqual(self.slip(line(self.b)), {})
        self.add("jam_alat_proyek", self.b, D(2026, 10, 30), 4)                    # both payrolls open: only Oktober moves
        self.assertEqual((self.slip(self.b_line)["jam_alat_proyek"][1], self.slip(line(self.b))), (Decimal("49.5"), {}))
        # Item manual and the preview of Isi sekaligus read the same numbers
        g = self.client.get(self.url).data
        self.assertEqual(next(r for r in g["rows"] if r["line"] == str(self.b_line))["qty"]["jam_alat_proyek"], "49.50")

    def test_the_screens_say_which_dates(self):
        self.add("jam_alat_proyek", self.b, D(2026, 10, 29), 20)
        self.add("jam_alat_berat", self.b, D(2026, 10, 24), 3)
        j = {x["code"]: x for x in self.client.get(HR, {"month": "2026-10"}).data["jenis"]}
        self.assertEqual([(j[c]["start"], j[c]["end"], j[c]["calendar"], j[c]["total_quantity"]) for c in ("jam_alat_berat", "jam_alat_proyek")],
                         [("2026-09-26", "2026-10-25", False, "3.00"), ("2026-10-01", "2026-10-31", True, "20.00")])
        p = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.b.pk)}).data["person"]
        self.assertEqual([x["date"] for x in p["entries"]], ["2026-10-24", "2026-10-29"])
        self.assertEqual([(x["code"], x["rule"], x["value"]) for x in p["days"] if x["code"].startswith("uang")],
                         [("uang_makan_harian", "1.00", "1.00"), ("uang_makan_proyek", "2.00", "2.00")])
        self.assertEqual(Decimal(p["total_amount"]), Decimal("105000") + 25000 + 700000 + 50000)
        x = self.client.get(f"{HR}person/", {"month": "2026-10", "employee": str(self.b.pk), "download": "xlsx"})
        self.assertEqual(x.status_code, 200)
        nov = self.client.get(HR, {"month": "2026-11"}).data["jenis"]
        self.assertEqual({x["code"]: x["total_quantity"] for x in nov}, {"jam_alat_berat": "0", "jam_alat_proyek": "0"})

    def test_hr_counts_a_day_by_hand(self):
        self.add("jam_alat_proyek", self.b, D(2026, 10, 29), 20)
        fix = lambda v, status=200, code="uang_makan_proyek", d="2026-10-29", reason="diminta mandor": self.client.post(
            f"{HR}day-fix/", {"code": code, "employee": str(self.b.pk), "date": d, "value": v, "reason": reason}, format="json")
        meals = lambda: self.slip(self.b_line).get("uang_makan_proyek", (0, Decimal("0")))[1]
        self.assertEqual(fix("1").status_code, 200)
        self.assertEqual(meals(), Decimal("1"))
        self.assertEqual(fix("2", reason="").status_code, 200)                     # the rule again: no reason, no fix left
        self.assertEqual((meals(), ProductionDayFix.objects.count()), (Decimal("2"), 0))
        self.assertEqual(fix("2", d="2026-10-30").status_code, 200)                # a day without a record
        self.assertEqual(meals(), Decimal("4"))
        self.assertEqual(fix("0", d="2026-10-29").status_code, 200)
        self.assertEqual(meals(), Decimal("2"))
        self.assertEqual(fix("2", code="uang_makan_harian").status_code, 400)      # only where the second meal is on
        self.assertEqual(fix("3").status_code, 400)

    def test_locking_closes_the_right_dates(self):
        self.add("jam_alat_proyek", self.b, D(2026, 10, 27), 6)
        keep = self.add("jam_alat_berat", self.a, D(2026, 10, 27), 6)["id"]
        entry = ProductionEntry.objects.get(code="jam_alat_proyek")
        r = self.client.post(f"{RUNS}{self.run['id']}/lock/", {"action": "lock"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.add("jam_alat_proyek", self.b, D(2026, 10, 28), 6, 400)["message"], PR.LOCKED)   # paid in Oktober
        self.assertEqual(self.client.delete(f"{HR}{entry.pk}/").status_code, 400)
        self.add("jam_alat_berat", self.a, D(2026, 10, 28), 6)                                     # November: still open
        self.assertEqual(self.client.delete(f"{HR}{keep}/").status_code, 200)
        self.add("jam_alat_berat", self.a, D(2026, 10, 24), 6, 400)
        self.add("jam_alat_proyek", self.b, D(2026, 9, 30), 6)                                     # September: no payroll, open
        r = self.client.post(f"{HR}day-fix/", {"code": "uang_makan_proyek", "employee": str(self.b.pk), "date": "2026-10-27",
                                               "value": "0", "reason": "x"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_before_locking_the_payroll_says_whose_month_is_open(self):
        self.add("jam_alat_proyek", self.b, D(2026, 10, 27), 6)
        info = lambda: self.client.get(f"{RUNS}{self.run['id']}/").data["run"]["calendar"]
        self.assertEqual(info(), {"start": "2026-10-01", "until": "2026-10-31", "over": False, "labels": ["Jam alat proyek"],
                                  "people": [{"name": "Budi Contoh", "last": "2026-10-27"}]})
        self.clock(datetime(2026, 11, 1, 8, tzinfo=WIB))
        self.assertTrue(info()["over"])
        self.rates(change=lambda rows: rows.__delitem__(slice(2, 4)))
        self.assertIsNone(info())                                                  # no such rate: nothing is said

    def test_someone_who_started_after_the_period(self):
        """Started 27 Okt: not in the 26 Sep - 25 Okt payroll, but his work of 27 Okt is paid there."""
        new = Employee.objects.create(organization=self.org, employee_no="I-3", full_name="Cahyo Contoh", join_date=D(2026, 10, 27),
                                      base_rate=0, pay_type="piece", bpjs_tk_enrolled=False)
        self.client.post(f"{RUNS}{self.run['id']}/recalculate/")
        self.assertFalse(PayRunLine.objects.filter(run=self.org_run, employee=new).exists())      # no work: as before
        self.rates(change=lambda rows: [rows[i]["eligible"].append(str(new.pk)) for i in (2, 3)])
        self.add("jam_alat_proyek", new, D(2026, 10, 27), 10)
        self.client.post(f"{RUNS}{self.run['id']}/recalculate/")
        line = PayRunLine.objects.get(run=self.org_run, employee=new)
        self.assertEqual(line.net, Decimal("375000"))                                             # 350.000 + 25.000
        Employee.objects.filter(pk=new.pk).update(pay_type="monthly", base_rate=3000000)          # a monthly wage cannot
        self.assertIn("baru masuk", self.add("jam_alat_proyek", new, D(2026, 10, 28), 5, 400)["message"])

    def test_the_period_of_a_rate_with_entries_stays(self):
        flip = lambda rows: rows[2].pop("period")
        self.rates(change=flip)                                                    # nothing recorded yet: free
        self.rates()
        self.add("jam_alat_proyek", self.b, D(2026, 10, 27), 6)
        self.assertIn("periodenya tidak bisa diubah", str(self.rates(400, flip)))
        self.rates(change=lambda rows: rows[2].update(rate="40000"))               # everything else still can
        rows = [r.as_json() for r in P.parse_rates(rates_json(A, B))]              # what Riwayat perubahan says
        lines = {k: (x, y) for k, x, y in _rate_lines(rows, [{**r, "period": "", "extra_over": ""} for r in rows], {})}
        self.assertEqual(lines["Tarif «Jam alat proyek»: periode"], ("Bulan kalender (1 s/d akhir bulan)", "Ikut periode payroll"))
        self.assertEqual(lines["Tarif «Uang makan proyek»: tambah 1× bila lebih dari"], ("18 sehari", "(kosong)"))

    # ── Isi sekaligus ──
    def bulk(self, rows, status=200, **kw):
        r = self.client.post(BULK, {"month": "2026-10", "rows": rows, **kw}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def row(self, code, d, q):
        return {"type": "entry", "employee": str(self.b.pk), "code": code, "date": d.isoformat(), "quantity": str(q), "tool": ALAT}

    def test_isi_sekaligus_by_the_dates_of_each_rate(self):
        o = {x["code"]: x for x in self.client.get(BULK, {"month": "2026-10"}).data["jenis"]}
        self.assertEqual((o["jam_alat_proyek"]["end"], o["jam_alat_berat"]["end"]), ("2026-10-31", "2026-10-25"))
        rows = [self.row("jam_alat_proyek", D(2026, 10, 27), 20), self.row("jam_alat_proyek", D(2026, 9, 30), 5),
                self.row("jam_alat_berat", D(2026, 10, 27), 5), self.row("jam_alat_berat", D(2026, 9, 30), 5),
                {**self.row("uang_makan_proyek", D(2026, 10, 30), ""), "day": "2", "reason": "lembur pagi"}]
        x = self.bulk(rows)
        self.assertEqual([r["status"] for r in x["rows"]], ["new", "error", "error", "new", "new"])
        self.assertIn("untuk Jam alat proyek (01-10-2026 s/d 31-10-2026)", x["rows"][1]["message"])
        self.assertIn("periode Oktober 2026 (26-09-2026 s/d 25-10-2026)", x["rows"][2]["message"])
        good = [rows[0], rows[3], rows[4]]
        s = self.bulk(good, 201, commit=True, checksum=self.bulk(good)["checksum"])
        # 20 jam + makan 2x, 5 jam + makan 1x, makan 2x tanpa catatan
        want = {"jam_alat_proyek": Decimal("700000"), "jam_alat_berat": Decimal("175000"), "uang_makan_harian": Decimal("25000"),
                "uang_makan_proyek": Decimal("100000")}
        self.assertEqual({k: v[2] for k, v in self.slip(self.b_line).items()}, want)
        self.assertEqual(s["people"][0]["after_amount"], "1000000")
        self.assertEqual({r["status"] for r in self.bulk(good)["rows"]}, {"same"})
        u = self.client.post(f"{BULK}uploads/{s['upload']['id']}/undo/")                         # also the 30th, after the 25th
        self.assertEqual(u.status_code, 200, u.data)
        self.assertEqual((self.slip(self.b_line), ProductionEntry.objects.count(), ProductionDayFix.objects.count()), ({}, 0, 0))
        self.assertEqual(self.client.get(f"{BULK}template/", {"month": "2026-10"}).status_code, 200)

    # ── Pindahkan catatan ──
    def move(self, status=200, emp=None, month="2026-10", a="jam_alat_berat", b="jam_alat_proyek"):
        r = self.client.post(MOVE, {"employee": str((emp or self.b).pk), "from": a, "to": b, "month": month}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data["message"]

    def test_moving_a_month_to_the_right_rate(self):
        """Entered under the wrong rate, part of it in the next payroll: two moves, and everything is in Oktober."""
        for d, q in ((D(2026, 10, 2), "11,5"), (D(2026, 10, 24), 8), (D(2026, 10, 27), "7,5"), (D(2026, 10, 29), 6)):
            self.add("jam_alat_berat", self.b, d, q)
        ids = set(ProductionEntry.objects.values_list("pk", "note", "tool", "date", "quantity"))
        self.assertIn("2 catatan Budi Contoh (19,5 jam) dipindahkan ke Jam alat proyek, dibayar di payroll Oktober 2026", self.move())
        self.assertIn("payroll Oktober 2026", self.move(month="2026-11"))
        self.assertEqual({k: (v[1], v[2]) for k, v in self.slip(self.b_line).items()},
                         {"jam_alat_proyek": (Decimal("33"), Decimal("1155000")), "uang_makan_proyek": (Decimal("4"), Decimal("100000"))})
        self.assertEqual(set(ProductionEntry.objects.values_list("pk", "note", "tool", "date", "quantity")), ids)     # same rows
        self.assertEqual(AuditEntry.objects.filter(action="payroll.production_move").count(), 2)
        self.move(a="jam_alat_proyek", b="jam_alat_berat")                                       # and back
        self.assertEqual(self.slip(self.b_line)["jam_alat_berat"][1], Decimal("19.5"))

    def test_a_move_that_could_go_wrong_is_refused(self):
        self.assertIn("Tidak ada catatan", self.move(400))
        self.add("jam_alat_berat", self.b, D(2026, 10, 2), 8)
        self.assertIn("tarif lain", self.move(400, b="jam_alat_berat"))
        self.assertIn("dicatat per hari", self.move(400, b="uang_makan_proyek"))
        self.assertIn("belum ada di daftar", self.move(400, emp=self.a))
        self.add("jam_alat_proyek", self.b, D(2026, 10, 2), 8)
        self.assertIn("dua kali", self.move(400))                                                 # never two on one date
        ProductionEntry.objects.filter(code="jam_alat_proyek").delete()
        self.client.post(f"{RUNS}{self.run['id']}/lock/", {"action": "lock"}, format="json")
        self.assertEqual(self.move(400), PR.LOCKED)
        self.assertEqual(ProductionEntry.objects.get().code, "jam_alat_berat")

    def test_moving_is_for_hr(self):
        st = CustomUser.objects.create_user(email="staf@item.id", password="pass12345!", full_name="Staf Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=st, role="staff")
        self.client.force_authenticate(st)
        self.assertEqual(self.client.post(MOVE, {}, format="json").status_code, 403)


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:             # those run in test_item_grid
    setattr(CalendarTests, _name, None)
