"""
G35-1 (19 Des 2026): until when a worker may ask for a day that has passed (ask_deadline.py): the period's end + the
company's own number of days, never past payday, never on a locked payroll; the atasan decides until HR locks.
Made-up company of test_g25_5b2 (Andi is the atasan of Budi, who forgot to tap out on Thu 22 Oct 2026), here with the
period 26 Sep - 25 Okt and payday the 5th.
"""
import importlib
from datetime import date, datetime
from unittest import mock

from django.apps import apps as django_apps
from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import ask_deadline as A
from apps.attendance.models import AttendanceExemption, ClockEvent, DutyRequest, LatePermitRequest
from apps.attendance.tests import test_g25_5b2 as base
from apps.organizations.models import Organization
from apps.payroll.models import PayrollSettings, PayRun
from apps.payroll.tests.test_payrun import RUNS, WIB

URL = base.URL
DL = "/api/worker/overtime/dl/"
HOME = "/api/worker/overtime/"
SETTINGS = "/api/hr/payroll/settings/"


class LastDayTests(SimpleTestCase):
    def test_last_day(self):
        for end, pay_day, days, want in (
                ((2026, 12, 25), 5, 5, (2026, 12, 30)), ((2026, 12, 25), 5, 0, (2026, 12, 25)),
                ((2026, 12, 25), 5, 31, (2027, 1, 4)),                       # not on or after payday
                ((2027, 1, 31), 5, 3, (2027, 2, 3)), ((2027, 1, 31), 5, 5, (2027, 2, 4)),      # a calendar-month company
                ((2026, 12, 25), 26, 5, (2026, 12, 25)),                     # paid the next day: never before the end
                ((2027, 2, 28), 31, 5, (2027, 3, 5)), ((2026, 12, 25), 25, 31, (2027, 1, 24))):
            self.assertEqual(A.last_day(date(*end), pay_day, days), date(*want), (end, pay_day, days))


