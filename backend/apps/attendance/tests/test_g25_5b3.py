"""
G25-5b-3 (5 Des 2026): izin terlambat on the phone. Anthony (WA 3 Des): "izin terlambat yang disetujui SPV tidak
dihitung UL". The worker asks (today or later) with "datang paling lambat jam" and a reason; his atasan decides.
Approved and he came by then: the late table does not cut that day; the per-minute fine follows "Izin terlambat tetap
didenda per menit" (default on, Q41). Came later: the normal rules.
Made-up people: test_payrun's PT Beton Bintan (Andi is Budi's atasan; "now" Monday 26 Oct 2026 10:00) and
test_g13_4's PT Contoh Telat Lama (Lama Contoh: 5 Okt came 09:00, shift 08:00-17:00, Rp 500 / minute, 5 min tolerance).
"""
from datetime import date, datetime, time
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import late_permit_rules as P
from apps.attendance.models import LatePermitRequest
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.payroll import engine
from apps.payroll.engine import LatePart, LateRules
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_g13_4 as telat
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 26)
URL = "/api/worker/late-permit/"
UL = {"late": {"minutes": 60, "halves": 2}, "early": {"minutes": 61, "halves": 1}}      # Anthony, 3 Des


class RuleTests(SimpleTestCase):
    def test_asking(self):
        ok = dict(shift_start=time(8), shift_end=time(17))
        self.assertIsNone(P.ask_problem(TODAY, time(9), TODAY, True, "Antar anak", **ok))
        self.assertIsNone(P.ask_problem(date(2026, 11, 26), time(9), TODAY, True, "Antar anak", **ok))
        self.assertIn("belum punya atasan", P.ask_problem(TODAY, time(9), TODAY, False, "xxx", **ok))
        self.assertIn("paling lambat pada hari itu", P.ask_problem(date(2026, 10, 25), time(9), TODAY, True, "xxx", **ok))
        self.assertIn("31 hari", P.ask_problem(date(2026, 11, 27), time(9), TODAY, True, "xxx", **ok))
        self.assertIn("sesudah jam masuk shift (08:00)", P.ask_problem(TODAY, time(8), TODAY, True, "xxx", **ok))
        self.assertIn("sebelum jam pulang shift (17:00)", P.ask_problem(TODAY, time(17), TODAY, True, "xxx", **ok))
        self.assertIsNone(P.ask_problem(TODAY, time(21), TODAY, True, "xxx", shift_start=time(20), shift_end=time(5)))
        self.assertIn("Tulis alasannya", P.ask_problem(TODAY, time(9), TODAY, True, " a ", **ok))

    def test_the_day(self):
        rules = LateRules(LatePart(60, 2), LatePart(61, 1))
        came = datetime(2026, 10, 5, 9, 0)
        self.assertEqual(P.adjust(60, rules, time(9, 30), came, True), (60, LateRules(None, LatePart(61, 1)), True))
        self.assertEqual(P.adjust(60, rules, time(9, 30), came, False), (0, LateRules(None, LatePart(61, 1)), True))
        self.assertEqual(P.adjust(60, rules, time(8, 45), came, True), (60, rules, False))     # came later: normal
        self.assertEqual(P.adjust(60, rules, None, came, True), (60, rules, False))
        self.assertEqual(P.adjust(0, rules, time(9, 30), came, True), (0, rules, False))      # not late: nothing to do
        self.assertEqual(engine.late_split(60, 0, P.adjust(60, rules, time(9, 30), came, True)[1]).halves, 0)

    def test_deciding(self):
        end = date(2026, 10, 31)
        self.assertIsNone(P.decide_problem(P.PENDING, P.APPROVED, TODAY, end))
        self.assertIn("sudah selesai", P.decide_problem(P.PENDING, P.APPROVED, TODAY, date(2026, 10, 25)))
        self.assertIn("sudah disetujui", P.cancel_problem(P.PENDING, TODAY, end))


