"""
G27-5 (6 Des 2026): lupa finger "pulang" after midnight on a day shift. Arif (DKCB, 5 Nov): masuk 08:13, pengecoran
all night, pulang 02:30 the next morning, forgot the finger. A pulang earlier than that day's masuk is now the next
morning (under 24 hours after masuk, before the next shift starts); the phone shows "besok (Jum 6 Nov)" before
sending and the atasan sees it too. The 25th cut-off is unchanged. Made-up company and people (test_payrun's PT Beton
Bintan through test_g25_5b2: Budi tapped in 07:55 on Thu 22 Oct 2026 and forgot to tap out; Andi is his atasan).
"""
from datetime import date, datetime, time, timedelta

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import forgot_rules as F
from apps.attendance.models import AttendanceDay, ClockEvent
from apps.attendance.review import evaluate
from apps.attendance.tests import test_g25_5b2 as base

DAY = base.DAY                                     # Thu 22 Oct 2026
CHECK = "/api/worker/forgot/check/"


class RuleTests(SimpleTestCase):
    def test_a_pulang_before_masuk_is_the_next_morning(self):
        masuk = datetime(2026, 11, 5, 8, 13)
        nov5 = date(2026, 11, 5)
        self.assertEqual(F.moment(nov5, time(2, 30), F.OUT, time(8), time(17), masuk), datetime(2026, 11, 6, 2, 30))
        self.assertEqual(F.moment(nov5, time(19, 30), F.OUT, time(8), time(17), masuk), datetime(2026, 11, 5, 19, 30))
        self.assertEqual(F.moment(nov5, time(7, 50), F.IN, time(8), time(17), None), datetime(2026, 11, 5, 7, 50))
        self.assertEqual(F.moment(nov5, time(2, 30), F.OUT, time(8), time(17)), datetime(2026, 11, 5, 2, 30))  # no masuk
        # a night shift keeps its own rule
        self.assertEqual(F.moment(nov5, time(5, 10), F.OUT, time(20), time(5), datetime(2026, 11, 5, 20, 2)),
                         datetime(2026, 11, 6, 5, 10))
        self.assertEqual(F.day_label(date(2026, 11, 6)), "Jum 6 Nov")

    def test_the_next_morning_must_be_sensible(self):
        masuk = datetime(2026, 11, 5, 8, 13)
        self.assertIsNone(F.day_problem(F.OUT, datetime(2026, 11, 6, 2, 30), masuk, None, time(8)))
        self.assertIsNone(F.day_problem(F.OUT, datetime(2026, 11, 6, 7, 59), masuk, None, time(8)))
        self.assertIn("24 jam", F.day_problem(F.OUT, datetime(2026, 11, 6, 8, 13), masuk, None, None))
        late = datetime(2026, 11, 5, 10, 0)                                   # came in at 10:00
        self.assertIn("shift berikutnya (08:00)", F.day_problem(F.OUT, datetime(2026, 11, 6, 9, 0), late, None, time(8)))
        self.assertIn("besok (Jum 6 Nov)", F.day_problem(F.OUT, datetime(2026, 11, 6, 9, 0), late, None, time(8)))
        self.assertIsNone(F.day_problem(F.OUT, datetime(2026, 11, 6, 9, 0), late, None, None))   # no shift: 24 h only
        # a night shift: pulang 05:10 the next day is well before 20:00
        self.assertIsNone(F.day_problem(F.OUT, datetime(2026, 11, 6, 5, 10), datetime(2026, 11, 5, 20, 2), None, time(20)))

    def test_the_phone_check_skips_the_reason(self):
        at, now = datetime(2026, 10, 23, 2, 30), datetime(2026, 10, 26, 10)
        self.assertIsNone(F.ask_problem(F.OUT, DAY, at, now, date(2026, 10, 26), True, None, date(2026, 10, 31)))
        self.assertIn("Tulis alasannya", F.ask_problem(F.OUT, DAY, at, now, date(2026, 10, 26), True, "", date(2026, 10, 31)))


class NextMorningApiTests(base.ForgotApiTests):
    def check(self, **q):
        self.as_(self.budi)
        return self.client.get(CHECK, {"date": DAY.isoformat(), "kind": "out", **q})

    def test_check_shows_besok_before_sending(self):
        r = self.check()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["first_in"], r.data["last_out"], r.data["problem"]), ("07:55", None, None))
        r = self.check(time="02:30")
        self.assertEqual((r.data["next_day"], r.data["tap_day"], r.data["problem"]), (True, "Jum 23 Okt", None))
        r = self.check(time="19:30")
        self.assertEqual((r.data["next_day"], r.data["problem"]), (False, None))
        self.assertIn("sesudah jam masuk (07:55)", self.check(time="07:55").data["problem"])
        self.assertIn("sudah ada (jam 07:55)", self.check(kind="in", time="07:50").data["problem"])
        self.assertEqual(self.check(time="25:99").status_code, 400)
        self.assertEqual(self.client.get(CHECK, {"date": "kemarin"}).status_code, 400)

    def test_ask_and_approve_a_pulang_after_midnight(self):
        r = self.ask(at="02:30", reason="Lupa finger pulang, pengecoran")
        self.assertEqual(r.status_code, 201, r.data)
        mine = r.data["mine"][0]
        self.assertEqual((mine["time"], mine["next_day"], mine["tap_day"]), ("02:30", True, "Jum 23 Okt"))
        self.as_(self.andi)
        waiting = self.client.get(base.URL).data["team"]["waiting"][0]
        self.assertEqual((waiting["next_day"], waiting["tap_day"]), (True, "Jum 23 Okt"))      # the atasan sees it

        r = self.decide(mine["id"])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn("jam 02:30 (besok, Jum 23 Okt) ditambahkan", r.data["message"])
        ev = ClockEvent.objects.get(day=self.day, kind="out")
        self.assertEqual((ev.source, dj_timezone.localtime(ev.occurred_at).replace(tzinfo=None)),
                         ("forgot", datetime(2026, 10, 23, 2, 30)))
        after = evaluate(AttendanceDay.objects.get(pk=self.day.pk))
        self.assertEqual(dj_timezone.localtime(after.last_out).replace(tzinfo=None), datetime(2026, 10, 23, 2, 30))
        self.assertFalse(after.half_day)
        self.assertGreater(after.overtime_proposed_minutes, 8 * 60)             # 17:00 -> 02:30, HR still decides it

    def test_nothing_changes_for_a_normal_pulang(self):
        r = self.ask(at="17:00")
        self.assertEqual((r.status_code, r.data["mine"][0]["next_day"], r.data["mine"][0]["tap_day"]), (201, False, ""))


for _name in [n for n in dir(base.ForgotApiTests) if n.startswith("test_")]:
    setattr(NextMorningApiTests, _name, None)
