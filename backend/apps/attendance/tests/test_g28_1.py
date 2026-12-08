"""
G28-1 (8 Des 2026): "Apa yang terjadi hari ini?" — one question per day, the rupiah before saving, the old records
underneath. Made-up people (test_payrun's PT Beton Bintan: period 26 Sep - 25 Okt, today 26 Okt; Andi 4.000.000,
08:30 on 6 Okt = 25 min x Rp 500; Budi 3.000.000 = Rp 100.000 a day, absent 7 and 8 Okt, izin tanpa upah 20 Okt).
"""
from datetime import date, time

from django.test import SimpleTestCase

from apps.attendance import day_resolve as R
from apps.attendance.models import AttendanceDay, AttendanceExemption
from apps.core.models import AuditEntry
from apps.leave.models import LeaveRequest
from apps.payroll.tests import test_payrun as base

URL = "/api/hr/attendance/day-resolve/"


def state(**over):
    s = {"name": "Feny", "eligible": True, "locked": False, "outside": False, "working": True, "has_taps": True,
         "exemption": None, "leave": None, "half": "", "decision": "", "waive_late": False, "hr_fixed": False}
    s.update(over)
    return s


def ask(**over):
    v = {"choice": R.FORGIVE, "reason": "Belanja alat genset", "clock_in": None, "clock_out": None, "overtime": None,
         "leave_kind": "", "leave_length": R.FULL, "mc": ""}
    v.update(over)
    return v


