"""
G25-3 / G25-3b (1 Des 2026): tugas luar (DL) on the phone. Anthony (WA, 1 Des malam): the worker asks, his atasan only
approves; final with the atasan, HR approves nothing; a DL day counts as a normal working day with no lembur. Approving
creates, per date, HR's own "Tugas luar: <tugas>" one-day "tidak wajib absen". Made-up company, people and times
(test_payrun's PT Beton Bintan: Andi is the atasan of Budi and Eka; "today" is Tuesday 20 Oct 2026).
"""
from datetime import date, timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import supervisor as V
from apps.attendance.checklist import build as checklist
from apps.attendance.models import AttendanceDay, AttendanceExemption, DutyRequest
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 20)
HOME = "/api/worker/overtime/"
DL = "/api/worker/overtime/dl/"
ORDERS = "/api/worker/overtime/orders/"
UNDO = "/api/hr/attendance/review/undo/"


class DLRuleTests(SimpleTestCase):
    def test_asking(self):
        ok = V.dl_ask_problem(TODAY, TODAY, TODAY, True, "Belanja alat TMS")
        self.assertIsNone(ok)
        self.assertIn("belum punya atasan", V.dl_ask_problem(TODAY, TODAY, TODAY, False, "x"))
        self.assertIsNone(V.dl_ask_problem(TODAY - timedelta(days=2), TODAY, TODAY, True, "x"))
        self.assertIn("2 hari", V.dl_ask_problem(TODAY - timedelta(days=3), TODAY, TODAY, True, "x"))
        self.assertIn("sebelum", V.dl_ask_problem(TODAY, TODAY - timedelta(days=1), TODAY, True, "x"))
        self.assertIn("14 hari", V.dl_ask_problem(TODAY, TODAY + timedelta(days=14), TODAY, True, "x"))
        self.assertIn("31 hari", V.dl_ask_problem(TODAY + timedelta(days=32), TODAY + timedelta(days=32), TODAY, True, "x"))
        self.assertIn("Tulis tugasnya", V.dl_ask_problem(TODAY, TODAY, TODAY, True, "  "))
        self.assertIn("terlalu panjang", V.dl_ask_problem(TODAY, TODAY, TODAY, True, "x" * (V.DL_REASON_MAX + 1)))

    def test_deciding(self):
        self.assertIsNone(V.dl_decide_problem("pending", "approved", TODAY, TODAY))
        self.assertIsNone(V.dl_decide_problem("pending", "rejected", TODAY - timedelta(days=7), TODAY))
        self.assertIn("Setujui atau Tolak", V.dl_decide_problem("pending", "maybe", TODAY, TODAY))
        self.assertIn("sudah diputuskan", V.dl_decide_problem("approved", "approved", TODAY, TODAY))
        self.assertIn("7 hari", V.dl_decide_problem("pending", "approved", TODAY - timedelta(days=8), TODAY))


class TeamDLTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        real = dj_timezone.localdate
        patcher = mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: TODAY if value is None else real(value, timezone))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.eka = Employee.objects.create(organization=self.org, employee_no="B-5", full_name="Eka",
                                           join_date=date(2024, 1, 1), default_shift=self.shift, base_rate="4000000")
        Employee.objects.filter(pk__in=[self.budi.pk, self.eka.pk]).update(mandor=self.andi)
        for e, phone in ((self.andi, "081200000001"), (self.budi, "081200000002"), (self.eka, "081200000005"),
                         (self.citra, "081200000003")):
            enable_login(e, phone)
            e.refresh_from_db()

    # ── helpers ──
    def as_(self, e):
        self.client.force_authenticate(e.user)

    def ask(self, e, start, end=None, task="Belanja alat TMS"):
        self.as_(e)
        return self.client.post(DL, {"start_date": start, "end_date": end or start, "task": task}, format="json")

    def req(self, e):
        return DutyRequest.objects.filter(employee=e).latest("created_at")

    def decide(self, x, decision="approved", note="", by=None):
        self.as_(by or self.andi)
        return self.client.post(f"{DL}{x.pk}/decide/", {"decision": decision, "note": note}, format="json")

    # ── tests ──
    def test_worker_asks_atasan_approves_it_is_hrs_tugas_luar(self):
        r = self.ask(self.eka, "2026-10-19", "2026-10-20")
        self.assertEqual(r.status_code, 201, r.data)
        x = self.req(self.eka)
        self.assertEqual((x.status, x.task), ("pending", "Belanja alat TMS"))
        self.assertEqual([(m["status"], m["can_withdraw"]) for m in r.data["my_dl"]], [("pending", True)])
        self.assertFalse(AttendanceExemption.objects.exists())                       # nothing counts while it waits
        self.as_(self.andi)
        home = self.client.get(HOME).data
        self.assertEqual([(w["employee"]["full_name"], w["can_decide"]) for w in home["team"]["dl"]["waiting"]],
                         [("Eka", True)])
        self.assertEqual(self.client.get(HOME, {"brief": "1"}).data["to_dl"], 1)

        r = self.decide(x)
        self.assertEqual(r.status_code, 200, r.data)
        x.refresh_from_db()
        self.assertEqual((x.status, x.decided_by_id, x.decided_by_name, len(x.exemptions)),
                         ("approved", self.andi.user_id, "Andi", 2))
        xs = list(AttendanceExemption.objects.filter(employee=self.eka).order_by("start"))
        self.assertEqual([(e.start, e.end, e.reason, e.created_by_id) for e in xs],
                         [(date(2026, 10, 19), date(2026, 10, 19), "Tugas luar: Belanja alat TMS", self.andi.user_id),
                          (date(2026, 10, 20), date(2026, 10, 20), "Tugas luar: Belanja alat TMS", self.andi.user_id)])
        self.assertEqual(AuditEntry.objects.filter(action="attendance.exemption_create").count(), 2)
        self.assertTrue(AuditEntry.objects.filter(action="attendance.dl_decide").exists())
        dl = checklist(self.org, "2026-10")["dl"]
        self.assertEqual((dl["days"], dl["people"][0]["items"][0]["atasan"]), (2, "Andi"))
        self.assertIn("approved", [m["status"] for m in self.client.get(HOME).data["team"]["dl"]["recent"]])
        self.assertIn("sudah diputuskan", self.decide(x).data["message"])            # twice: refused

    def test_the_rules_for_asking(self):
        self.assertIn("belum punya atasan", self.ask(self.citra, "2026-10-20").data["message"])
        self.assertIn("sudah selesai", self.ask(self.eka, "2026-09-20").data["message"])   # G25-5a: period ended
        self.assertIn("Tulis tugasnya", self.ask(self.eka, "2026-10-20", task=" ").data["message"])
        self.ask(self.eka, "2026-10-20")
        self.assertIn("Sudah ada", self.ask(self.eka, "2026-10-19", "2026-10-21").data["message"])
        self.assertEqual(DutyRequest.objects.count(), 1)

    def test_withdraw_while_waiting_reject_with_a_reason(self):
        self.ask(self.eka, "2026-10-20")
        x = self.req(self.eka)
        r = self.client.post(f"{DL}{x.pk}/withdraw/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        x.refresh_from_db()
        self.assertEqual(x.status, "cancelled")
        self.assertEqual(self.ask(self.eka, "2026-10-20").status_code, 201)       # may ask again
        y = DutyRequest.objects.get(employee=self.eka, status="pending")   # the test clock is frozen: no "latest"
        self.decide(y, "rejected", "Hari itu cor")
        y.refresh_from_db()
        self.assertEqual((y.status, y.decision_note), ("rejected", "Hari itu cor"))
        self.assertFalse(AttendanceExemption.objects.exists())
        self.as_(self.eka)
        mine = self.client.get(HOME).data["my_dl"]
        self.assertIn(("rejected", "Hari itu cor"), [(m["status"], m["decision_note"]) for m in mine])
        self.assertIn("sudah diputuskan", self.client.post(f"{DL}{y.pk}/withdraw/", {}, format="json").data["message"])

    def test_only_his_crew_and_only_his_own_approval(self):
        self.ask(self.eka, "2026-10-20")
        x = self.req(self.eka)
        self.assertEqual(self.decide(x, by=self.budi).status_code, 403)                # Budi is not an atasan
        Employee.objects.filter(pk=self.citra.pk).update(mandor=self.budi)              # now Budi is, but not Eka's
        self.assertEqual(self.decide(x, by=self.budi).status_code, 404)
        self.decide(x)
        x.refresh_from_db()
        self.assertEqual(self.client.post(f"{DL}{x.pk}/cancel/", {}, format="json").status_code, 200)
        x.refresh_from_db()
        self.assertEqual(x.status, "cancelled")
        self.assertFalse(AttendanceExemption.objects.exists())
        self.assertTrue(AuditEntry.objects.filter(action="attendance.exemption_delete").exists())

    def test_covered_days_skipped_locked_refused(self):
        AttendanceExemption.objects.create(organization=self.org, employee=self.eka, start=date(2026, 10, 19),
                                           end=date(2026, 10, 19), reason="Kerja di Lobam")
        self.ask(self.eka, "2026-10-19", "2026-10-20")
        x = self.req(self.eka)
        r = self.decide(x)
        self.assertIn("1 hari sudah tugas luar", r.data["message"])
        x.refresh_from_db()
        self.assertEqual(len(x.exemptions), 1)
        self.ask(self.budi, "2026-10-19")
        y = self.req(self.budi)
        day, _ = AttendanceDay.objects.get_or_create(organization=self.org, employee=self.budi, date=date(2026, 10, 19),
                                                    defaults={"shift": self.shift})
        AttendanceDay.objects.filter(pk=day.pk).update(is_locked=True)
        self.assertIn("dikunci", self.decide(y).data["message"])

    def test_hr_can_undo_the_approval(self):
        self.ask(self.eka, "2026-10-20")
        self.decide(self.req(self.eka))
        batch = AuditEntry.objects.filter(action="attendance.exemption_create").first().data["batch"]
        self.client.force_authenticate(self.hr)
        self.assertEqual(self.client.post(UNDO, {"batch": batch}, format="json").status_code, 200)
        self.assertFalse(AttendanceExemption.objects.exists())

    def test_a_dl_day_has_no_lembur_to_verify(self):
        self.work(self.eka, date(2026, 10, 19), out=(20, 37))
        self.as_(self.andi)
        self.client.post(ORDERS, {"start_date": "2026-10-19", "work": "Cor", "people": [{"employee": str(self.eka.pk)}]},
                         format="json")
        self.ask(self.eka, "2026-10-19")
        self.decide(self.req(self.eka))
        rows = {(v["employee"]["full_name"], v["date"]): v for v in self.client.get(HOME).data["team"]["verify"]}
        row = rows[("Eka", "2026-10-19")]
        self.assertEqual((row["state"], row["can_verify"]), ("dl", False))
        self.assertIn("tidak ada lembur", row["why"])


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(TeamDLTests, _name, None)
