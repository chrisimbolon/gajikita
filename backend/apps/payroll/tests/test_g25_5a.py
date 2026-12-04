"""
G25-5a / G25-5a2 (3-4 Des 2026): Anthony's rules (WA 3 Des) in ONE table with start dates, off by default.
  * "X menit atau lebih" on every row: late 60+ = 1 day unpaid (UL) even with taps; early leave 61+ (more than
    1 hour) = ½ day; under that the per-minute fine
  * each version of the table starts on a date; older days keep the older version
  * a forgotten DL may be asked until its payroll period ends ("tidak boleh melebihi tgl 25")
Made-up people: test_g13_4's PT Contoh Telat Lama (shift 08:00-17:00, Rp 500 / minute, 5 minutes tolerance).
"""
from datetime import date, timedelta

from django.test import SimpleTestCase

from apps.attendance import supervisor as V
from apps.payroll import engine
from apps.payroll.engine import LatePart, LateRules
from apps.payroll.tests import test_g13_4 as base

CHECK = base.CHECK
TODAY = date(2026, 10, 20)
OLD = {"late": {"minutes": 121, "halves": 1}, "early": {"minutes": 121, "halves": 1}}      # G13-4, "lebih dari 2 jam"
NEW = {"late": {"minutes": 60, "halves": 2}, "early": {"minutes": 61, "halves": 1}}        # Anthony, 3 Des


class RuleTests(SimpleTestCase):
    def test_one_wording_or_more(self):
        r = LateRules(LatePart(60, 2), LatePart(61, 1))
        cut = engine.late_split(60, 0, r)                                 # exactly 60 = UL ("sistem baca UL")
        self.assertEqual((cut.late, cut.late_halves, cut.late_rule), (0, 2, "late"))
        self.assertEqual((engine.late_split(59, 0, r).halves, engine.late_split(59, 0, r).late), (0, 59))
        self.assertEqual(engine.late_split(0, 60, r).halves, 0)             # early: 61 or more
        cut = engine.late_split(0, 61, r)
        self.assertEqual((cut.early, cut.early_halves, cut.early_rule), (0, 1, "early"))
        cut = engine.late_split(70, 90, r)                                  # UL 1 day: nothing else is fined
        self.assertEqual((cut.late, cut.early, cut.halves), (0, 0, 2))
        self.assertEqual(engine.late_split(70, 0, r, room=1).halves, 1)     # a one-tap ½ day already: the other ½
        self.assertEqual(engine.late_split(70, 0, r, room=0).late, 70)

    def test_g13_4_rule_is_the_same_in_the_table(self):
        r = LateRules(LatePart(121, 1), LatePart(121, 1))
        for late, early, room in ((150, 0, 2), (0, 150, 2), (135, 180, 2), (120, 30, 2), (121, 0, 2), (150, 150, 1),
                                  (150, 0, 0)):
            cut = engine.late_split(late, early, r, room=room)
            self.assertEqual((cut.late, cut.early, cut.halves), engine.long_late_split(late, early, 120, room=room))

    def test_the_table_with_dates(self):
        versions = engine.parse_late_rules([{"from": None, **OLD}, {"from": "2026-12-26", **NEW}])
        self.assertEqual(engine.rules_on(versions, date(2026, 12, 25)), LateRules(LatePart(121, 1), LatePart(121, 1)))
        self.assertEqual(engine.rules_on(versions, date(2026, 12, 26)), LateRules(LatePart(60, 2), LatePart(61, 1)))
        self.assertEqual(engine.rules_on(engine.parse_late_rules([{"from": "2026-12-26", **NEW}]), date(2026, 12, 1)),
                         LateRules())
        self.assertEqual(engine.late_rules_json(versions)[1], {"from": "2026-12-26", **NEW})
        for bad, words in (([{"from": None, **NEW}, {"from": None, **NEW}], "Isi tanggal mulai"),
                           ([{"from": "2026-12-26", **NEW}, {"from": "2026-12-01", **NEW}], "berurutan"),
                           ([{"from": None, "late": {"minutes": 0, "halves": 1}}], "1 sampai 480"),
                           ([{"from": None, "late": {"minutes": 60, "halves": 3}}], "½ hari atau 1 hari"),
                           ("semua", "tidak dikenal")):
            with self.assertRaises(engine.LateRuleError) as e:
                engine.parse_late_rules(bad)
            self.assertIn(words, str(e.exception))

    def test_words(self):
        self.assertEqual((engine.limit_text(121), engine.limit_text(60), engine.limit_text(61), engine.limit_text(90)),
                         ("lebih dari 2 jam", "1 jam atau lebih", "lebih dari 1 jam", "90 menit atau lebih"))
        self.assertEqual(engine.rules_text(LateRules(LatePart(121, 1), LatePart(121, 1))),
                         "terlambat / pulang cepat lebih dari 2 jam = ½ hari")
        self.assertEqual(engine.rules_text(LateRules(LatePart(60, 2), LatePart(61, 1))),
                         "terlambat 1 jam atau lebih = 1 hari; pulang cepat lebih dari 1 jam = ½ hari")
        self.assertEqual(engine.rules_text(LateRules()), "")

    def test_cfg_is_read_once_and_follows_changes(self):
        class Cfg:
            late_rules = [{"from": "2026-12-26", **NEW}]
        self.assertEqual(engine.day_late_rules(date(2026, 12, 26), Cfg).late, LatePart(60, 2))
        Cfg.late_rules = []
        self.assertEqual(engine.day_late_rules(date(2026, 12, 26), Cfg), LateRules())

    def test_dl_until_the_period_ends(self):
        self.assertIsNone(V.dl_ask_problem(TODAY - timedelta(days=15), TODAY - timedelta(days=15), TODAY, True, "x",
                                           period_end=date(2026, 10, 25)))
        self.assertIn("sudah selesai", V.dl_ask_problem(date(2026, 9, 20), date(2026, 9, 20), TODAY, True, "x",
                                                        period_end=date(2026, 9, 25)))
        self.assertIn("2 hari", V.dl_ask_problem(TODAY - timedelta(days=3), TODAY, TODAY, True, "x"))   # no period