class RuleTests(SimpleTestCase):
    def test_the_current_choice_read_back(self):
        self.assertEqual(R.current(state())["choice"], "")
        self.assertEqual(R.current(state(decision="approved"))["choice"], R.RULE)
        self.assertEqual(R.current(state(decision="approved", waive_late=True))["choice"], R.FORGIVE)
        self.assertEqual(R.current(state(decision="approved", hr_fixed=True))["choice"], R.TIMES)
        self.assertEqual(R.current(state(decision="rejected"))["choice"], R.WRONG)
        self.assertEqual(R.current(state(half="paid")),
                         {"choice": R.LEAVE, "leave_kind": R.ANNUAL, "leave_length": R.HALF, "mc": ""})
        one = {"id": "x", "reason": "Tugas luar: Belanja", "one_day": True, "range": "04-11-2026"}
        self.assertEqual(R.current(state(exemption=one))["choice"], R.AWAY)
        sick = {"id": "l", "kind": "sick", "mc": "none", "label": "Sakit", "status": "approved", "single": True,
                "range": "02-11-2026"}
        self.assertEqual(R.current(state(leave=sick)),
                         {"choice": R.LEAVE, "leave_kind": R.SICK, "leave_length": R.FULL, "mc": "none"})

    def test_what_the_box_never_changes(self):
        self.assertIn("dikunci", R.problem(state(locked=True), ask()))
        self.assertIn("masa kerja", R.problem(state(outside=True), ask()))
        lobam = {"id": "x", "reason": "Kerja di Lobam", "one_day": False, "range": "01-11-2026 – seterusnya"}
        self.assertIn("Karyawan → Tidak wajib absen", R.problem(state(exemption=lobam), ask()))
        week = {"id": "l", "kind": "annual", "mc": "", "label": "Cuti tahunan", "status": "approved", "single": False,
                "range": "02-11-2026 – 07-11-2026"}
        self.assertIn("Cuti & Izin", R.problem(state(leave=week), ask()))
        waiting = dict(week, single=True, status="pending")
        self.assertIn("menunggu persetujuan", R.problem(state(leave=waiting), ask()))

    def test_what_each_choice_needs(self):
        self.assertIsNone(R.problem(state(), ask()))
        self.assertIsNone(R.problem(state(), ask(choice=R.RULE, reason="")))          # no reason needed
        self.assertIn("alasan", R.problem(state(), ask(reason="x")))
        self.assertIsNone(R.problem(state(), ask(reason="UL")))                       # G28-4b
        self.assertIn("Tidak ada tap", R.problem(state(has_taps=False), ask()))
        self.assertIn("Tidak ada tap", R.problem(state(has_taps=False), ask(choice=R.WRONG)))
        self.assertIn("jam masuk", R.problem(state(), ask(choice=R.TIMES)))
        self.assertIsNone(R.problem(state(has_taps=False), ask(choice=R.TIMES, clock_in=time(8))))
        self.assertIn("Bukan hari kerja", R.problem(state(working=False), ask(choice=R.AWAY)))
        self.assertIn("Pilih jenisnya", R.problem(state(), ask(choice=R.LEAVE)))
        self.assertIn("Sakit dicatat 1 hari", R.problem(state(), ask(choice=R.LEAVE, leave_kind=R.SICK,
                                                                     leave_length=R.HALF, mc="ok")))
        self.assertIn("surat dokter", R.problem(state(), ask(choice=R.LEAVE, leave_kind=R.SICK)))
        self.assertIsNone(R.problem(state(), ask(choice=R.LEAVE, leave_kind=R.SICK, mc="none")))
        self.assertIsNone(R.problem(state(), ask(choice=R.LEAVE, leave_kind=R.UNPAID, leave_length=R.HALF)))

    def test_no_lembur_for_someone_without_the_right(self):
        self.assertIn("tidak berhak upah lembur", R.problem(state(eligible=False), ask(overtime=120)))
        self.assertIsNone(R.problem(state(eligible=False), ask(overtime=0)))
        self.assertIsNone(R.problem(state(eligible=False), ask(overtime=None)))
        self.assertEqual(R.suggested_overtime(129, False, None, False), 0)
        self.assertEqual(R.suggested_overtime(129, False, None, True), 129)
        self.assertEqual(R.suggested_overtime(300, False, 240, True), 240)          # the company limit, working day
        self.assertEqual(R.suggested_overtime(300, True, 240, True), 300)           # a rest day: every hour counts

    def test_consequences_in_plain_words(self):
        b = {"status_label": "Terlambat", "overtime_paid": 120, "overtime_open": 0, "meals": 1, "annual_left": 12.0}
        a = {"status_label": "Tidak wajib absen", "overtime_paid": 0, "overtime_open": 0, "meals": 0, "annual_left": 11.5}
        self.assertEqual(R.consequences(b, a), ["Terlambat → Tidak wajib absen.", "Lembur 2 j tidak dibayar lagi.",
                                                "Uang makan 1x → 0x.", "Sisa cuti tahunan 12 → 11,5 hari."])
        self.assertEqual(R.consequences(b, b), [])
        self.assertEqual((R.hm(129), R.hm(120), R.hm(30)), ("2 j 9 mnt", "2 j", "30 mnt"))


