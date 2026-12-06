"""
G25-5b-2 (5 Des 2026): lupa finger on the phone. Anthony (WA 3 Des): a forgotten tap is tolerated through "apply lupa
finger": the worker asks for the ONE missing tap (masuk / pulang, the time, a reason), his atasan approves; approved =
a tap at that time, so the day is complete (no "tap sekali" ½ day). Made-up company, people and times (test_payrun's
PT Beton Bintan: Andi is the atasan of Budi; "now" is Monday 26 Oct 2026 10:00; payroll period = the calendar month).
"""
from datetime import date, datetime, time
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import forgot_rules as F
from apps.attendance.checklist import build as checklist
from apps.attendance.models import AttendanceDay, ClockEvent, ForgotTapRequest
from apps.attendance.review import evaluate
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 26)
DAY = date(2026, 10, 22)                         # Budi tapped in at 07:55 and forgot to tap out
URL = "/api/worker/forgot/"
NOW = datetime(2026, 10, 26, 10, 0)


class RuleTests(SimpleTestCase):
    def test_night_shift_pulang_is_the_next_day(self):
        self.assertEqual(F.moment(DAY, time(5, 10), F.OUT, time(20), time(5)), datetime(2026, 10, 23, 5, 10))
        self.assertEqual(F.moment(DAY, time(19, 55), F.IN, time(20), time(5)), datetime(2026, 10, 22, 19, 55))
        self.assertEqual(F.moment(DAY, time(17), F.OUT, time(8), time(17)), datetime(2026, 10, 22, 17))

    def test_asking(self):
        at = datetime(2026, 10, 22, 17)
        end = date(2026, 10, 31)
        self.assertIsNone(F.ask_problem(F.OUT, DAY, at, NOW, TODAY, True, "Lupa finger pulang", end))
        self.assertIn("belum punya atasan", F.ask_problem(F.OUT, DAY, at, NOW, TODAY, False, "x x x", end))
        self.assertIn("masuk atau lupa absen pulang", F.ask_problem("switch", DAY, at, NOW, TODAY, True, "xxx", end))
        self.assertIn("belum lewat", F.ask_problem(F.OUT, date(2026, 10, 27), at, NOW, TODAY, True, "xxx", end))
        self.assertIn("Jamnya belum lewat", F.ask_problem(F.OUT, TODAY, datetime(2026, 10, 26, 17), NOW, TODAY,
                                                          True, "xxx", end))
        self.assertIn("sudah selesai", F.ask_problem(F.OUT, DAY, at, NOW, TODAY, True, "xxx", date(2026, 10, 25)))
        self.assertIn("Tulis alasannya", F.ask_problem(F.OUT, DAY, at, NOW, TODAY, True, " a ", end))
        self.assertIn("terlalu panjang", F.ask_problem(F.OUT, DAY, at, NOW, TODAY, True, "x" * 201, end))

    def test_the_day_must_miss_that_tap(self):
        tin, tout = datetime(2026, 10, 22, 7, 55), datetime(2026, 10, 22, 17)
        self.assertIsNone(F.day_problem(F.OUT, tout, tin, None))
        self.assertIsNone(F.day_problem(F.IN, tin, None, tout))
        self.assertIn("tidak ada tap sama sekali", F.day_problem(F.OUT, tout, None, None))
        self.assertIn("sudah ada (jam 07:55)", F.day_problem(F.IN, tin, tin, None))
        self.assertIn("sudah ada (jam 17:00)", F.day_problem(F.OUT, tout, None, tout))
        self.assertIn("sesudah jam masuk (07:55)", F.day_problem(F.OUT, datetime(2026, 10, 22, 7), tin, None))
        self.assertIn("sebelum jam pulang (17:00)", F.day_problem(F.IN, datetime(2026, 10, 22, 18), None, tout))

    def test_deciding_and_cancelling(self):
        end = date(2026, 10, 31)
        self.assertIsNone(F.decide_problem(F.PENDING, F.APPROVED, TODAY, end))
        self.assertIn("Setujui atau Tolak", F.decide_problem(F.PENDING, "maybe", TODAY, end))
        self.assertIn("sudah diputuskan", F.decide_problem(F.APPROVED, F.APPROVED, TODAY, end))
        self.assertIn("sudah selesai", F.decide_problem(F.PENDING, F.APPROVED, TODAY, date(2026, 10, 25)))
        self.assertIsNone(F.cancel_problem(F.APPROVED, TODAY, end))
        self.assertIn("sudah disetujui", F.cancel_problem(F.REJECTED, TODAY, end))


class ForgotApiTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        real = dj_timezone.localdate
        patcher = mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: TODAY if value is None else real(value, timezone))
        patcher.start()
        self.addCleanup(patcher.stop)
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=1)
        Employee.objects.filter(pk=self.budi.pk).update(mandor=self.andi)
        for e, phone in ((self.andi, "081200000001"), (self.budi, "081200000002"), (self.citra, "081200000003")):
            enable_login(e, phone)
            e.refresh_from_db()
        self.day = AttendanceDay.objects.get(employee=self.budi, date=DAY)
        self.day.events.filter(kind="out").delete()

    def as_(self, e):
        self.client.force_authenticate(e.user)

    def ask(self, e=None, d=DAY, kind="out", at="17:00", reason="Lupa finger pulang, buru-buru"):
        self.as_(e or self.budi)
        return self.client.post(URL, {"date": d.isoformat(), "kind": kind, "time": at, "reason": reason}, format="json")

    def decide(self, x_id, decision="approved", note="", by=None):
        self.as_(by or self.andi)
        return self.client.post(f"{URL}{x_id}/decide/", {"decision": decision, "note": note}, format="json")

    def pending_id(self):
        return str(ForgotTapRequest.objects.get(employee=self.budi, status="pending").pk)

    def test_ask_approve_and_the_day_is_complete(self):
        before = evaluate(AttendanceDay.objects.get(pk=self.day.pk))
        self.assertTrue(before.half_day)                                         # tap sekali
        r = self.ask()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["mine"][0]["status"], r.data["mine"][0]["time"]), ("pending", "17:00"))
        x_id = r.data["mine"][0]["id"]
        self.as_(self.andi)
        self.assertEqual(self.client.get(URL, {"brief": "1"}).data, {"to_decide": 1})
        team = self.client.get(URL).data["team"]
        self.assertEqual(([w["id"] for w in team["waiting"]], team["waiting"][0]["can_decide"]), ([x_id], True))

        r = self.decide(x_id)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn("ditambahkan", r.data["message"])
        ev = ClockEvent.objects.get(day=self.day, kind="out")
        self.assertEqual((ev.source, dj_timezone.localtime(ev.occurred_at).strftime("%H:%M")), ("forgot", "17:00"))
        after = evaluate(AttendanceDay.objects.get(pk=self.day.pk))
        self.assertEqual((after.half_day, after.status), (False, "on_time"))
        self.assertEqual(ForgotTapRequest.objects.get(pk=x_id).event_id, ev.pk)
        actions = sorted(AuditEntry.objects.filter(target_id=x_id).values_list("action", flat=True))
        self.assertEqual(actions, ["attendance.forgot_ask", "attendance.forgot_decide"])
        f = checklist(self.org, "2026-10")["forgot"]
        self.assertEqual((f["approved"], f["waiting"], f["rows"][0]["atasan"]), (1, 0, "Andi"))

    def test_what_the_phone_refuses(self):
        self.assertIn("sudah ada (jam 07:55)", self.ask(kind="in", at="07:50").data["message"])
        self.assertIn("sesudah jam masuk", self.ask(at="07:55").data["message"])   # G27-5: 07:00 = next morning now
        self.assertIn("tidak ada tap sama sekali", self.ask(d=date(2026, 10, 7)).data["message"])   # absent that day
        self.assertIn("belum lewat", self.ask(d=date(2026, 10, 27)).data["message"])
        self.assertIn("Jamnya belum lewat", self.ask(d=TODAY, at="17:00").data["message"])
        self.assertIn("belum punya atasan", self.ask(e=self.citra).data["message"])
        self.assertEqual(self.ask().status_code, 201)
        self.assertIn("Sudah ada pengajuan", self.ask(at="17:30").data["message"])

    def test_the_finger_file_brought_it_first(self):
        x_id = self.ask().data["mine"][0]["id"]
        ClockEvent.objects.create(organization=self.org, day=self.day, employee=self.budi, kind="out",
                                  source="fingerprint", occurred_at=base.at(DAY, 17, 5), received_at=base.at(DAY, 17, 5))
        r = self.decide(x_id)
        self.assertEqual(r.status_code, 400)
        self.assertIn("sudah ada (jam 17:05)", r.data["message"])
        self.assertFalse(ClockEvent.objects.filter(source="forgot").exists())

    def test_refuse_withdraw_and_cancel(self):
        a = self.ask().data["mine"][0]["id"]
        r = self.decide(a, "rejected", note="Saya lihat dia pulang jam 15")
        self.assertEqual(ForgotTapRequest.objects.get(pk=a).status, "rejected")
        self.assertIn("ditolak", r.data["message"])
        self.assertEqual(self.ask(at="16:30").status_code, 201)
        b = self.pending_id()
        self.assertEqual(self.client.post(f"{URL}{b}/withdraw/").status_code, 200)
        self.assertEqual(ForgotTapRequest.objects.get(pk=b).status, "cancelled")
        self.assertEqual(self.ask().status_code, 201)
        c = self.pending_id()
        self.as_(self.budi)                                                       # not his own atasan
        self.assertEqual(self.client.post(f"{URL}{c}/decide/", {"decision": "approved"}, format="json").status_code, 403)
        self.decide(c)
        self.as_(self.andi)
        recent = {x["id"]: x for x in self.client.get(URL).data["team"]["recent"]}
        self.assertTrue(recent[c]["can_cancel"])
        r = self.client.post(f"{URL}{c}/cancel/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(ClockEvent.objects.filter(source="forgot").exists())
        self.assertEqual(ForgotTapRequest.objects.get(pk=c).status, "cancelled")

    def test_locked_and_closed_periods(self):
        AttendanceDay.objects.filter(pk=self.day.pk).update(is_locked=True)
        self.assertIn("dikunci", self.ask().data["message"])
        AttendanceDay.objects.filter(pk=self.day.pk).update(is_locked=False)
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=26)   # 26 Sep - 25 Okt: over
        self.assertIn("sudah selesai", self.ask().data["message"])


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(ForgotApiTests, _name, None)
