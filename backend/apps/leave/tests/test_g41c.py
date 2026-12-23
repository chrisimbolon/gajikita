"""
G41c (23 Des 2026): Cuti & Izin → «Sisa cuti», and «Mulai dari 0» counting from the day HR saves it (Chris: "B").
Made-up people: test_leave_api's PT Tol Bersih (Rudi since 2020, Budi since Jan 2025, Citra since 1 Jun 2026; Mon-Sat).
"""
from datetime import date

from apps.leave.models import AnnualLeaveRule
from apps.leave.services import annual_balance
from apps.leave.tests import test_g36_1 as g36

D = date
BAL = g36.ANNUAL + "balances/"


class SisaCutiTests(g36.AnnualRuleTests):
    def period(self, status=200, **kw):
        return self.rule(status, **{"credit": "period", "opening": "zero", "newcomer": "monthly", **kw})

    def get(self, url, status=200):
        self.as_("hr")
        r = self.client.get(url)
        self.assertEqual(r.status_code, status)
        return r

    def test_zero_counts_from_the_day_it_is_saved(self):
        self.at(D(2026, 12, 23))
        self.assertEqual(annual_balance(self.rudi, D(2026, 12, 23))["left"], 12)
        self.assertEqual(self.period()["rules"][0]["zero_from"], "2026-12-23")
        b = annual_balance(self.rudi, D(2026, 12, 23))
        self.assertEqual((b["mode"], b["left"], b["zeroed_on"], b["earned"]), ("year", 0, "2026-12-23", 12))
        self.assertEqual(annual_balance(self.rudi, D(2026, 12, 22))["left"], 12)        # the days before stay as they were
        r = self.ask(self.rudi, start_date="2026-12-24", end_date="2026-12-24")
        self.assertEqual(r.status_code, 400)
        self.assertIn("sudah 0", str(r.data))
        self.assertIn("26-12-2026", str(r.data))
        self.assertEqual(annual_balance(self.rudi, D(2026, 12, 26))["left"], 1)         # the new rule's first day

    def test_saving_again_keeps_the_day_carry_clears_it(self):
        self.period()                                                                   # 19 Dec
        self.at(D(2026, 12, 23))
        self.assertEqual(self.period(carry_months=3)["rules"][0]["zero_from"], "2026-12-19")
        self.assertIsNone(self.period(opening="carry")["rules"][0]["zero_from"])
        self.assertEqual(annual_balance(self.rudi, D(2026, 12, 23))["left"], 12)
        self.assertEqual(self.period()["rules"][0]["zero_from"], "2026-12-23")

    def test_the_list_shows_today_and_the_first_day_of_the_rule(self):
        self.at(D(2026, 12, 23))
        self.period()
        p = self.get(BAL).data
        self.assertEqual(p["coming"], {"date": "2026-12-26", "zero": True})
        rows = {r["employee"]["full_name"]: r for r in p["rows"]}
        rudi, citra = rows["Rudi Mandor"], rows["Citra"]
        self.assertEqual((rudi["left"], rudi["zeroed_on"], rudi["not_yet"]), (0, "2026-12-23", False))
        self.assertEqual(rudi["coming"]["left"], 1)
        self.assertEqual(rudi["coming"]["jars"], [{"year": 2027, "left": 1, "until": "2028-06-30"}])
        self.assertEqual(rudi["coming"]["next"], {"date": "2027-01-26", "days": 1})
        self.assertEqual((citra["not_yet"], citra["from_date"], citra["coming"]["left"]), (True, "2027-06-26", 0))
        self.assertIsNone(citra["zeroed_on"])                     # G41c-2: she had nothing to drop; phone: "mulai 26 Jun"
        lines = self.get(BAL + f"{self.citra.pk}/").data["lines"]
        self.assertEqual([(l["date"], l["kind"], l["days"], l["later"]) for l in lines],
                         [("2026-12-23", "total", 0, False), ("2027-06-26", "add", 1, True)])     # her first day
        x = self.get(BAL + "?download=xlsx")
        self.assertIn("spreadsheetml", x["Content-Type"])
        self.assertTrue(x.content.startswith(b"PK"))

    def test_where_the_number_comes_from_before_the_rule(self):
        self.at(D(2026, 12, 1))
        self.assertEqual(self.ask(self.rudi, start_date="2026-12-10", end_date="2026-12-11").status_code, 201)
        self.at(D(2026, 12, 23))
        self.period()
        p = self.get(BAL + f"{self.rudi.pk}/").data
        lines = [(l["date"], l["days"], l["kind"], l["later"]) for l in p["lines"]]
        self.assertEqual(lines, [
            ("2026-01-01", 12, "add", False),
            ("2026-12-10", -2, "use", False),
            ("2026-12-23", -10, "lost", False),
            ("2026-12-23", 0, "total", False),
            ("2026-12-26", 1, "add", True),
            ("2027-01-26", 1, "add", True),
        ])
        self.assertIn("menunggu", p["lines"][1]["text"])
        self.assertEqual(p["coming"]["left"], 1)

    def test_where_the_number_comes_from_under_the_rule(self):
        self.period()
        self.at(D(2027, 1, 30))
        self.assertEqual(self.ask(self.rudi, start_date="2027-02-02", end_date="2027-02-02").status_code, 201)
        p = self.get(BAL + f"{self.rudi.pk}/").data
        lines = [(l["date"], l["days"], l["kind"], l["later"]) for l in p["lines"]]
        self.assertEqual(lines, [
            ("2026-12-25", None, "info", False),
            ("2026-12-26", 1, "add", False),
            ("2027-01-26", 1, "add", False),
            ("2027-01-30", 1, "total", False),                                          # 2 less the day booked
            ("2027-02-02", -1, "use", True),
            ("2027-02-26", 1, "add", True),
        ])
        self.assertIn("1 hari yang dipesan", p["lines"][3]["text"])

    def test_a_worker_who_is_not_ours_is_not_found(self):
        import uuid
        self.assertEqual(self.get(BAL + f"{uuid.uuid4()}/", status=404).data["success"], False)
        self.assertEqual(AnnualLeaveRule.objects.count(), 0)


for _name in [n for n in dir(g36.AnnualRuleTests) if n.startswith("test_")]:            # they run in test_g36_1
    setattr(SisaCutiTests, _name, None)