class DayResolveApiTests(base.PayRunTests):
    def send(self, emp, d, choice, status=200, **body):
        data = {"employee": str(emp.id), "date": d, "choice": choice, "reason": "Alasan dari buku"}
        data.update(body)
        r = self.client.post(URL, data, format="json")
        self.assertEqual(r.status_code, status, getattr(r, "data", None))
        return r.data

    def day(self, emp, d):
        return AttendanceDay.objects.filter(employee=emp, date=date.fromisoformat(d)).first()

    def test_the_day_as_it_stands(self):
        data = self.client.get(URL, {"employee": str(self.andi.id), "date": "2026-10-06"}).data
        self.assertEqual((data["current"]["choice"], data["facts"]["in"], data["effect"]["rupiah"]), ("", "08:30", "-12500"))
        self.assertTrue(next(c for c in data["choices"] if c["key"] == R.FORGIVE)["ok"])
        budi = self.client.get(URL, {"employee": str(self.budi.id), "date": "2026-10-07"}).data      # no taps at all
        self.assertFalse(next(c for c in budi["choices"] if c["key"] == R.FORGIVE)["ok"])
        self.assertEqual(self.client.get(URL, {"employee": "x"}).status_code, 400)

    def test_a_dry_run_shows_the_rupiah_and_saves_nothing(self):
        data = self.send(self.andi, "2026-10-06", R.FORGIVE, dry_run=True)
        self.assertEqual((data["saved"], data["before"]["rupiah"], data["after"]["rupiah"], data["delta"]),
                         (False, "-12500", "0", "12500"))
        day = self.day(self.andi, "2026-10-06")
        self.assertEqual((day.decision, day.waive_late), ("", False))
        self.assertFalse(AuditEntry.objects.filter(action="attendance.resolve").exists())
        data = self.send(self.andi, "2026-10-06", R.FORGIVE)                         # now for real: the same answer
        self.assertEqual((data["saved"], data["after"]["rupiah"]), (True, "0"))
        day.refresh_from_db()
        self.assertEqual((day.decision, day.waive_late), ("approved", True))
        self.assertEqual(data["day"]["current"]["choice"], R.FORGIVE)
        self.assertTrue(AuditEntry.objects.filter(action="attendance.resolve").exists())

    def test_rule_keeps_the_lembur_the_taps_show(self):
        data = self.send(self.andi, "2026-10-03", R.RULE, reason="")                # 17:00 -> 21:36, was approved 276
        self.assertEqual(self.day(self.andi, "2026-10-03").overtime_approved_minutes, 276)
        self.assertEqual(data["after"]["rupiah"], data["before"]["rupiah"])
        data = self.send(self.andi, "2026-10-03", R.RULE, reason="", overtime=0)     # "tidak dibayar": said, not silent
        self.assertIsNone(self.day(self.andi, "2026-10-03").overtime_approved_minutes)
        self.assertTrue(any("tidak dibayar lagi" in c for c in data["consequences"]), data["consequences"])

    def test_clock_times_for_a_day_without_taps(self):
        data = self.send(self.budi, "2026-10-07", R.TIMES, clock_in="08:00", clock_out="19:00")
        self.assertEqual((data["before"]["rupiah"], data["after"]["overtime_paid"], data["after"]["rupiah"]),
                         ("-100000", 120, "40000"))                                 # 2 j x 12.500 + 1 x 15.000
        self.budi.overtime_eligible = False
        self.budi.save()
        self.send(self.budi, "2026-10-08", R.TIMES, status=400, clock_in="08:00", clock_out="19:00", overtime=60)
        data = self.send(self.budi, "2026-10-08", R.TIMES, clock_in="08:00", clock_out="19:00")
        self.assertEqual((data["after"]["overtime_paid"], data["after"]["rupiah"]), (0, "0"))
        self.assertTrue(any("tidak berhak upah lembur" in c for c in data["consequences"]), data["consequences"])

    def test_sick_on_a_day_with_taps_sets_the_taps_aside(self):
        """Mentari, 2 Nov: came in, went home sick, no doctor's letter: one step instead of four."""
        data = self.send(self.andi, "2026-10-06", R.LEAVE, leave_kind=R.SICK, mc="none", reason="Sakit, pulang")
        leave = LeaveRequest.objects.get(employee=self.andi, start_date=date(2026, 10, 6))
        self.assertEqual((leave.kind, leave.mc, leave.status), ("sick", "none", "approved"))
        self.assertEqual(self.day(self.andi, "2026-10-06").decision, "rejected")
        self.assertTrue(data["after"]["rupiah"].startswith("-"))
        self.assertNotEqual(data["after"]["rupiah"], "-12500")                       # a day cut, not the late fine
        data = self.send(self.andi, "2026-10-06", R.LEAVE, leave_kind=R.SICK, mc="ok", reason="Surat dokter datang")
        self.assertEqual((data["after"]["rupiah"], LeaveRequest.objects.get(pk=leave.pk).mc), ("0", "ok"))
        self.assertEqual(LeaveRequest.objects.filter(employee=self.andi, status="approved").count(), 1)

    def test_a_new_choice_replaces_the_old_one(self):
        self.send(self.budi, "2026-10-07", R.LEAVE, leave_kind=R.ANNUAL)
        self.assertTrue(LeaveRequest.objects.filter(employee=self.budi, start_date=date(2026, 10, 7),
                                                    status="approved").exists())
        data = self.send(self.budi, "2026-10-07", R.RULE, reason="")                # back to the rule: tidak hadir
        self.assertEqual(data["after"]["rupiah"], "-100000")
        self.assertEqual(LeaveRequest.objects.get(employee=self.budi, start_date=date(2026, 10, 7)).status, "cancelled")
        data = self.send(self.budi, "2026-10-20", R.AWAY, reason="Belanja alat")      # was izin tanpa upah
        self.assertEqual(LeaveRequest.objects.get(employee=self.budi, start_date=date(2026, 10, 20)).status, "cancelled")
        self.assertEqual(AttendanceExemption.objects.get(employee=self.budi).reason, "Tugas luar: Belanja alat")
        self.assertEqual(data["after"]["rupiah"], "0")
        self.send(self.andi, "2026-10-06", R.AWAY, reason="Belanja alat genset")
        self.send(self.andi, "2026-10-06", R.FORGIVE)                                   # the tugas luar goes
        self.assertFalse(AttendanceExemption.objects.filter(employee=self.andi).exists())

    def test_half_day_of_cuti(self):
        data = self.send(self.andi, "2026-10-06", R.LEAVE, leave_kind=R.ANNUAL, leave_length=R.HALF)
        self.assertEqual(self.day(self.andi, "2026-10-06").half_day_leave, "paid")
        self.assertEqual((data["after"]["rupiah"], data["before"]["annual_left"], data["after"]["annual_left"]),
                         ("0", 12.0, 11.5))
        self.send(self.andi, "2026-10-06", R.WRONG, reason="Bukan dia")              # ½ day gone, tap set aside
        day = self.day(self.andi, "2026-10-06")
        self.assertEqual((day.decision, day.half_day_leave), ("rejected", ""))

    def test_refused_days(self):
        LeaveRequest.objects.create(organization=self.org, employee=self.budi, kind="annual", status="approved",
                                    start_date=date(2026, 10, 12), end_date=date(2026, 10, 13), days=2)
        self.assertIn("Cuti & Izin", self.send(self.budi, "2026-10-12", R.WRONG, status=400)["message"])
        run = self.make_run()
        resp = self.client.post(f"{base.RUNS}{run['id']}/lock/", {"action": "lock"}, format="json")
        self.assertEqual(resp.data["run"]["status"], "locked")
        self.assertIn("dikunci", self.send(self.andi, "2026-10-06", R.FORGIVE, status=400)["message"])

    def test_other_companies(self):
        from apps.authentication.models import CustomUser
        from apps.organizations.models import Organization, OrganizationMembership
        other = Organization.objects.create(name="PT Lain")
        u = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="Lain")
        OrganizationMembership.objects.create(organization=other, user=u, role="hr")
        self.client.force_authenticate(u)
        self.send(self.andi, "2026-10-06", R.FORGIVE, status=404)
        self.assertEqual(self.client.get(URL, {"employee": str(self.andi.id), "date": "2026-10-06"}).status_code, 404)

    def test_half_day_keeps_its_lembur(self):                                      # G28-4c (Ganda, 9 Nov)
        data = self.send(self.andi, "2026-10-03", R.LEAVE, leave_kind=R.ANNUAL, leave_length=R.HALF)
        day = self.day(self.andi, "2026-10-03")
        self.assertEqual((day.half_day_leave, day.overtime_approved_minutes), ("paid", 276))
        self.assertFalse(any("tidak dibayar lagi" in c for c in data["consequences"]), data["consequences"])
        self.send(self.andi, "2026-10-03", R.LEAVE, leave_kind=R.ANNUAL, leave_length=R.HALF, overtime=0)
        self.assertIsNone(self.day(self.andi, "2026-10-03").overtime_approved_minutes)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(DayResolveApiTests, _name, None)
