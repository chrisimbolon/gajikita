"""
G25-2 (1 Des 2026): the atasan (SPV) verifies his crew's lembur hours on the phone. The finger's value, rounded the
company's way, is the most he can pay; lower needs a reason; a Pompa day takes no hours; his verification is the
day's decision, HR sees it in "Siap gajian?" and the recap file import leaves it alone.
Made-up company, people and times (test_payrun's PT Beton Bintan: Andi is the atasan of Budi, Eka and Fajar;
Fajar is the pump operator; "today" is Tuesday 20 Oct 2026; flat rate, blok 15/45 like DKCB).
"""
from datetime import date
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import overtime_import as OI
from apps.attendance import supervisor as V
from apps.attendance.checklist import build as checklist
from apps.attendance.models import AttendanceDay, OvertimeOrder
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 20)
DAY = date(2026, 10, 19)                     # Monday: a working day
HOME = "/api/worker/overtime/"
ORDERS = "/api/worker/overtime/orders/"
VERIFY = "/api/worker/overtime/verify/"
UNDO = "/api/hr/attendance/review/undo/"


class VerifyRuleTests(SimpleTestCase):
    def test_the_choices_start_at_the_finger_as_paid(self):
        self.assertEqual(V.verify_choices(217, False, "flat", "half_down"), [210, 180, 150, 120, 90, 60, 30, 0])
        self.assertEqual(V.verify_choices(50, False, "flat", "half_down"), [60, 30, 0])          # 46-60 -> 1 jam
        self.assertEqual(V.verify_choices(10, False, "flat", "half_down"), [0])                  # 1-15 -> 0
        self.assertEqual(V.verify_choices(217, True, "flat", "half_down"), [217, 0])             # a rest day: per day
        self.assertEqual(V.verify_choices(157, False, "pp35", "exact"), [157, 150, 120, 90, 60, 30, 0])
        self.assertEqual(V.verify_choices(0, False, "pp35", "exact"), [0])

    def test_never_above_the_finger_lower_needs_a_reason(self):
        choices = [210, 180, 150, 120, 90, 60, 30, 0]
        self.assertIsNone(V.verify_problem(210, choices, "", False))
        self.assertIn("lebih dari jam finger", V.verify_problem(240, choices, "", False))
        self.assertIn("3 j 30 mnt", V.verify_problem(240, choices, "", False))
        self.assertIn("Pilih salah satu", V.verify_problem(200, choices, "Cor selesai", False))
        self.assertIn("alasan", V.verify_problem(120, choices, "  ", False))
        self.assertIsNone(V.verify_problem(120, choices, "Cor selesai 21:00", False))
        self.assertIsNone(V.verify_problem(999, choices, "", True))                              # Pompa: no hours

    def test_what_is_stored(self):
        choices = [210, 180, 150, 0]
        self.assertEqual(V.stored_minutes(210, choices, 217, False), 217)      # the payroll rounds 217 to 210 again
        self.assertEqual(V.stored_minutes(150, choices, 217, False), 150)
        self.assertEqual(V.stored_minutes(0, choices, 217, False), 0)
        self.assertEqual(V.stored_minutes(210, choices, 217, True), 0)
        self.assertEqual(V.paid_minutes(217, False, "flat", "half_down"), 210)
        self.assertEqual(V.paid_minutes(217, True, "flat", "half_down"), 217)

    def test_hours_text(self):
        self.assertEqual([V.hours_text(m) for m in (0, 30, 180, 150)], ["0 j", "30 mnt", "3 j", "2 j 30 mnt"])


class VerifyTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        real = dj_timezone.localdate
        patcher = mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: TODAY if value is None else real(value, timezone))
        patcher.start()
        self.addCleanup(patcher.stop)
        PayrollSettings.objects.filter(organization=self.org).update(overtime_mode="flat", overtime_rounding="half_down")

        def crew(no, name):
            return Employee.objects.create(organization=self.org, employee_no=no, full_name=name,
                                           join_date=date(2024, 1, 1), default_shift=self.shift, base_rate="4000000")

        self.eka = crew("B-5", "Eka")
        self.fajar = crew("B-6", "Fajar")
        Employee.objects.filter(pk__in=[self.budi.pk, self.eka.pk, self.fajar.pk]).update(mandor=self.andi)
        Employee.objects.filter(pk=self.fajar.pk).update(overtime_or_incentive=True)
        for e, phone in ((self.andi, "081200000001"), (self.budi, "081200000002"), (self.eka, "081200000005"),
                         (self.fajar, "081200000006"), (self.citra, "081200000003")):
            enable_login(e, phone)
            e.refresh_from_db()

    # ── helpers ──
    def as_(self, e):
        self.client.force_authenticate(e.user)

    def record(self, *people, d=DAY):
        """Andi's "Catat dari log" for that date: [(employee, pay_as)]."""
        self.as_(self.andi)
        r = self.client.post(ORDERS, {"start_date": d.isoformat(), "work": "Cor lantai 2",
                                      "people": [{"employee": str(e.pk), "pay_as": p} for e, p in people]},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)

    def rows(self):
        self.as_(self.andi)
        return {(v["employee"]["full_name"], v["date"]): v for v in self.client.get(HOME).data["team"]["verify"]}

    def verify(self, *items):
        self.as_(self.andi)
        return self.client.post(VERIFY, {"days": [{"day": str(d.pk), "minutes": m, "note": n} for d, m, n in items]},
                                format="json")

    # ── tests ──
    def test_verify_the_finger_as_paid(self):
        day = self.work(self.eka, DAY, out=(20, 37))
        self.record((self.eka, "overtime"))
        row = self.rows()[("Eka", DAY.isoformat())]
        self.assertEqual((row["state"], row["can_verify"], row["day_id"]), ("open", True, str(day.pk)))
        top, finger = row["choices"][0], row["finger"]
        self.assertTrue(finger > 0 and top % 30 == 0 and row["choices"][-1] == 0)
        self.assertEqual(top, V.paid_minutes(row["base"], False, "flat", "half_down"))
        self.as_(self.andi)
        self.assertEqual(self.client.get(HOME, {"brief": "1"}).data["to_verify"], 1)

        r = self.verify((day, top, ""))
        self.assertEqual(r.status_code, 200, r.data)
        day.refresh_from_db()
        self.assertEqual((day.decision, day.overtime_approved_minutes, day.decided_by_id, day.decision_note),
                         ("approved", row["base"], self.andi.user_id, ""))
        mine = {(v["employee"]["full_name"], v["date"]): v for v in r.data["team"]["verify"]}[("Eka", DAY.isoformat())]
        self.assertEqual((mine["state"], mine["paid"], mine["can_verify"]), ("mine", top, True))
        e = AuditEntry.objects.get(organization=self.org, action="attendance.overtime_verify")
        self.assertIn("disetujui atasan", e.summary)
        self.assertEqual(self.client.get(HOME, {"brief": "1"}).data["to_verify"], 0)
        self.assertIn("Tidak ada yang berubah", self.verify((day, top, "")).data["message"])    # twice: nothing

    def test_lower_needs_a_reason_never_above_the_finger(self):
        day = self.work(self.eka, DAY, out=(20, 37))
        self.record((self.eka, "overtime"))
        row = self.rows()[("Eka", DAY.isoformat())]
        top, lower = row["choices"][0], row["choices"][1]
        self.assertIn("lebih dari jam finger", self.verify((day, top + 30, "")).data["message"])
        self.assertIn("alasan", self.verify((day, lower, "")).data["message"])
        day.refresh_from_db()
        self.assertEqual(day.decision, "")                                                  # nothing saved
        r = self.verify((day, lower, "Cor selesai 19:30"))
        self.assertEqual(r.status_code, 200, r.data)
        day.refresh_from_db()
        self.assertEqual((day.overtime_approved_minutes, day.decision_note), (lower, "Cor selesai 19:30"))
        self.assertIn("dikurangi atasan", AuditEntry.objects.get(action="attendance.overtime_verify").summary)
        r = self.verify((day, top, ""))                                                     # Ubah: back to the finger
        day.refresh_from_db()
        self.assertEqual((day.overtime_approved_minutes, day.decision_note), (row["base"], ""))
        r = self.verify((day, 0, "Tidak jadi lembur"))                                      # 0 = hadir, tanpa lembur
        day.refresh_from_db()
        self.assertEqual((day.decision, day.overtime_approved_minutes), ("approved", None))

    def test_pompa_day_takes_no_hours(self):
        day = self.work(self.fajar, DAY, out=(20, 37))
        self.record((self.fajar, "incentive"))
        row = self.rows()[("Fajar", DAY.isoformat())]
        self.assertTrue(row["pompa"])
        r = self.verify((day, row["choices"][0], ""))
        self.assertEqual(r.status_code, 200, r.data)
        day.refresh_from_db()
        self.assertEqual((day.decision, day.overtime_approved_minutes, day.decision_note),
                         ("approved", None, V.POMPA_NOTE))

    def test_hr_decided_and_locked_days_are_read_only(self):
        day = self.work(self.eka, DAY, out=(20, 37))
        self.record((self.eka, "overtime"))
        AttendanceDay.objects.filter(pk=day.pk).update(decision="approved", overtime_approved_minutes=60,
                                                       decided_by=self.hr)
        row = self.rows()[("Eka", DAY.isoformat())]
        self.assertEqual((row["state"], row["can_verify"], row["paid"]), ("hr", False, 60))
        self.assertIn("diputuskan HR", self.verify((day, 60, "")).data["message"])
        AttendanceDay.objects.filter(pk=day.pk).update(decision="", overtime_approved_minutes=None, decided_by=None,
                                                       is_locked=True)
        row = self.rows()[("Eka", DAY.isoformat())]
        self.assertEqual((row["can_verify"], row["why"]), (False, "Payroll periode itu sudah dikunci."))
        self.assertEqual(self.verify((day, 0, "x")).status_code, 400)

    def test_only_days_with_an_accepted_spl_of_his_crew(self):
        self.record((self.eka, "overtime"), d=date(2026, 10, 18))
        row = self.rows()[("Eka", "2026-10-18")]
        self.assertEqual((row["state"], row["day_id"]), ("waiting", None))              # no taps imported yet
        day = self.work(self.eka, DAY, out=(20, 37))                                     # no SPL that day
        self.assertNotIn(("Eka", DAY.isoformat()), self.rows())
        self.assertIn("bukan untuk Anda", self.verify((day, 0, "x")).data["message"])
        citra = self.work(self.citra, date(2026, 10, 17), out=(20, 37))                  # not his crew
        self.assertIn("bukan untuk Anda", self.verify((citra, 0, "x")).data["message"])
        self.as_(self.eka)                                                               # not an atasan
        self.assertEqual(self.client.post(VERIFY, {"days": [{"day": str(day.pk), "minutes": 0}]},
                                          format="json").status_code, 403)

    def test_hr_sees_it_and_can_undo_it(self):
        eka = self.work(self.eka, DAY, out=(20, 37))
        fajar = self.work(self.fajar, DAY, out=(20, 37))
        self.record((self.eka, "overtime"), (self.fajar, "overtime"))
        row = self.rows()[("Eka", DAY.isoformat())]
        self.verify((eka, row["choices"][1], "Cor selesai 19:30"))
        ck = checklist(self.org, "2026-10")["overtime"]
        self.assertEqual((ck["atasan"]["days"], len(ck["atasan"]["cuts"])), (1, 1))
        cut = ck["atasan"]["cuts"][0]
        self.assertEqual((cut["employee"]["full_name"], cut["note"], cut["atasan"]), ("Eka", "Cor selesai 19:30", "Andi"))
        waiting = {p["employee"]["full_name"]: p for p in ck["people"]}
        self.assertEqual(waiting["Fajar"]["atasan"], "Andi")
        number = OvertimeOrder.objects.get().number
        self.assertEqual([d["spl"] for d in waiting["Fajar"]["days"] if d["date"] == DAY.isoformat()], [number])
        self.assertEqual(ck["unverified_days"], 1)

        batch = AuditEntry.objects.get(action="attendance.overtime_verify").data["batch"]
        self.client.force_authenticate(self.hr)
        r = self.client.post(UNDO, {"batch": batch}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        eka.refresh_from_db()
        self.assertEqual((eka.decision, eka.overtime_approved_minutes), ("", None))

    def test_recap_file_never_overwrites_the_atasan(self):
        day = self.work(self.eka, DAY, out=(20, 37))
        self.record((self.eka, "overtime"))
        row = self.rows()[("Eka", DAY.isoformat())]
        self.verify((day, row["choices"][1], "Cor selesai 19:30"))
        day = AttendanceDay.objects.select_related("decided_by").get(pk=day.pk)
        line = OI._line(self.eka, DAY, 240, day, None, True)
        self.assertEqual(line["state"], "atasan")
        self.assertIsNone(OI._line(self.eka, DAY, row["choices"][1], day, None, True))    # the same: nothing to say


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(VerifyTests, _name, None)
