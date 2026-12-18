"""
G33-6 (18 Des 2026): Saran SeeGaji asks for a missing clock-out (attendance/pulang_questions.py): s5 a lone early tap,
s6 late or absent the next day, s7 forgiven without a clock-out. Always a question; preview, apply, Bukan, Kembalikan.
Made-up people on test_payrun's PT Beton Bintan (shift Pagi 08:00-17:00, period 26 Sep - 25 Okt 2026, today 26 Okt).
"""
from datetime import date, datetime, time
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.attendance.models import AttendanceDay, ClockEvent, FingerprintMachine
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.organizations.models import Organization
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_g21_3a as saran
from apps.payroll.tests import test_payrun as base
from apps.payroll.tests.test_payrun import at
from apps.sites.models import Shift

S = "/api/hr/attendance/suggestions/"
CHECK = "/api/hr/attendance/checklist/"
SETTINGS = "/api/hr/payroll/settings/"
D20, D21 = date(2026, 10, 20), date(2026, 10, 21)


class PulangQuestionTests(saran.SaranTests):
    def post(self, what, emp, status=200, month="2026-10", **data):
        r = self.client.post(f"{S}{what}/", {"employee": str(emp.id), "month": month, **data}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def ids(self, emp):
        return [s["id"] for s in self.saran(emp)]

    def sari(self, **day_kw):
        sari = self.person("B-10", "Sari")
        self.taps(sari, D20, (8, 0), **day_kw)
        self.taps(sari, D21, (6, 54))
        self.taps(sari, date(2026, 10, 22), (8, 0), (17, 0))
        return sari

    def file_ends_on_21(self, sari):
        AttendanceDay.objects.filter(employee=sari, date=date(2026, 10, 22)).delete()
        ClockEvent.objects.filter(employee=sari).update(source="fingerprint")

    def tono(self, **day_kw):
        tono = self.person("B-11", "Tono")
        self.taps(tono, D20, (8, 0), **day_kw)
        self.taps(tono, D21, (13, 5), (17, 0))
        return tono

    def day(self, emp, d=D20):
        return AttendanceDay.objects.get(employee=emp, date=d)

    def settings(self, **kw):
        PayrollSettings.objects.filter(organization=self.org).update(**kw)

    def ringkasan_day(self, emp, d=D20):
        r = self.client.get(saran.RINGKASAN, {"employee": str(emp.id), "month": "2026-10"}).data
        return next(x for x in r["days"] if x["date"] == d.isoformat())

    # ── s5: the lone early tap ──
    def test_a_lone_early_tap_is_asked_previewed_moved_and_returned(self):
        sari = self.sari()
        s = self.saran(sari)
        self.assertEqual([(x["kind"], x["date"], x["to_date"], x["tap"], x["question"]) for x in s],
                         [("s5", "2026-10-21", "2026-10-20", "06:54", True)])
        self.assertTrue(s[0]["text"].startswith("Apakah tap 06:54 di 21 Okt jam pulang 20 Okt?"))

        self.make_run()
        p = self.post("preview", sari, id="s5:2026-10-21")
        changes = {(c["date"], c["label"]): (c["before"], c["after"]) for c in p["changes"]}
        self.assertEqual(changes[("2026-10-20", "Pulang")], ("–", "06:54 (+1)"))
        self.assertEqual(changes[("2026-10-20", "Uang makan")], ("–", "1×"))
        self.assertEqual(changes[("2026-10-21", "Masuk")], ("06:54", "–"))
        self.assertIn("Lembur 13 j 54 mnt menunggu keputusan Anda", p["waiting"])
        self.assertEqual(self.day(sari, D21).events.count(), 1)                             # nothing saved yet

        done = self.post("apply", sari, id="s5:2026-10-21")
        self.assertIsNotNone(done["payroll"]["net_after"])
        tap = ClockEvent.objects.get(employee=sari, day__date=D20, kind="out")
        self.assertEqual(tap.occurred_at, at(D21, 6, 54))
        self.assertIsNone(self.day(sari).overtime_approved_minutes)                         # lembur stays HR's decision
        self.assertNotIn("s5:2026-10-21", self.ids(sari))
        self.post("undo", sari, event=str(tap.id))
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])

    def test_the_companys_own_night_rule_decides_the_next_day(self):
        self.settings(night_ot_rules=[{"until": "04:00", "start": "13:00"}, {"until": "", "start": ""}])
        p = self.post("preview", self.sari(), id="s5:2026-10-21")
        changes = {(c["date"], c["label"]): c["after"] for c in p["changes"]}
        self.assertIn("hari ini libur", changes[("2026-10-21", "Aturan pulang malam")])

    def test_the_persons_own_shift_and_the_company_setting_decide_what_is_early(self):
        sari = self.sari()
        self.settings(ask_missing_out_minutes=90)                                           # only up to 06:30 now
        self.assertEqual(self.ids(sari), [])
        self.settings(ask_missing_out_minutes=30)
        early = Shift.objects.create(organization=self.org, name="Awal", start_time=time(7), end_time=time(16),
                                     grace_minutes=5, working_days="123456")
        Employee.objects.filter(pk=sari.pk).update(default_shift=early)                     # 06:54 is just on time for 07:00
        self.assertEqual(self.ids(sari), [])
        Employee.objects.filter(pk=sari.pk).update(default_shift=self.shift)
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])
        self.settings(ask_missing_out=False)
        self.assertEqual(self.ids(sari), [])

    def test_quiet_when_it_is_not_ours_to_ask(self):
        sari = self.sari()
        Employee.objects.filter(pk=sari.pk).update(overtime_eligible=False, meal_rule="none")
        self.assertEqual(self.ids(sari), [])                                                # earns nothing from it
        Employee.objects.filter(pk=sari.pk).update(overtime_eligible=True)
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])
        night = Shift.objects.create(organization=self.org, name="Malam", start_time=time(19), end_time=time(7),
                                     working_days="1234567")
        Employee.objects.filter(pk=sari.pk).update(default_shift=night)
        self.assertEqual(self.ids(sari), [])
        Employee.objects.filter(pk=sari.pk).update(default_shift=self.shift)
        AttendanceDay.objects.filter(employee=sari, date=D20).update(is_locked=True)
        self.assertEqual(self.ids(sari), [])

    def test_a_machine_file_that_stops_there_is_not_evidence(self):
        sari = self.sari()
        self.file_ends_on_21(sari)
        self.assertEqual(self.ids(sari), [])                                                # the file ends on that morning
        other = FingerprintMachine.objects.create(organization=self.org, name="Kantor")
        budi = ClockEvent.objects.filter(employee=self.budi, day__date=date(2026, 10, 23)).first()
        ClockEvent.objects.filter(pk=budi.pk).update(source="fingerprint", machine=other)
        self.assertEqual(self.ids(sari), [])                                                # another machine says nothing
        ClockEvent.objects.filter(pk=budi.pk).update(machine=None)
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])

    def test_another_company_never_counts(self):
        sari = self.sari()
        self.file_ends_on_21(sari)
        other = Organization.objects.create(name="PT Tetangga")
        PayrollSettings.objects.create(organization=other, ask_missing_out=False)
        emp = Employee.objects.create(organization=other, employee_no="T-1", full_name="Tetangga", join_date=date(2025, 1, 6),
                                      default_shift=self.shift, base_rate="3000000")
        d = AttendanceDay.objects.create(organization=other, employee=emp, date=date(2026, 10, 24), shift=self.shift)
        ClockEvent.objects.create(organization=other, day=d, employee=emp, kind="in", source="fingerprint",
                                  occurred_at=at(d.date, 8), received_at=at(d.date, 8))
        self.assertEqual(self.ids(sari), [])                                                # their file is not ours
        ClockEvent.objects.filter(employee=sari).update(source="app")
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])                                 # their switch is not ours

    def test_the_last_day_of_the_period(self):
        sari = self.person("B-10", "Sari")
        self.taps(sari, date(2026, 10, 25), (8, 0))                                         # a worked Sunday, the last day
        self.taps(sari, date(2026, 10, 26), (6, 54))
        self.assertEqual(self.ids(sari), [])                                                # 26 Okt is not over yet
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 10, 27, 9, tzinfo=base.WIB)):
            s = self.saran(sari)
            self.assertEqual([(x["id"], x["day"]) for x in s], [("s5:2026-10-26", "2026-10-25")])
            people = self.client.get(CHECK, {"month": "2026-10"}).data["saran"]["people"]
            self.assertEqual([(p["employee"]["full_name"], p["first_date"]) for p in people], [("Sari", "2026-10-25")])
            nov = self.client.get(saran.RINGKASAN, {"employee": str(sari.id), "month": "2026-11"}).data
            self.assertEqual(nov["suggestions"], [])                                        # asked once, in its own period
            self.post("apply", sari, id="s5:2026-10-26")
            self.assertEqual(ClockEvent.objects.filter(employee=sari, day__date=date(2026, 10, 25)).count(), 2)

    def test_importing_the_full_file_later_does_not_bring_the_tap_back(self):
        sari = self.person("B-10", "Sari")
        Employee.objects.filter(pk=sari.pk).update(fingerprint_id="77")
        half = (b"    77\t2026-10-20 08:00:00\t1\t0\t1\t0\n"
                b"    77\t2026-10-21 06:54:00\t1\t0\t1\t0\n"
                b"    77\t2026-10-22 07:58:00\t1\t0\t1\t0\n"
                b"    77\t2026-10-22 17:01:00\t1\t1\t1\t0\n")
        full = half + (b"    77\t2026-10-23 07:57:00\t1\t0\t1\t0\n"
                       b"    77\t2026-10-23 17:02:00\t1\t1\t1\t0\n")

        def send(data):
            r = self.client.post("/api/hr/attendance/fingerprint/import/",
                                 {"file": SimpleUploadedFile("1_attlog.dat", data), "commit": "1"}, format="multipart")
            self.assertEqual(r.status_code, 200, r.data)
            return r.data["applied"]["events"]

        self.assertEqual(send(half), 4)
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])
        self.post("apply", sari, id="s5:2026-10-21")
        self.assertEqual(send(full), 2)                                                     # only 23 Okt is new
        self.assertEqual(ClockEvent.objects.filter(employee=sari, day__date=D21).count(), 0)
        self.assertEqual(ClockEvent.objects.filter(employee=sari, day__date=D20).count(), 2)

    # ── s6: late or absent the next day ──
    def test_late_the_next_day_asks_for_the_form(self):
        tono = self.tono()
        s = self.saran(tono)[0]
        self.assertEqual((s["id"], s["question"], s["prefill"]["clock_out"]), ("s6:2026-10-20", True, ""))
        self.assertIn("besoknya tap pertama baru jam 13:05", s["text"])
        self.post("apply", tono, status=400, id="s6:2026-10-20")                            # no hour typed: nothing saved
        self.assertIsNone(self.day(tono).hr_out)

        done = self.post("apply", tono, id="s6:2026-10-20", clock_out="02:00")
        self.assertIn("Lembur 9 j menunggu keputusan Anda", done["message"])
        day = self.day(tono)
        self.assertEqual((day.hr_out, day.decision, day.overtime_approved_minutes), (at(D21, 2), "", None))
        filled = self.ringkasan_day(tono)["filled"]
        self.assertEqual([f["time"] for f in filled], ["02:00"])

        self.post("undo", tono, audit=filled[0]["audit"])                                   # Kembalikan for typed hours
        self.assertIsNone(self.day(tono).hr_out)
        self.assertEqual((self.ids(tono), self.ringkasan_day(tono)["filled"]), (["s6:2026-10-20"], []))
        self.post("undo", tono, status=400, audit=filled[0]["audit"])                       # not twice

    def test_hours_changed_since_are_not_returned(self):
        tono = self.tono()
        self.post("apply", tono, id="s6:2026-10-20", clock_out="02:00")
        audit = self.ringkasan_day(tono)["filled"][0]["audit"]
        AttendanceDay.objects.filter(employee=tono, date=D20).update(hr_out=at(D20, 23))
        self.assertEqual(self.ringkasan_day(tono)["filled"], [])
        self.post("undo", tono, status=400, audit=audit)
        self.assertEqual(self.day(tono).hr_out, at(D20, 23))
        self.post("undo", self.person("B-12", "Lain"), status=400, audit=audit)             # nor through somebody else

    def test_absent_the_next_day_asks_a_day_off_or_leave_does_not(self):
        tono = self.person("B-11", "Tono")
        self.taps(tono, D20, (8, 0))
        self.taps(tono, date(2026, 10, 24), (8, 0))                                         # Saturday: Sunday says nothing
        s = self.saran(tono)
        self.assertEqual([x["id"] for x in s], ["s6:2026-10-20"])
        self.assertIn("besoknya tidak ada tap sama sekali", s[0]["text"])
        from apps.leave.models import LeaveRequest
        LeaveRequest.objects.create(organization=self.org, employee=tono, kind="annual", start_date=D21, end_date=D21,
                                    days=1, status="approved")
        self.assertEqual(self.ids(tono), [])

    def test_tidak_lembur_closes_it(self):
        tono = self.tono()
        self.post("dismiss", tono, id="s6:2026-10-20")
        self.assertEqual(self.ids(tono), [])
        self.assertIsNone(self.day(tono).hr_out)

    # ── s7 and days HR already decided ──
    def test_a_forgiven_day_opens_again_for_its_lembur_and_stays_forgiven(self):
        tono = self.person("B-11", "Tono")
        self.taps(tono, D20, (8, 0), decision="approved", waive_late=True, decision_note="mesin rusak")
        self.taps(tono, D21, (8, 0), (17, 0))
        s = self.saran(tono)[0]
        self.assertEqual((s["id"], s["evidence"]), ("s7:2026-10-20", ["alasan HR: “mesin rusak”"]))
        self.post("apply", tono, id="s7:2026-10-20", clock_out="21:00")
        day = self.day(tono)
        self.assertEqual((day.decision, day.waive_late, day.decision_note), ("", True, "mesin rusak"))
        open_days = self.client.get(CHECK, {"month": "2026-10"}).data["overtime"]["people"]
        self.assertIn("Tono", [p["employee"]["full_name"] for p in open_days])              # the Lembur step asks
        self.post("undo", tono, audit=self.ringkasan_day(tono)["filled"][0]["audit"])
        day = self.day(tono)
        self.assertEqual((day.decision, day.waive_late, day.hr_out), ("approved", True, None))

    def test_no_lembur_no_reopening(self):
        tono = self.person("B-11", "Tono")
        Employee.objects.filter(pk=tono.pk).update(overtime_eligible=False)                 # a driver: meals, no lembur
        self.taps(tono, D20, (8, 0), decision="approved", waive_late=True, decision_note="mesin rusak")
        self.taps(tono, D21, (8, 0), (17, 0))
        done = self.post("apply", tono, id="s7:2026-10-20", clock_out="21:00")
        self.assertNotIn("menunggu", done["message"])
        self.assertEqual(self.day(tono).decision, "approved")
        self.assertEqual(self.ringkasan_day(tono)["meals"], 1)

    def test_one_question_per_day(self):
        sari = self.sari(decision="approved", waive_late=True, decision_note="lupa")
        self.assertEqual(self.ids(sari), ["s5:2026-10-21"])                                 # a real tap wins

    # ── the settings ──
    def test_settings(self):
        s = self.client.get(SETTINGS).data["settings"]
        self.assertEqual((s["ask_missing_out"], s["ask_missing_out_minutes"]), (True, 30))
        self.assertEqual(self.client.patch(SETTINGS, {"ask_missing_out_minutes": 5}, format="json").status_code, 400)
        r = self.client.patch(SETTINGS, {"ask_missing_out": False, "ask_missing_out_minutes": 45}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(AuditEntry.objects.filter(action="payroll.settings").exists())

    def test_a_stale_or_wrong_question_is_refused(self):
        sari = self.sari()
        self.post("apply", sari, status=409, id="s6:2026-10-20", clock_out="02:00")
        ClockEvent.objects.create(organization=self.org, day=self.day(sari, D21), employee=sari, kind="out",
                                  occurred_at=at(D21, 17), received_at=timezone.now())
        self.post("apply", sari, status=409, id="s5:2026-10-21")                            # he did work that day


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")] + \
             [n for n in vars(saran.SaranTests) if n.startswith("test_")]:
    setattr(PulangQuestionTests, _name, None)
