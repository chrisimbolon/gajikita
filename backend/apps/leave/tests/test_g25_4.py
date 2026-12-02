"""
G25-4 (2 Des 2026) — two small things before DKCB goes live:
  1. "Batas pengajuan dari HP" on Pengaturan cuti: each company chooses how early a worker asks for cuti tahunan /
     izin tanpa upah on the phone (H-3, H-2, H-1, Hari H, or also afterwards up to 30 days = the old behaviour and the
     default). Anthony (DKCB): H-1. Sakit and cuti khusus are never limited; HR's paper form never is.
  2. A tugas luar (DL) day reads "Tugas luar · <tugas>" instead of "Tidak wajib absen".
Made-up company and people (test_leave_api's PT Tol Bersih; "today" is Wednesday 28 Oct 2026).
"""
from datetime import date, timedelta

from django.test import SimpleTestCase

from apps.attendance import supervisor
from apps.attendance.day_status import DL_PREFIX, Status, evaluate_day, exempt_label
from apps.attendance.tests.test_exemptions import MON, NOW, SHIFT, WIB
from apps.core.models import AuditEntry
from apps.leave import rules
from apps.leave.models import LeaveRequest
from apps.leave.tests import test_leave_api as base

SETTINGS = "/api/hr/leave/settings/"
TODAY = date(2026, 10, 28)


class NoticeRuleTests(SimpleTestCase):
    def test_the_choices(self):
        self.assertEqual(sorted(rules.NOTICE_CHOICES), [-30, 0, 1, 2, 3])
        self.assertEqual(rules.NOTICE_ANY, -rules.WORKER_BACKDATE_DAYS)

    def test_earliest_and_text(self):
        self.assertIsNone(rules.notice_earliest(rules.NOTICE_ANY, TODAY))
        self.assertIsNone(rules.notice_earliest(None, TODAY))
        self.assertEqual(rules.notice_earliest(0, TODAY), TODAY)
        self.assertEqual(rules.notice_earliest(2, TODAY), TODAY + timedelta(days=2))
        self.assertEqual(rules.notice_text(rules.NOTICE_ANY, TODAY), "")
        self.assertIn("H-1: mulai paling cepat besok", rules.notice_text(1, TODAY))
        self.assertIn("Hari H: mulai paling cepat hari ini", rules.notice_text(0, TODAY))
        self.assertIn("30-10-2026", rules.notice_text(2, TODAY))

    def test_which_requests_are_refused(self):
        self.assertIsNone(rules.notice_problem(rules.ANNUAL, TODAY + timedelta(days=1), TODAY, 1))
        self.assertIn("H-1", rules.notice_problem(rules.ANNUAL, TODAY, TODAY, 1))
        self.assertIn("29-10-2026", rules.notice_problem(rules.UNPAID, TODAY, TODAY, 1))
        self.assertIsNone(rules.notice_problem(rules.SICK, TODAY - timedelta(days=3), TODAY, 2))       # never limited
        self.assertIsNone(rules.notice_problem(rules.SPECIAL, TODAY, TODAY, 3))
        self.assertIsNone(rules.notice_problem(rules.ANNUAL, TODAY, TODAY, 0))
        self.assertIn("Hari H", rules.notice_problem(rules.ANNUAL, TODAY - timedelta(days=1), TODAY, 0))
        self.assertIsNone(rules.notice_problem(rules.ANNUAL, TODAY - timedelta(days=5), TODAY, rules.NOTICE_ANY))

    def test_check_request_only_limits_the_phone(self):
        common = dict(kind=rules.ANNUAL, special_reason="", start=TODAY, end=TODAY, days=1, annual_left=12,
                      today=TODAY, notice_days=1)
        self.assertIn("start_date", rules.check_request(by_worker=True, **common))
        self.assertEqual(rules.check_request(by_worker=False, **common), {})              # HR's paper form


class DLLabelTests(SimpleTestCase):
    def test_a_dl_day_reads_tugas_luar(self):
        r = evaluate_day(MON, SHIFT, [], NOW, WIB, exempt="Tugas luar: Belanja alat TMS")
        self.assertEqual((r.status, r.label, r.note), (Status.EXEMPT, "Tugas luar · Belanja alat TMS",
                                                       "Tugas luar: Belanja alat TMS"))
        r = evaluate_day(MON, SHIFT, [], NOW, WIB, exempt="Kerja di Lobam")                  # unchanged (G12i)
        self.assertEqual((r.label, r.note), ("Tidak wajib absen", "Tidak wajib absen: Kerja di Lobam"))
        self.assertEqual(exempt_label(""), "Tidak wajib absen")

    def test_the_same_words_everywhere(self):
        self.assertEqual(DL_PREFIX, supervisor.DL_PREFIX)


class NoticeApiTests(base.LeaveApiTests):
    def set_notice(self, n):
        self.as_("hr")
        r = self.client.patch(SETTINGS, {"notice_days": n}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return r

    def today_only(self, who, kind="annual"):
        return self.ask(who, kind=kind, start_date="2026-10-28", end_date="2026-10-28")

    def test_default_keeps_the_old_behaviour(self):
        self.as_(self.budi)
        self.assertEqual(self.client.get(base.MINE).data["notice"],
                         {"days": -30, "kinds": ["annual", "unpaid"], "earliest": None, "text": ""})
        self.assertEqual(self.today_only(self.budi).status_code, 201)

    def test_h_minus_1(self):
        r = self.set_notice(1)
        self.assertEqual(r.data["settings"]["notice_days"], 1)
        self.assertIn("batas pengajuan cuti dari HP", AuditEntry.objects.get(action="leave.settings").summary)
        self.as_(self.budi)
        notice = self.client.get(base.MINE).data["notice"]
        self.assertEqual((notice["days"], notice["earliest"]), (1, "2026-10-29"))
        r = self.today_only(self.budi)
        self.assertEqual(r.status_code, 400)
        self.assertIn("H-1", r.data["message"])
        self.assertEqual(self.today_only(self.budi, kind="unpaid").status_code, 400)
        self.assertEqual(self.today_only(self.budi, kind="sick").status_code, 201, "sakit is never limited")
        r = self.ask(self.budi, start_date="2026-10-29", end_date="2026-10-29")
        self.assertEqual(r.status_code, 201, r.data)
        self.as_("hr")                                                                  # HR's paper form: any date
        r = self.client.post(base.HR, {"employee": str(self.budi.id), "kind": "annual", "start_date": "2026-10-27",
                                       "end_date": "2026-10-27", "reason": "Formulir"}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(LeaveRequest.objects.filter(employee=self.budi).count(), 3)

    def test_hari_h_and_only_the_offered_choices(self):
        self.set_notice(0)
        self.assertEqual(self.today_only(self.budi).status_code, 201)
        self.assertEqual(self.ask(self.budi, start_date="2026-10-27", end_date="2026-10-27").status_code, 400)
        self.as_("hr")
        self.assertEqual(self.client.patch(SETTINGS, {"notice_days": 5}, format="json").status_code, 400)
        self.as_(self.budi)
        self.assertEqual(self.client.patch(SETTINGS, {"notice_days": 1}, format="json").status_code, 403)


for _name in [n for n in dir(base.LeaveApiTests) if n.startswith("test_")]:
    setattr(NoticeApiTests, _name, None)
