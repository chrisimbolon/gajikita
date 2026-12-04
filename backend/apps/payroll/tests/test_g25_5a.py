"""
G25-5a (3 Des 2026): Anthony's rules (WA 3 Des), all off until the company switches them on.
  * late 60 minutes OR MORE = 1 day unpaid (UL), even with taps; under that the per-minute fine
  * early leave MORE than 60 minutes = ½ day; under that the per-minute fine
  * from a start date ("sampai sistem ini bisa digunakan baru kita keluarkan rule barunya")
  * a forgotten DL may be asked until its payroll period ends ("tidak boleh melebihi tgl 25")
Made-up people: test_g13_4's PT Contoh Telat Lama (shift 08:00-17:00, Rp 500 / minute, 5 minutes tolerance).
"""
from datetime import date, timedelta

from django.test import SimpleTestCase

from apps.attendance import supervisor as V
from apps.payroll import engine
from apps.payroll.tests import test_g13_4 as base

CHECK = base.CHECK
TODAY = date(2026, 10, 20)


class RuleTests(SimpleTestCase):
    def test_late_full_day_and_early_half_day(self):
        r = engine.LateRules(late_full=60, early_half=60)
        cut = engine.late_split(60, 0, r)                                 # exactly 60 = UL ("sistem baca UL")
        self.assertEqual((cut.late, cut.late_halves, cut.late_rule), (0, 2, "full"))
        self.assertEqual(engine.late_split(59, 0, r).halves, 0)             # under: the fine
        self.assertEqual(engine.late_split(59, 0, r).late, 59)
        self.assertEqual(engine.late_split(0, 60, r).halves, 0)             # early: MORE than 60
        cut = engine.late_split(0, 61, r)
        self.assertEqual((cut.early, cut.early_halves, cut.early_rule), (0, 1, "half"))
        cut = engine.late_split(70, 90, r)                                  # UL 1 day: nothing else is fined
        self.assertEqual((cut.late, cut.early, cut.halves), (0, 0, 2))
        cut = engine.late_split(70, 0, r, room=1)                           # a one-tap ½ day already: the other ½
        self.assertEqual(cut.halves, 1)
        self.assertEqual(engine.late_split(70, 0, r, room=0).late, 70)

    def test_g13_4_rule_is_unchanged(self):
        r = engine.LateRules(long_limit=120)
        for late, early, room in ((150, 0, 2), (0, 150, 2), (135, 180, 2), (120, 30, 2), (150, 150, 1), (150, 0, 0)):
            cut = engine.late_split(late, early, r, room=room)
            self.assertEqual((cut.late, cut.early, cut.halves), engine.long_late_split(late, early, 120, room=room))

    def test_start_date_and_words(self):
        class Cfg:
            long_late_half_day_minutes, late_full_day_minutes, early_half_day_minutes = None, 60, 60
            late_rules_from = date(2026, 12, 26)
        self.assertEqual(engine.day_late_rules(date(2026, 12, 25), Cfg), engine.LateRules())
        self.assertEqual(engine.day_late_rules(date(2026, 12, 26), Cfg), engine.LateRules(late_full=60, early_half=60))
        r = engine.LateRules(long_limit=120, late_full=60, early_half=60)
        self.assertEqual([engine.late_rule_text(r, x) for x in ("full", "half", "long", "")],
                         ["terlambat 1 jam atau lebih = 1 hari", "pulang cepat lebih dari 1 jam = ½ hari",
                          "terlambat / pulang cepat lebih dari 2 jam = ½ hari", ""])

    def test_dl_until_the_period_ends(self):
        end = date(2026, 10, 25)
        self.assertIsNone(V.dl_ask_problem(TODAY - timedelta(days=15), TODAY - timedelta(days=15), TODAY, True, "x",
                                           period_end=end))
        self.assertIn("sudah selesai", V.dl_ask_problem(date(2026, 9, 20), date(2026, 9, 20), TODAY, True, "x",
                                                        period_end=date(2026, 9, 25)))
        self.assertIn("2 hari", V.dl_ask_problem(TODAY - timedelta(days=3), TODAY, TODAY, True, "x"))   # no period


class PayrollTests(base.PayrollTests):
    def turn_on(self, start=None):
        self.cfg.late_full_day_minutes, self.cfg.early_half_day_minutes, self.cfg.late_rules_from = 60, 60, start
        self.cfg.save()

    def test_anthonys_rules_on_the_slip(self):
        self.turn_on()
        lama = self.lines()["Lama Contoh"]
        a = lama["auto"]
        # 1 Okt 150 late = 1 day; 2 Okt 150 early = ½; 3 Okt 135 late (+180 early) = 1 day; 5 Okt 60 late = 1 day
        self.assertEqual((a["long_halves"], a["long_days"], a["late_minutes"]), (7, 4, 0))
        self.assertIn("Aturan perusahaan: terlambat 1 jam atau lebih = 1 hari; pulang cepat lebih dari 1 jam = ½ hari "
                      "(4 hari): dipotong 3½ hari, tanpa denda per menit untuk itu. Maafkan di Siap gajian bila ada "
                      "alasannya.", lama["result"]["warnings"])

    def test_from_a_start_date(self):
        self.turn_on(start=date(2026, 10, 3))
        a = self.lines()["Lama Contoh"]["auto"]
        self.assertEqual((a["long_halves"], a["late_minutes"]), (4, (150 - 5) + 150))   # 1-2 Okt: still the fine

    def test_siap_gajian_agrees(self):
        self.turn_on()
        c = self.client.get(CHECK, {"month": "2026-10"}).data
        p = next(x for x in c["late"]["people"] if x["employee"]["full_name"] == "Lama Contoh")
        d5 = next(x for x in p["days"] if x["date"] == "2026-10-05")
        self.assertEqual((d5["half"], d5["charged"], d5["rupiah"]), (2, 0, 100000))       # 3.000.000 / 30
        self.assertEqual((c["rules"]["late_full_day_minutes"], c["rules"]["early_half_day_minutes"]), (60, 60))

    def test_the_settings_are_checked(self):
        url = "/api/hr/payroll/settings/"
        self.assertEqual(self.client.patch(url, {"late_full_day_minutes": 5}, format="json").status_code, 400)
        r = self.client.patch(url, {"late_full_day_minutes": 60, "early_half_day_minutes": 60,
                                    "late_rules_from": "2026-12-26"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.cfg.refresh_from_db()
        self.assertEqual((self.cfg.late_full_day_minutes, self.cfg.late_rules_from), (60, date(2026, 12, 26)))


for _name in [n for n in dir(base.PayrollTests) if n.startswith("test_")]:
    setattr(PayrollTests, _name, None)