class PayrollTests(base.PayrollTests):
    def rules(self, *versions):
        self.cfg.late_rules = list(versions)
        self.cfg.save()

    def test_anthonys_rules_on_the_slip(self):
        self.rules({"from": None, **NEW})
        lama = self.lines()["Lama Contoh"]
        a = lama["auto"]
        # 1 Okt 150 late = 1 day; 2 Okt 150 early = ½; 3 Okt 135 late (+180 early) = 1 day; 5 Okt 60 late = 1 day
        self.assertEqual((a["long_halves"], a["long_days"], a["late_minutes"]), (7, 4, 0))
        self.assertIn("Aturan perusahaan: terlambat 1 jam atau lebih = 1 hari; pulang cepat lebih dari 1 jam = ½ hari "
                      "(4 hari): dipotong 3½ hari, tanpa denda per menit untuk itu. Maafkan di Siap gajian bila ada "
                      "alasannya.", lama["result"]["warnings"])

    def test_a_new_rule_from_a_date_old_days_keep_the_old_one(self):
        self.rules({"from": None, **OLD}, {"from": "2026-10-03", **NEW})
        a = self.lines()["Lama Contoh"]["auto"]
        # 1 Okt 150 late, 2 Okt 150 early: old rule, ½ each; 3 and 5 Okt: new rule, 1 day each
        self.assertEqual((a["long_halves"], a["late_minutes"]), (6, 0))

    def test_no_rule_before_the_first_date(self):
        self.rules({"from": "2026-10-03", **NEW})
        a = self.lines()["Lama Contoh"]["auto"]
        self.assertEqual((a["long_halves"], a["late_minutes"]), (4, (150 - 5) + 150))   # 1-2 Okt: still the fine

    def test_siap_gajian_agrees(self):
        self.rules({"from": None, **NEW})
        c = self.client.get(CHECK, {"month": "2026-10"}).data
        p = next(x for x in c["late"]["people"] if x["employee"]["full_name"] == "Lama Contoh")
        d5 = next(x for x in p["days"] if x["date"] == "2026-10-05")
        self.assertEqual((d5["half"], d5["charged"], d5["rupiah"]), (2, 0, 100000))       # 3.000.000 / 30
        self.assertEqual(c["rules"]["late_rules_text"],
                         "terlambat 1 jam atau lebih = 1 hari; pulang cepat lebih dari 1 jam = ½ hari")

    def test_the_table_is_checked(self):
        url = "/api/hr/payroll/settings/"
        r = self.client.patch(url, {"late_rules": [{"from": None, **OLD}, {"from": "", **NEW}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Isi tanggal mulai", str(r.data))
        r = self.client.patch(url, {"late_rules": [{"from": None, **OLD}, {"from": "2026-12-26", **NEW}]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.cfg.refresh_from_db()
        self.assertEqual(self.cfg.late_rules, [{"from": None, **OLD}, {"from": "2026-12-26", **NEW}])


for _name in [n for n in dir(base.PayrollTests) if n.startswith("test_")]:
    setattr(PayrollTests, _name, None)
