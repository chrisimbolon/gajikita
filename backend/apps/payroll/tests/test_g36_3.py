"""
G36-3 (20 Des 2026): days without a machine file are not "tidak hadir" for HR, and the payroll says so before it is
calculated or locked. Its numbers stay the same. Made-up people of test_payrun (PT Beton Bintan, 26 Sep - 25 Okt, today
26 Okt; Budi has no taps on 7 and 8 Okt), here with a finger machine whose data goes to the 6th.
"""
from datetime import date, datetime
from unittest import mock

from django.test import SimpleTestCase

from apps.attendance import coverage as C
from apps.attendance.models import AttendanceDay, ClockEvent, FingerprintMachine
from apps.organizations.models import Organization
from apps.payroll.tests import test_payrun as base
from apps.payroll.tests.test_payrun import RUNS, WIB, at

RINGKASAN = "/api/hr/attendance/ringkasan/"
GAP = "/api/hr/payroll/machine-gap/"
D = date


class PureTests(SimpleTestCase):
    def test_words_and_old_files(self):
        self.assertEqual(C.span_text(D(2026, 12, 16), D(2026, 12, 19)), "16–19 Des")
        self.assertEqual(C.span_text(D(2026, 11, 28), D(2026, 12, 2)), "28 Nov – 2 Des")
        self.assertEqual(C.span_text(D(2026, 12, 16), D(2026, 12, 16)), "16 Des")
        self.assertEqual(C.fresh(D(2026, 10, 6), D(2026, 11, 20)), D(2026, 10, 6))           # 45 days
        self.assertIsNone(C.fresh(D(2026, 10, 6), D(2026, 11, 21)))                          # nobody is sending it any more

    def test_what_is_not_judged(self):
        t = {"date": D(2026, 12, 16), "absent": True, "one_tap": False, "status": "absent", "decision": "", "hr_fixed": False,
             "forgiven": False, "locked": False}
        see = lambda covered=D(2026, 12, 15), **kw: C.not_judged({**t, **kw}, covered, D(2026, 12, 19))
        self.assertTrue(see())
        self.assertTrue(see(absent=False, one_tap=True))
        self.assertFalse(see(covered=D(2026, 12, 16)))                                       # his file is in: really absent
        self.assertFalse(see(covered=None))                                                  # no machine
        self.assertFalse(see(absent=False, status="on_time"))
        for settled in ({"decision": "rejected"}, {"hr_fixed": True}, {"forgiven": True}, {"locked": True}):
            self.assertFalse(see(**settled), settled)


class MachineGapTests(base.PayRunTests):
    def on(self, *d):
        p = mock.patch("django.utils.timezone.now", return_value=datetime(*d, 10, tzinfo=WIB))
        p.start()
        self.addCleanup(p.stop)

    def machine_until(self, d, emp=None, machine=None):
        """emp's taps up to d came from a machine file imported on the 10th; the days after it are gone."""
        emp = emp or self.andi
        AttendanceDay.objects.filter(employee=emp, date__gt=d).delete()
        ClockEvent.objects.filter(employee=emp).update(source="fingerprint", machine=machine,
                                                       received_at=at(D(2026, 10, 10), 9))

    def see(self, emp):
        r = self.client.get(RINGKASAN, {"employee": str(emp.id), "month": "2026-10"})
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        return r.data, {x["date"]: x for x in r.data["days"]}

    def test_hr_sees_grey_days_without_rupiah(self):
        before, _ = self.see(self.budi)
        self.assertIsNone(before["machine_gap"])                                             # no machine: as it was
        self.assertEqual(before["totals"]["absent_days"], 2)
        self.machine_until(D(2026, 10, 6))
        self.on(2026, 10, 10)
        data, days = self.see(self.budi)
        for iso in ("2026-10-07", "2026-10-08"):
            self.assertEqual((days[iso]["kind"], days[iso]["rupiah"], days[iso]["money"], days[iso]["chips"]),
                             ("nodata", "0", [], []))
        self.assertIn("sampai 6 Okt", days["2026-10-07"]["why"][0])
        self.assertEqual(data["machine_gap"], {"until_text": "6 Okt", "days_text": "7–8 Okt", "days": 2})
        self.assertEqual(data["totals"]["absent_days"], 0)
        self.assertEqual([a for a in data["attention"] if a["kind"] == "absent"], [])
        AttendanceDay.objects.create(organization=self.org, employee=self.budi, date=D(2026, 10, 7), shift=self.shift,
                                     decision="rejected")                                    # HR decided: it counts
        data, days = self.see(self.budi)
        self.assertEqual((days["2026-10-07"]["kind"] != "nodata", data["machine_gap"]["days_text"]), (True, "8 Okt"))

    def test_every_worker_follows_his_own_machine(self):
        office = FingerprintMachine.objects.create(organization=self.org, name="Kantor")
        self.machine_until(D(2026, 10, 6))
        ClockEvent.objects.filter(employee=self.budi).update(source="fingerprint", machine=office,
                                                             received_at=at(D(2026, 10, 26), 8))
        until = C.covered_by_worker(self.org, [self.andi.id, self.budi.id, self.citra.id])
        self.assertEqual((until[self.andi.id], until[self.budi.id]), (D(2026, 10, 6), D(2026, 10, 24)))
        self.assertEqual(until[self.citra.id], D(2026, 10, 24))                              # never tapped: the newest data
        _, days = self.see(self.budi)
        self.assertEqual(days["2026-10-07"]["kind"], "absent")                               # his own file has that day
        other = Organization.objects.create(name="PT Tetangga")
        self.assertEqual(C.covered_by_worker(other, ["x"]), {"x": None})

    def test_the_payroll_warns_and_its_numbers_stay(self):
        self.assertIsNone(self.client.get(GAP, {"month": "2026-10"}).data["machine_gap"])
        plain = self.make_run()
        self.assertIsNone(plain["machine_gap"])
        net = self.line(plain["id"], "Budi")["net"]
        self.client.delete(f"{RUNS}{plain['id']}/")
        ClockEvent.objects.filter(employee=self.andi).update(source="fingerprint", received_at=at(D(2026, 10, 7), 9))
        g = self.client.get(GAP, {"month": "2026-10"}).data["machine_gap"]                   # file of the 7th: to the 6th
        self.assertEqual((g["until"], g["first"], g["until_text"]), ("2026-10-06", "2026-10-07", "6 Okt"))
        self.assertGreaterEqual(g["people"], 1)
        run = self.make_run()
        self.assertEqual(run["machine_gap"], g)
        self.assertEqual(self.line(run["id"], "Budi")["net"], net)                           # a warning, no other number
        r = self.client.post(f"{RUNS}{run['id']}/lock/", {"action": "lock"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)                                         # and no block
        self.assertIsNone(r.data["run"]["machine_gap"])

    def test_it_needs_an_hr_login(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(GAP).status_code, (401, 403))


for _name in [n for n in vars(base.PayRunTests) if n.startswith("test_")]:                  # they run in test_payrun
    setattr(MachineGapTests, _name, None)