class DeadlineTests(base.ForgotApiTests):
    def setUp(self):
        super().setUp()
        self.days(5)

    def days(self, n, **kw):
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=26, pay_day=5, ask_days_after=n, **kw)

    def on(self, *d):
        """Make it 10:00 on that day for the rest of the test."""
        day, real = date(*d), dj_timezone.localdate
        for p in (mock.patch("django.utils.timezone.now", return_value=datetime(*d, 10, tzinfo=WIB)),
                  mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: day if value is None else real(value, timezone))):
            p.start()
            self.addCleanup(p.stop)

    def lock(self):
        PayRun.objects.create(organization=self.org, name="Payroll Oktober 2026", status=PayRun.Status.LOCKED,
                              period_start=date(2026, 9, 26), period_end=date(2026, 10, 25))

    def ask_dl(self, d="2026-10-06"):
        self.as_(self.budi)
        return self.client.post(DL, {"start_date": d, "end_date": d, "task": "Belanja alat"}, format="json")

    # ── asking ──
    def test_the_last_day_and_the_day_after(self):
        self.on(2026, 10, 30)
        self.assertEqual(self.ask().status_code, 201)
        self.client.post(f"{URL}{self.pending_id()}/withdraw/")
        self.on(2026, 10, 31)
        r = self.ask()
        self.assertEqual(r.status_code, 400)
        self.assertIn("sudah selesai (30-10-2026)", r.data["message"])
        chk = self.client.get(f"{URL}check/", {"date": "2026-10-22", "kind": "out", "time": "17:00"}).data
        self.assertIn("sudah selesai (30-10-2026)", chk["problem"])                        # the phone says the same

    def test_zero_is_the_old_rule_and_a_lock_always_wins(self):
        self.days(0)
        self.assertIn("sudah selesai (25-10-2026)", self.ask().data["message"])            # today is 26 Okt
        self.assertIn("sudah selesai (25-10-2026)", self.ask_dl().data["message"])
        self.days(5)
        self.lock()
        self.assertIn("dikunci", self.ask().data["message"])
        self.assertIn("dikunci", self.ask_dl().data["message"])

    def test_every_company_has_its_own_number(self):
        other = Organization.objects.create(name="PT Tetangga")
        PayrollSettings.objects.create(organization=other, period_start_day=1, pay_day=5, ask_days_after=2)
        d = date(2026, 10, 22)
        self.assertEqual((A.deadline(self.org, d), A.deadline(other, d)), (date(2026, 10, 30), date(2026, 11, 2)))

    def test_the_phone_shows_what_is_open(self):
        self.as_(self.budi)
        old = {"start": "2026-09-26", "end": "2026-10-25", "until": "2026-10-30"}
        now = {"start": "2026-10-26", "end": "2026-11-25", "until": "2026-11-30"}
        self.assertEqual(self.client.get(URL).data["ask_open"], [old, now])
        self.assertEqual(self.client.get(HOME).data["ask_open"], [old, now])
        self.on(2026, 10, 31)
        self.assertEqual(self.client.get(URL).data["ask_open"], [now])
        self.on(2026, 10, 26)
        self.lock()
        self.assertEqual(self.client.get(URL).data["ask_open"], [now])

    # ── deciding ──
    def test_a_late_atasan_still_decides_until_hr_locks(self):
        self.on(2026, 10, 30)
        x_id = self.ask().data["mine"][0]["id"]
        self.on(2026, 11, 3)
        self.as_(self.andi)
        self.assertTrue(self.client.get(URL).data["team"]["waiting"][0]["can_decide"])
        self.assertEqual(self.decide(x_id).status_code, 200)
        self.assertEqual(ClockEvent.objects.filter(source="forgot").count(), 1)
        self.assertEqual(self.client.post(f"{URL}{x_id}/cancel/").status_code, 200)        # and undoes a mistake
        self.on(2026, 10, 30)
        self.assertEqual(self.ask().status_code, 201)
        self.lock()
        r = self.decide(self.pending_id())
        self.assertEqual(r.status_code, 400)
        self.assertIn("dikunci", r.data["message"])

    def test_tugas_luar_asked_late_is_not_stuck(self):
        self.on(2026, 10, 30)
        self.assertEqual(self.ask_dl().status_code, 201)                                   # for 6 Okt: 24 days ago
        x = DutyRequest.objects.get(employee=self.budi)
        self.on(2026, 11, 2)
        self.as_(self.andi)
        self.assertTrue(self.client.get(HOME).data["team"]["dl"]["waiting"][0]["can_decide"])
        r = self.client.post(f"{DL}{x.pk}/decide/", {"decision": "approved"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(AttendanceExemption.objects.filter(employee=self.budi).count(), 1)
        self.assertEqual(self.client.post(f"{DL}{x.pk}/cancel/").status_code, 200)
        self.assertFalse(AttendanceExemption.objects.filter(employee=self.budi).exists())

    # ── HR ──
    def test_hr_is_warned_before_locking_never_stopped(self):
        self.ask()
        LatePermitRequest.objects.create(organization=self.org, employee=self.budi, date=date(2026, 10, 23),
                                         until="09:00", reason="Antar anak")
        DutyRequest.objects.create(organization=self.org, employee=self.budi, start=date(2026, 9, 24), end=date(2026, 9, 26),
                                   task="Belanja", status="approved")
        other = Organization.objects.create(name="PT Tetangga")
        self.assertEqual(A.waiting_requests(other, date(2026, 9, 26), date(2026, 10, 25)), {"total": 0, "text": ""})
        self.assertEqual(A.waiting_requests(self.org, date(2026, 9, 26), date(2026, 10, 25)),
                         {"total": 2, "text": "1 lupa finger, 1 izin terlambat"})
        self.client.force_authenticate(self.hr)
        run = self.make_run()
        self.assertEqual(run["waiting_requests"]["total"], 2)
        r = self.client.post(f"{RUNS}{run['id']}/lock/", {"action": "lock"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(r.data["run"]["waiting_requests"])

    def test_settings(self):
        self.client.force_authenticate(self.hr)
        self.assertEqual(self.client.get(SETTINGS).data["settings"]["ask_days_after"], 5)
        self.assertEqual(self.client.patch(SETTINGS, {"ask_days_after": 32}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(SETTINGS, {"ask_days_after": 0}, format="json").status_code, 200)

    def test_a_new_company_gets_5_an_existing_one_keeps_its_rule(self):
        new = Organization.objects.create(name="PT Baru")
        self.assertEqual(PayrollSettings.for_org(new).ask_days_after, 5)
        importlib.import_module("apps.payroll.migrations.0028_ask_days_after").keep_todays_rule(django_apps, None)
        self.assertEqual(PayrollSettings.for_org(new).ask_days_after, 0)


for _name in [n for n in vars(base.ForgotApiTests) if n.startswith("test_")]:             # they run in test_g25_5b2
    setattr(DeadlineTests, _name, None)