class PayrollTests(telat.PayrollTests):
    def permit(self, until, d=date(2026, 10, 5)):
        LatePermitRequest.objects.create(organization=self.org, employee=self.lama, date=d, until=until,
                                         reason="Antar anak ke rumah sakit", status="approved")

    def setUp(self):
        super().setUp()
        self.cfg.late_rules = [{"from": None, **UL}]
        self.cfg.save()

    def test_permit_keeps_the_day_the_fine_stays(self):
        self.permit(time(9, 30))
        a = self.lines()["Lama Contoh"]["auto"]
        # without the permit (test_g25_5a): 7 halves on 4 days, no fine; now 5 Okt is not cut, its 55 minutes are fined
        self.assertEqual((a["long_halves"], a["long_days"], a["late_minutes"]), (5, 3, 55))

    def test_no_fine_when_the_company_says_so(self):
        self.permit(time(9, 30))
        PayrollSettings.objects.filter(pk=self.cfg.pk).update(late_permit_fine=False)
        a = self.lines()["Lama Contoh"]["auto"]
        self.assertEqual((a["long_halves"], a["late_minutes"]), (5, 0))

    def test_came_later_than_the_permit(self):
        self.permit(time(8, 45))
        a = self.lines()["Lama Contoh"]["auto"]
        self.assertEqual((a["long_halves"], a["long_days"], a["late_minutes"]), (7, 4, 0))

    def test_siap_gajian_agrees(self):
        self.permit(time(9, 30))
        c = self.client.get(telat.CHECK, {"month": "2026-10"}).data
        p = next(x for x in c["late"]["people"] if x["employee"]["full_name"] == "Lama Contoh")
        d5 = next(x for x in p["days"] if x["date"] == "2026-10-05")
        self.assertEqual((d5["half"], d5["charged"], d5["permit"], d5["permit_ok"]), (0, 55, "09:30", True))
        self.assertEqual((c["late_permits"]["approved"], c["rules"]["late_permit_fine"]), (1, True))


for _name in [n for n in dir(telat.PayrollTests) if n.startswith("test_")]:
    setattr(PayrollTests, _name, None)


class PermitApiTests(base.PayRunTests):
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

    def as_(self, e):
        self.client.force_authenticate(e.user)

    def ask(self, e=None, d=date(2026, 10, 27), until="09:00", reason="Antar anak ke rumah sakit"):
        self.as_(e or self.budi)
        return self.client.post(URL, {"date": d.isoformat(), "until": until, "reason": reason}, format="json")

    def pending_id(self):
        return str(LatePermitRequest.objects.get(employee=self.budi, status="pending").pk)

    def decide(self, x_id, decision="approved", note=""):
        self.as_(self.andi)
        return self.client.post(f"{URL}{x_id}/decide/", {"decision": decision, "note": note}, format="json")

    def test_ask_and_approve(self):
        r = self.ask()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["mine"][0]["until"], r.data["shift"]["start"]), ("09:00", "08:00"))
        x_id = self.pending_id()
        self.as_(self.andi)
        self.assertEqual(self.client.get(URL, {"brief": "1"}).data, {"to_decide": 1})
        r = self.decide(x_id)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn("datang paling lambat 09:00", r.data["message"])
        self.assertEqual(LatePermitRequest.objects.get(pk=x_id).status, "approved")
        from apps.attendance.late_permit import approved_map
        self.assertEqual(approved_map(self.org.id, date(2026, 10, 1), date(2026, 10, 31)),
                         {(self.budi.id, date(2026, 10, 27)): time(9)})
        actions = sorted(AuditEntry.objects.filter(target_id=x_id).values_list("action", flat=True))
        self.assertEqual(actions, ["attendance.late_permit_ask", "attendance.late_permit_decide"])

    def test_what_the_phone_refuses(self):
        self.assertIn("paling lambat pada hari itu", self.ask(d=date(2026, 10, 22)).data["message"])
        self.assertIn("sesudah jam masuk shift", self.ask(until="07:30").data["message"])
        self.assertIn("sebelum jam pulang shift", self.ask(until="17:30").data["message"])
        self.assertIn("belum punya atasan", self.ask(e=self.citra).data["message"])
        self.assertEqual(self.ask().status_code, 201)
        self.assertIn("Sudah ada pengajuan", self.ask(until="10:00").data["message"])

    def test_refuse_withdraw_and_cancel(self):
        self.assertEqual(self.ask().status_code, 201)
        r = self.decide(self.pending_id(), "rejected", note="Hari itu ada audit")
        self.assertIn("ditolak", r.data["message"])
        self.assertEqual(self.ask(until="09:30").status_code, 201)
        b = self.pending_id()
        self.assertEqual(self.client.post(f"{URL}{b}/withdraw/").status_code, 200)
        self.assertEqual(self.ask().status_code, 201)
        c = self.pending_id()
        self.as_(self.budi)                                                      # not his own atasan
        self.assertEqual(self.client.post(f"{URL}{c}/decide/", {"decision": "approved"}, format="json").status_code, 403)
        self.decide(c)
        recent = {x["id"]: x for x in self.client.get(URL).data["team"]["recent"]}
        self.assertTrue(recent[c]["can_cancel"])
        self.assertEqual(self.client.post(f"{URL}{c}/cancel/").status_code, 200)
        self.assertEqual(LatePermitRequest.objects.get(pk=c).status, "cancelled")
        from apps.attendance.late_permit import approved_map
        self.assertEqual(approved_map(self.org.id, date(2026, 10, 1), date(2026, 10, 31)), {})


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(PermitApiTests, _name, None)
