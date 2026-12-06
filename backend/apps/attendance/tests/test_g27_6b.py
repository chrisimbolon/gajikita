"""
G27-6b (6 Des 2026): polish from testing G27-5 / G27-6 by hand.
  * the phone's lupa finger check says "Sudah ada pengajuan …" before the worker types a reason (the POST's own text)
  * a day HR has corrected (Ubah jam) or decided is never grey "Belum ada data mesin" on the worker's calendar
Made-up company and people (test_payrun's PT Beton Bintan through test_g25_5b2: today Mon 26 Oct 2026, Budi tapped
in 07:55 on Thu 22 Oct and forgot to tap out, Andi is his atasan).
"""
from datetime import date

from django.test import SimpleTestCase

from apps.attendance import forgot_rules as F
from apps.attendance import my_days as M
from apps.attendance.models import AttendanceDay, ClockEvent
from apps.attendance.tests import test_g25_5b2 as base
from apps.payroll.tests.test_payrun import at

CHECK = "/api/worker/forgot/check/"


class PureTests(SimpleTestCase):
    def test_an_hr_day_is_never_grey(self):
        cells = [{"d": "2026-12-03", "c": "TP", "l": "Tidak absen pulang", "fi": None, "lo": None}]
        args = (cells, date(2026, 12, 6), date(2026, 11, 30), True, {}, lambda m: m)
        self.assertEqual(M.shape_days(*args)[0]["code"], "?")
        x = M.shape_days(*args, hr_days={date(2026, 12, 3)})[0]
        self.assertEqual((x["code"], x["no_data"], x["fix"]), ("TP", False, "out"))
        self.assertEqual(F.duplicate_text(F.OUT), "Sudah ada pengajuan lupa finger pulang untuk tanggal itu.")


class PolishApiTests(base.ForgotApiTests):
    def test_the_check_says_already_asked(self):
        self.assertEqual(self.ask(at="17:00").status_code, 201)
        self.as_(self.budi)
        r = self.client.get(CHECK, {"date": base.DAY.isoformat(), "kind": "out", "time": "17:30"})
        self.assertEqual(r.data["problem"], F.duplicate_text(F.OUT))
        self.assertEqual(self.ask(at="17:30").data["message"], F.duplicate_text(F.OUT))      # the same words

    def test_a_day_hr_corrected_is_shown_as_it_is(self):
        d20 = date(2026, 10, 20)
        andi_day, _ = AttendanceDay.objects.get_or_create(employee=self.andi, date=d20, defaults={"organization": self.org})
        ClockEvent.objects.create(organization=self.org, day=andi_day, employee=self.andi, kind="in", source="fingerprint",
                                  occurred_at=at(d20, 7, 50), received_at=at(date(2026, 10, 21), 9, 0))
        self.as_(self.budi)
        day = lambda: {x["date"]: x for x in self.client.get("/api/worker/my-days/").data["days"]}["2026-10-22"]
        self.assertEqual(day()["code"], "?")                                   # after the last file: grey
        AttendanceDay.objects.filter(pk=self.day.pk).update(hr_in=at(base.DAY, 7, 55))        # HR: Ubah jam
        self.assertEqual((day()["code"], day()["fix"]), ("TP", "out"))


for _name in [n for n in dir(base.ForgotApiTests) if n.startswith("test_")]:
    setattr(PolishApiTests, _name, None)
