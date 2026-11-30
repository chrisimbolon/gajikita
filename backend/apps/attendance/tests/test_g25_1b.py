"""
G25-1b (30 Nov 2026, Anthony's call): the rencana lembur. The SPV posts it, his crew tap "Ikut lembur" before the
work, he accepts (Lab / Pompa) or refuses each one and sends it to HR. Only accepted people are covered by the SPL.
Made-up company, people and times (test_payrun's PT Beton Bintan: Andi is the atasan of Budi, Eka and Fajar;
Budi is the pump operator; "today" is Tuesday 20 Oct 2026).
"""
from datetime import date, timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import spl as S
from apps.attendance import supervisor as V
from apps.attendance.models import OvertimeOrder, OvertimeOrderPerson
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.organizations.models import Organization
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 20)
HOME = "/api/worker/overtime/"
PLANS = "/api/worker/overtime/plans/"
SPL = "/api/hr/attendance/spl/"


class PlanRuleTests(SimpleTestCase):
    PLAN = {"is_plan": True, "active": True, "sent": False, "atasan_id": "andi", "end": TODAY}
    ME = {"atasan_id": "andi", "eligible": True}

    def test_a_record_is_for_work_done_a_rencana_for_work_ahead(self):
        self.assertIsNone(V.record_dates_problem(TODAY, TODAY, TODAY))
        self.assertIn("Rencana lembur", V.record_dates_problem(TODAY, TODAY + timedelta(days=1), TODAY))
        self.assertIn("7 hari", V.record_dates_problem(TODAY - timedelta(days=8), TODAY, TODAY))
        self.assertIsNone(V.plan_dates_problem(TODAY, TODAY + timedelta(days=2), TODAY))
        self.assertIn("Catat dari log", V.plan_dates_problem(TODAY - timedelta(days=1), TODAY, TODAY))
        self.assertIn("31 hari", V.plan_dates_problem(TODAY + timedelta(days=32), TODAY + timedelta(days=32), TODAY))
        self.assertIn("sebelum", V.plan_dates_problem(TODAY + timedelta(days=2), TODAY + timedelta(days=1), TODAY))

    def test_who_may_join(self):
        self.assertIsNone(V.join_problem(self.PLAN, self.ME, None, TODAY))
        self.assertIn("atasan lain", V.join_problem(self.PLAN, {**self.ME, "atasan_id": "hadi"}, None, TODAY))
        self.assertIn("atasan lain", V.join_problem({**self.PLAN, "atasan_id": None}, {**self.ME, "atasan_id": None},
                                                    None, TODAY))
        self.assertIn("dikirim ke HR", V.join_problem({**self.PLAN, "sent": True}, self.ME, None, TODAY))
        self.assertIn("lewat", V.join_problem(self.PLAN, self.ME, None, TODAY + timedelta(days=1)))
        self.assertIn("tidak berhak", V.join_problem(self.PLAN, {**self.ME, "eligible": False}, None, TODAY))
        self.assertIn("tidak berlaku", V.join_problem({**self.PLAN, "active": False}, self.ME, None, TODAY))
        self.assertIn("tidak berlaku", V.join_problem({**self.PLAN, "is_plan": False}, self.ME, None, TODAY))
        refused = {"approval": S.REJECTED, "consent": S.CONSENT_YES}
        self.assertIn("tidak ikut", V.join_problem(self.PLAN, self.ME, refused, TODAY))

    def test_leaving_only_before_the_decision(self):
        self.assertIsNone(V.leave_problem(self.PLAN, {"approval": S.AWAITING, "consent": S.CONSENT_YES}))
        self.assertIn("beri tahu atasan", V.leave_problem(self.PLAN, {"approval": S.APPROVED, "consent": S.CONSENT_YES}))
        self.assertIn("tidak ikut", V.leave_problem(self.PLAN, {"approval": S.REJECTED, "consent": S.CONSENT_YES}))
        self.assertIn("belum ikut", V.leave_problem(self.PLAN, None))

    def test_the_decision(self):
        rows = {"b": {"name": "Budi", "eligible": True, "dual": True},
                "e": {"name": "Eka", "eligible": True, "dual": False},
                "x": {"name": "Xena", "eligible": False, "dual": False}}
        self.assertIsNone(V.decide_problem([("b", S.APPROVED, S.INCENTIVE), ("e", S.REJECTED, "")], rows))
        self.assertIsNone(V.decide_problem([("x", S.REJECTED, S.OVERTIME)], rows))     # refusing is always fine
        self.assertIn("Eka", V.decide_problem([("e", S.APPROVED, S.INCENTIVE)], rows))
        self.assertIn("Xena", V.decide_problem([("x", S.APPROVED, S.OVERTIME)], rows))
        self.assertIn("tidak ikut", V.decide_problem([("z", S.APPROVED, S.OVERTIME)], rows))
        self.assertIn("Setujui atau Tolak", V.decide_problem([("e", "maybe", S.OVERTIME)], rows))
        self.assertIn("dua kali", V.decide_problem([("e", S.APPROVED, S.OVERTIME), ("e", S.REJECTED, "")], rows))
        self.assertIsNotNone(V.decide_problem([], rows))

    def test_sending_to_hr(self):
        self.assertIsNone(V.send_problem(False, [S.APPROVED, S.REJECTED]))
        self.assertIn("1 orang", V.send_problem(False, [S.APPROVED, S.AWAITING]))
        self.assertIn("Belum ada", V.send_problem(False, [S.REJECTED]))
        self.assertIn("Belum ada", V.send_problem(False, []))
        self.assertIn("sudah dikirim", V.send_problem(True, [S.APPROVED]))


class RencanaLemburTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        real = dj_timezone.localdate                     # "today" is TODAY; a datetime given is converted for real
        patcher = mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: TODAY if value is None else real(value, timezone))
        patcher.start()
        self.addCleanup(patcher.stop)

        def crew(no, name):
            return Employee.objects.create(organization=self.org, employee_no=no, full_name=name,
                                           join_date=date(2024, 1, 1), default_shift=self.shift, base_rate="4000000")

        self.eka = crew("B-5", "Eka")
        self.fajar = crew("B-6", "Fajar")
        Employee.objects.filter(pk__in=[self.budi.pk, self.eka.pk, self.fajar.pk]).update(mandor=self.andi)
        Employee.objects.filter(pk=self.budi.pk).update(overtime_or_incentive=True)     # the pump operator
        for e, phone in ((self.andi, "081200000001"), (self.budi, "081200000002"), (self.eka, "081200000005"),
                         (self.fajar, "081200000006"), (self.citra, "081200000003")):
            enable_login(e, phone)
            e.refresh_from_db()

    # ── helpers ──
    def as_(self, e):
        self.client.force_authenticate(e.user)

    def plan(self, **kw):
        body = {"start_date": "2026-10-21", "work": "Cor lantai 2 proyek X", "planned_start": "17:00",
                "planned_end": "21:00"}
        body.update(kw)
        self.as_(self.andi)
        return self.client.post(PLANS, body, format="json")

    def the_plan(self):
        return OvertimeOrder.objects.get(kind="plan")

    def join(self, e, x=None):
        self.as_(e)
        return self.client.post(f"{PLANS}{(x or self.the_plan()).pk}/join/", {}, format="json")

    def decide(self, *decisions, by=None, x=None):
        self.as_(by or self.andi)
        body = {"decisions": [{"employee": str(e.pk), "decision": d, "pay_as": pay_as, "note": note}
                              for e, d, pay_as, note in decisions]}
        return self.client.post(f"{PLANS}{(x or self.the_plan()).pk}/decide/", body, format="json")

    def send(self):
        self.as_(self.andi)
        return self.client.post(f"{PLANS}{self.the_plan().pk}/send/", {}, format="json")

    def row(self, e):
        return OvertimeOrderPerson.objects.get(order=self.the_plan(), employee=e)

    def covered(self, e, d=date(2026, 10, 21)):
        return (e.pk, d) in S.spl_index(self.org.id, None, d, d)

    def brief(self, e):
        self.as_(e)
        return self.client.get(HOME, {"brief": "1"}).data

    # ── the flow ──
    def test_rencana_ikut_setujui_kirim_is_the_spl(self):
        r = self.plan()
        self.assertEqual(r.status_code, 201, r.data)
        x = self.the_plan()
        self.assertEqual((x.kind, x.source, x.issued_by_id, x.plan_sent_at, x.people.count()),
                         ("plan", "phone", self.andi.pk, None, 0))
        self.assertEqual(self.brief(self.eka)["to_join"], 1)
        self.as_(self.eka)
        card = self.client.get(HOME).data["plans"][0]
        self.assertEqual((card["number"], card["can_join"], card["my"]), (x.number, True, None))

        r = self.join(self.eka)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((self.row(self.eka).approval, self.row(self.eka).consent, self.row(self.eka).consent_via),
                         ("pending", "yes", "phone"))
        self.assertEqual(r.data["plans"][0]["my"]["approval"], "pending")
        self.assertEqual(r.data["mine"], [])                                      # shown once, on the rencana
        self.assertFalse(self.covered(self.eka))                                  # asked is not accepted
        self.assertIn("sudah ikut", self.join(self.eka).data["message"])
        self.join(self.budi)
        self.assertEqual(self.brief(self.andi)["to_decide"], 2)
        self.assertIn("menunggu keputusan", self.send().data["message"])

        r = self.decide((self.eka, "approved", "overtime", ""), (self.budi, "approved", "incentive", ""))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(self.covered(self.eka) and self.covered(self.budi))
        self.assertEqual(self.row(self.budi).pay_as, "incentive")
        team_plan = [o for o in r.data["team"]["orders"] if o["kind"] == "plan"][0]
        self.assertEqual((team_plan["waiting"], team_plan["can_send"]), (0, True))

        r = self.send()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNotNone(self.the_plan().plan_sent_at)
        self.assertIn("dikirim ke HR", self.join(self.fajar).data["message"])           # joining is closed
        self.assertEqual(self.client.get(HOME).data["plans"], [])
        self.as_(self.eka)
        self.assertIn("beri tahu atasan", self.client.post(f"{PLANS}{x.pk}/leave/", {}, format="json").data["message"])
        actions = list(AuditEntry.objects.filter(organization=self.org).values_list("action", flat=True))
        for a in ("attendance.spl_plan", "attendance.spl_join", "attendance.spl_decide", "attendance.spl_send"):
            self.assertIn(a, actions)

    def test_refused_is_not_covered_and_sees_why(self):
        self.plan()
        self.join(self.eka)
        r = self.decide((self.eka, "rejected", "", "Kuota penuh"))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(self.covered(self.eka))
        self.assertEqual((self.row(self.eka).approval, self.row(self.eka).approval_note), ("rejected", "Kuota penuh"))
        r = self.join(self.eka)
        self.assertIn("tidak ikut", r.data["message"])
        self.as_(self.eka)
        my = self.client.get(HOME).data["plans"][0]["my"]
        self.assertEqual((my["approval"], my["approval_note"]), ("rejected", "Kuota penuh"))
        self.assertIn("Belum ada yang disetujui", self.send().data["message"])
        self.decide((self.eka, "approved", "overtime", ""))                       # he may change his mind
        self.assertTrue(self.covered(self.eka))
        self.assertEqual(self.row(self.eka).approval_note, "")

    def test_batal_ikut_before_the_decision(self):
        self.plan()
        self.join(self.eka)
        self.as_(self.eka)
        r = self.client.post(f"{PLANS}{self.the_plan().pk}/leave/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(OvertimeOrderPerson.objects.filter(employee=self.eka).exists())
        self.assertTrue(r.data["plans"][0]["can_join"])
        self.assertEqual(self.join(self.eka).status_code, 200)

    def test_the_rules(self):
        self.assertIn("hari ini atau nanti", self.plan(start_date="2026-10-19").data["message"])
        self.assertEqual(self.plan(work="  ").status_code, 400)
        self.as_(self.eka)                                                              # not an atasan
        self.assertEqual(self.client.post(PLANS, {"start_date": "2026-10-21", "work": "Cor"}, format="json").status_code,
                         403)
        self.plan()
        Employee.objects.filter(pk=self.fajar.pk).update(overtime_eligible=False)
        self.fajar.refresh_from_db()
        self.assertIn("tidak berhak", self.join(self.fajar).data["message"])
        self.assertIn("atasan lain", self.join(self.citra).data["message"])             # Citra is not Andi's crew
        self.join(self.eka)
        self.assertIn("Eka", self.decide((self.eka, "approved", "incentive", "")).data["message"])   # not a pump operator
        self.assertIn("tidak ikut", self.decide((self.fajar, "approved", "overtime", "")).data["message"])  # never asked
        self.assertIn("atasan lain", self.decide((self.eka, "approved", "overtime", ""), by=self.eka).data["message"])
        self.assertEqual(self.row(self.eka).approval, "pending")

    def test_changing_the_rencana_asks_again(self):
        self.plan()
        self.join(self.eka)
        self.join(self.budi)
        self.decide((self.eka, "approved", "overtime", ""))
        self.as_(self.andi)
        x = self.the_plan()
        same = {"start_date": "2026-10-21", "work": "Cor lantai 2 proyek X", "planned_start": "17:00",
                "planned_end": "21:00", "note": "bawa helm"}
        r = self.client.patch(f"{PLANS}{x.pk}/", same, format="json")                  # only the note: nobody asked
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.row(self.eka).consent, "yes")
        r = self.client.patch(f"{PLANS}{x.pk}/", {**same, "planned_end": "23:00"}, format="json")
        self.assertIn("2 orang diminta menjawab lagi", r.data["message"])
        self.assertEqual((self.row(self.eka).consent, self.row(self.eka).approval), ("pending", "approved"))
        self.assertEqual(self.brief(self.eka)["to_answer"], 1)
        my = self.client.get(HOME).data["plans"][0]["my"]
        self.assertTrue(my["can_answer"])
        r = self.client.post(f"{HOME}answer/{my['id']}/", {"answer": "yes"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.row(self.eka).consent, "yes")
        r = self.client.post(f"{HOME}answer/{my['id']}/", {"answer": "no"}, format="json")    # now: tell the SPV
        self.assertIn("Ikut lembur", r.data["message"])
        self.as_(self.budi)                                                             # "no" -> may ask again
        self.client.post(f"{HOME}answer/{self.row(self.budi).pk}/", {"answer": "no"}, format="json")
        self.assertEqual(self.row(self.budi).consent, "no")
        self.assertTrue(self.client.get(HOME).data["plans"][0]["can_join"])
        self.join(self.budi)
        self.assertEqual((self.row(self.budi).consent, self.row(self.budi).approval), ("yes", "pending"))

    def test_the_spv_sees_who_asked_on_his_list(self):
        self.work(self.eka, TODAY, out=(20, 30))
        self.work(self.fajar, TODAY, out=(20, 30))
        self.plan(start_date="2026-10-20")
        self.join(self.eka)
        self.as_(self.andi)
        unmatched = {u["employee"]["full_name"]: u for u in self.client.get(HOME).data["team"]["unmatched"]}
        self.assertEqual((unmatched["Eka"]["asked"], unmatched["Fajar"]["asked"]), (self.the_plan().number, None))
        r = self.decide((self.eka, "approved", "overtime", ""))
        self.assertEqual([u["employee"]["full_name"] for u in r.data["team"]["unmatched"]], ["Fajar"])

    def test_spl_mode_pays_only_the_accepted(self):
        PayrollSettings.objects.filter(organization=self.org).update(overtime_source="spl")
        self.work(self.eka, TODAY, out=(20, 30))
        self.work(self.fajar, TODAY, out=(20, 30))
        self.plan(start_date="2026-10-20")
        self.join(self.eka)
        self.join(self.fajar)
        self.decide((self.eka, "approved", "overtime", ""), (self.fajar, "rejected", "", "Tidak perlu"))
        self.client.force_authenticate(self.hr)
        page = self.client.get(SPL, {"month": "2026-10"}).data
        o = [o for o in page["orders"] if o["kind"] == "plan"][0]
        people = {p["employee"]["full_name"]: p for p in o["people"]}
        self.assertEqual(people["Eka"]["approval"], "approved")
        self.assertEqual([d["state"] for d in people["Eka"]["days"]], ["spl"])
        self.assertEqual((people["Fajar"]["approval"], people["Fajar"]["approval_note"], people["Fajar"]["days"]),
                         ("rejected", "Tidak perlu", []))
        self.assertIn("Fajar", [u["employee"]["full_name"] for u in page["unmatched"]])
        self.assertNotIn("Eka", [u["employee"]["full_name"] for u in page["unmatched"]])
        self.assertIsNone(o["plan_sent_at"])

    def test_hr_saving_the_form_keeps_the_spvs_decisions(self):
        self.plan()
        self.join(self.eka)
        self.join(self.fajar)
        self.decide((self.eka, "approved", "overtime", ""), (self.fajar, "rejected", "", ""))
        self.client.force_authenticate(self.hr)
        x = self.the_plan()
        body = {"start_date": "2026-10-21", "work": "Cor lantai 2 proyek X", "consent": "yes",
                "employee_ids": [str(self.eka.pk), str(self.fajar.pk), str(self.budi.pk)]}
        r = self.client.patch(f"{SPL}{x.pk}/?month=2026-10", body, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([self.row(e).approval for e in (self.eka, self.fajar, self.budi)],
                         ["approved", "rejected", "approved"])                         # HR adds = accepted

    def test_another_company_never_sees_it(self):
        self.plan()
        other = Organization.objects.create(name="PT Lain")
        stranger = Employee.objects.create(organization=other, employee_no="L-1", full_name="Lain",
                                           join_date=date(2025, 1, 6))
        enable_login(stranger, "081299999999")
        stranger.refresh_from_db()
        x = self.the_plan()
        self.client.force_authenticate(stranger.user)
        for action in ("join", "leave", "decide", "send"):
            self.assertEqual(self.client.post(f"{PLANS}{x.pk}/{action}/", {"decisions": []}, format="json").status_code,
                             404, action)
        self.assertEqual(self.client.patch(f"{PLANS}{x.pk}/", {"start_date": "2026-10-21", "work": "X"},
                                           format="json").status_code, 404)

    def test_cancelled_rencana_disappears_and_covers_nobody(self):
        self.plan()
        self.join(self.eka)
        self.decide((self.eka, "approved", "overtime", ""))
        self.as_(self.andi)
        r = self.client.post(f"/api/worker/overtime/orders/{self.the_plan().pk}/cancel/", {"note": "Hujan"},
                             format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn("Rencana lembur", r.data["message"])
        self.assertFalse(self.covered(self.eka))
        self.assertEqual(self.brief(self.eka)["to_join"], 0)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(RencanaLemburTests, _name, None)
