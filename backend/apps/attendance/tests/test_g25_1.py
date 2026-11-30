"""
G25-1 (30 Nov 2026) — lembur from the phone: the atasan (SPV) records lembur for his own crew (up to 7 days after the
work), a worker answers Setuju / Tidak setuju on HR's SPL, and a pump operator's day can be "Pompa (insentif)": no
lembur hours. HR's SPL page shows it all and never overwrites a worker's own answer. Made-up company, people and times
(test_payrun's PT Beton Bintan: Andi is the atasan of Budi and Eka; "today" is 20 Oct 2026).
G25-1b (30 Nov evening, Anthony's call): the SPV's order is now "Catat dari log": only work already done, and it
counts as the worker's consent (nobody is asked afterwards). The rencana lembur is tested in test_g25_1b.py.
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace as NS
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import spl as S
from apps.attendance import supervisor as V
from apps.attendance.models import AttendanceDay, OvertimeOrder, OvertimeOrderPerson
from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.organizations.models import Organization
from apps.payroll.models import PayrollSettings
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 20)
WIB = ZoneInfo("Asia/Jakarta")
HOME = "/api/worker/overtime/"
ORDERS = "/api/worker/overtime/orders/"
SPL = "/api/hr/attendance/spl/"


class SupervisorRuleTests(SimpleTestCase):
    CREW = {"b": {"name": "Budi", "eligible": True, "dual": True},
            "e": {"name": "Eka", "eligible": True, "dual": False},
            "x": {"name": "Xena", "eligible": False, "dual": False}}

    def test_seven_days_back_and_the_length(self):
        self.assertIsNone(V.dates_problem(TODAY - timedelta(days=7), TODAY - timedelta(days=7), TODAY))
        self.assertIn("7 hari", V.dates_problem(TODAY - timedelta(days=8), TODAY, TODAY))
        self.assertIn("14 hari", V.dates_problem(TODAY, TODAY + timedelta(days=14), TODAY))
        self.assertIn("31 hari", V.dates_problem(TODAY + timedelta(days=32), TODAY + timedelta(days=32), TODAY))
        self.assertIsNotNone(V.dates_problem(TODAY, TODAY - timedelta(days=1), TODAY))

    def test_own_crew_only_never_himself(self):
        self.assertIsNone(V.people_problem("a", [("b", S.INCENTIVE), ("e", S.OVERTIME)], self.CREW))
        self.assertIn("atasan Anda", V.people_problem("a", [("a", S.OVERTIME)], self.CREW))
        self.assertIn("bukan anggota tim", V.people_problem("a", [("z", S.OVERTIME)], self.CREW))
        self.assertIn("Xena", V.people_problem("a", [("x", S.OVERTIME)], self.CREW))
        self.assertIn("dua kali", V.people_problem("a", [("b", S.OVERTIME), ("b", S.OVERTIME)], self.CREW))
        self.assertIsNotNone(V.people_problem("a", [], self.CREW))

    def test_pompa_only_for_people_marked_so(self):
        self.assertIn("Eka", V.people_problem("a", [("e", S.INCENTIVE)], self.CREW))
        self.assertIsNotNone(V.people_problem("a", [("b", "bonus")], self.CREW))

    def test_what_asks_everyone_again(self):
        terms = {"start": TODAY, "end": TODAY, "work": "Cor", "planned_start": None, "planned_end": None, "site": None}
        self.assertFalse(V.changes_need_new_consent(terms, dict(terms)))
        self.assertTrue(V.changes_need_new_consent(terms, {**terms, "work": "Cor lantai 3"}))
        self.assertTrue(V.changes_need_new_consent(terms, {**terms, "end": TODAY + timedelta(days=1)}))

    def test_pompa_pays_no_hours_in_spl_mode(self):
        ref = S.SplRef("x", 7, "Cor", consent=S.CONSENT_YES, pay_as=S.INCENTIVE)
        r = NS(overtime_proposed_minutes=210, review_reasons=["Lembur 210 menit menunggu persetujuan"],
               needs_review=True, last_out=datetime(2026, 10, 14, 20, 30, tzinfo=WIB), spl="", spl_consent="",
               overtime_spl_minutes=0, overtime_no_spl=False, spl_over_plan=0, spl_incentive=False)
        S.apply_spl(r, date(2026, 10, 14), ref, spl_mode=True, tz=WIB)
        self.assertEqual((r.overtime_spl_minutes, r.spl_incentive, r.overtime_no_spl, r.review_reasons),
                         (0, True, False, []))
        self.assertIn("insentif", r.spl)


class TeamOvertimeTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        real = dj_timezone.localdate                     # "today" is TODAY; a datetime given is converted for real
        patcher = mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: TODAY if value is None else real(value, timezone))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.eka = Employee.objects.create(organization=self.org, employee_no="B-5", full_name="Eka",
                                           join_date=date(2024, 1, 1), default_shift=self.shift, base_rate="4000000")
        self.work(self.eka, date(2026, 10, 14), out=(20, 30))                    # 210 min after 17:00, no order yet
        self.work(self.eka, date(2026, 10, 15), out=(19, 0))                     # 120 min
        Employee.objects.filter(pk__in=[self.budi.pk, self.eka.pk]).update(mandor=self.andi)
        Employee.objects.filter(pk=self.budi.pk).update(overtime_or_incentive=True)     # the pump operator
        for e, phone in ((self.andi, "081200000001"), (self.budi, "081200000002"), (self.eka, "081200000005")):
            enable_login(e, phone)
            e.refresh_from_db()
        self.budi.refresh_from_db()

    def as_(self, e):
        self.client.force_authenticate(e.user)

    def order(self, **kw):
        body = {"start_date": "2026-10-19", "work": "Cor lantai 2", "planned_start": "17:00", "planned_end": "21:00",
                "people": [{"employee": str(self.eka.pk)}, {"employee": str(self.budi.pk), "pay_as": "incentive"}]}
        body.update(kw)
        self.as_(self.andi)
        return self.client.post(ORDERS, body, format="json")

    def row(self, e):
        return OvertimeOrderPerson.objects.get(employee=e)

    def test_the_atasan_sees_his_crew_the_worker_his_orders(self):
        self.as_(self.eka)
        body = self.client.get(HOME).data
        self.assertEqual((body["is_atasan"], body["mine"], body["plans"], body["atasan"]), (False, [], [], "Andi"))
        self.assertNotIn("team", body)
        self.as_(self.andi)
        team = self.client.get(HOME).data["team"]
        self.assertEqual([c["full_name"] for c in team["crew"]], ["Budi", "Eka"])
        self.assertEqual((team["earliest"], team["max_days"]), ("2026-10-13", 14))
        self.assertEqual([(u["employee"]["full_name"], u["date"]) for u in team["unmatched"]],
                         [("Eka", "2026-10-15"), ("Eka", "2026-10-14")])

    def test_catat_dari_log_counts_as_consent(self):
        r = self.order()
        self.assertEqual(r.status_code, 201, r.data)
        x = OvertimeOrder.objects.get()
        self.assertEqual((x.source, x.kind, x.issued_by_id, x.issued_by_name), ("phone", "order", self.andi.pk, "Andi"))
        self.assertEqual((self.row(self.eka).consent, self.row(self.eka).consent_via, self.row(self.eka).approval),
                         ("yes", "atasan", "approved"))
        self.assertEqual(self.row(self.budi).pay_as, "incentive")
        index = S.spl_index(self.org.id, None, date(2026, 10, 19), date(2026, 10, 19))
        self.assertIn((self.eka.pk, date(2026, 10, 19)), index)
        self.assertIn((self.budi.pk, date(2026, 10, 19)), index)
        self.as_(self.eka)                                    # nothing to answer: the record is the consent
        brief = self.client.get(HOME, {"brief": "1"}).data
        self.assertEqual((brief["to_answer"], brief["to_join"]), (0, 0))
        mine = self.client.get(HOME).data["mine"]
        self.assertEqual([(m["consent_via"], m["can_answer"]) for m in mine], [("atasan", False)])
        r = self.client.post(f"{HOME}answer/{self.row(self.eka).pk}/", {"answer": "no"}, format="json")
        self.assertIn("dicatat atasan", r.data["message"])
        self.assertEqual(self.row(self.eka).consent, "yes")

    def test_a_worker_answers_hrs_spl_on_the_phone(self):
        self.client.force_authenticate(self.hr)
        r = self.client.post(SPL + "?month=2026-10", {"start_date": "2026-10-21", "work": "Cor", "consent": "pending",
                                                      "employee_ids": [str(self.eka.pk), str(self.budi.pk)]},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.as_(self.eka)
        self.assertEqual(self.client.get(HOME, {"brief": "1"}).data["to_answer"], 1)
        r = self.client.post(f"{HOME}answer/{self.row(self.eka).pk}/", {"answer": "yes"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((self.row(self.eka).consent, self.row(self.eka).consent_via), ("yes", "phone"))
        self.as_(self.budi)
        self.client.post(f"{HOME}answer/{self.row(self.budi).pk}/", {"answer": "no", "reason": "Sakit"}, format="json")
        index = S.spl_index(self.org.id, None, date(2026, 10, 21), date(2026, 10, 21))
        self.assertIn((self.eka.pk, date(2026, 10, 21)), index)
        self.assertNotIn((self.budi.pk, date(2026, 10, 21)), index)                 # said no: not covered
        self.assertEqual(AuditEntry.objects.filter(organization=self.org, action="attendance.spl_consent").count(), 2)
        self.as_(self.eka)                                                            # someone else's row: 404
        self.assertEqual(self.client.post(f"{HOME}answer/{self.row(self.budi).pk}/", {"answer": "yes"},
                                          format="json").status_code, 404)

    def test_the_rules_on_the_phone(self):
        self.assertIn("atasan Anda", self.order(people=[{"employee": str(self.andi.pk)}]).data["message"])
        self.assertEqual(self.order(people=[{"employee": str(self.citra.pk)}]).status_code, 400)     # not his crew
        self.assertIn("7 hari", self.order(start_date="2026-10-12").data["message"])
        self.assertIn("Rencana lembur", self.order(start_date="2026-10-21").data["message"])        # G25-1b: not yet worked
        self.assertIn("Eka", self.order(people=[{"employee": str(self.eka.pk), "pay_as": "incentive"}]).data["message"])
        self.as_(self.eka)                                                                           # not an atasan
        self.assertEqual(self.client.post(ORDERS, {"start_date": "2026-10-19", "work": "Cor", "people": []},
                                          format="json").status_code, 403)
        self.assertFalse(OvertimeOrder.objects.exists())

    def test_susulan_takes_the_day_off_the_list(self):
        r = self.order(start_date="2026-10-15", people=[{"employee": str(self.eka.pk)}])
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([u["date"] for u in r.data["team"]["unmatched"]], ["2026-10-14"])

    def test_changing_a_record_asks_nobody(self):
        self.order(people=[{"employee": str(self.eka.pk)}])
        x = OvertimeOrder.objects.get()
        both = [{"employee": str(self.eka.pk)}, {"employee": str(self.budi.pk), "pay_as": "incentive"}]
        r = self.client.patch(f"{ORDERS}{x.pk}/", {"start_date": "2026-10-19", "work": "Cor lantai 3",
                                                    "planned_start": "17:00", "planned_end": "21:00", "people": both},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([(self.row(e).consent, self.row(e).consent_via, self.row(e).pay_as) for e in (self.eka, self.budi)],
                         [("yes", "atasan", "overtime"), ("yes", "atasan", "incentive")])
        r = self.client.patch(f"{ORDERS}{x.pk}/", {"start_date": "2026-10-22", "work": "Cor", "people": both},
                              format="json")
        self.assertIn("Rencana lembur", r.data["message"])                    # a record can't move into the future
        r = self.client.post(f"{ORDERS}{x.pk}/cancel/", {"note": "Salah catat"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        x.refresh_from_db()
        self.assertEqual(x.status, "cancelled")

    def test_only_his_own_open_orders(self):
        hr = self.client
        hr.force_authenticate(self.hr)
        hr.post(SPL + "?month=2026-10", {"start_date": "2026-10-21", "work": "Cor", "employee_ids": [str(self.eka.pk)]},
                format="json")
        x = OvertimeOrder.objects.get()
        self.as_(self.andi)
        r = self.client.post(f"{ORDERS}{x.pk}/cancel/", {}, format="json")
        self.assertIn("dibuat HR", r.data["message"])
        self.order(start_date="2026-10-14", people=[{"employee": str(self.eka.pk)}])
        mine = OvertimeOrder.objects.get(source="phone")
        AttendanceDay.objects.filter(employee=self.eka, date=date(2026, 10, 14)).update(decision="approved")
        r = self.client.post(f"{ORDERS}{mine.pk}/cancel/", {}, format="json")
        self.assertIn("diputuskan", r.data["message"])

    def test_another_company_never_sees_it(self):
        self.order()
        other = Organization.objects.create(name="PT Lain")
        stranger = Employee.objects.create(organization=other, employee_no="L-1", full_name="Lain",
                                           join_date=date(2025, 1, 6))
        enable_login(stranger, "081299999999")
        stranger.refresh_from_db()
        self.client.force_authenticate(stranger.user)
        self.assertEqual(self.client.post(f"{HOME}answer/{self.row(self.eka).pk}/", {"answer": "yes"},
                                          format="json").status_code, 404)
        x = OvertimeOrder.objects.get()
        self.assertEqual(self.client.post(f"{ORDERS}{x.pk}/cancel/", {}, format="json").status_code, 404)

    def test_hr_form_keeps_the_phone_answers_and_marks_pompa(self):
        self.client.force_authenticate(self.hr)
        body = {"start_date": "2026-10-21", "work": "Cor lantai 2", "consent": "pending",
                "employee_ids": [str(self.eka.pk), str(self.budi.pk)]}
        self.client.post(SPL + "?month=2026-10", body, format="json")
        x = OvertimeOrder.objects.get()
        self.as_(self.budi)
        self.client.post(f"{HOME}answer/{self.row(self.budi).pk}/", {"answer": "no"}, format="json")
        self.client.force_authenticate(self.hr)
        body = {**body, "consent": "yes", "incentive_ids": [str(self.budi.pk)]}
        r = self.client.patch(f"{SPL}{x.pk}/?month=2026-10", body, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((self.row(self.budi).consent, self.row(self.budi).pay_as), ("no", "incentive"))
        self.assertEqual(self.row(self.eka).consent, "yes")                     # HR's tick confirms a waiting one
        r = self.client.patch(f"{SPL}{x.pk}/?month=2026-10", {**body, "incentive_ids": [str(self.eka.pk)]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_spl_mode_pompa_day_pays_no_hours(self):
        PayrollSettings.objects.filter(organization=self.org).update(overtime_source="spl")
        Employee.objects.filter(pk=self.eka.pk).update(overtime_or_incentive=True)
        self.order(start_date="2026-10-14", people=[{"employee": str(self.eka.pk), "pay_as": "incentive"}])
        self.client.force_authenticate(self.hr)
        page = self.client.get(SPL, {"month": "2026-10"}).data
        days = page["orders"][0]["people"][0]["days"]
        self.assertEqual([(d["date"], d["state"], d["paid"]) for d in days], [("2026-10-14", "incentive", 0)])
        self.assertEqual(page["orders"][0]["people"][0]["pay_as"], "incentive")
        auto = self.line(self.make_run()["id"], "Eka")["auto"]
        self.assertEqual(auto["overtime"], [])
        self.assertEqual(auto["overtime_open_days"], 0)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(TeamOvertimeTests, _name, None)
