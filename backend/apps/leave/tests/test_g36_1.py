"""
G36-1 (19 Des 2026): cuti tahunan per year ("jars"), the company's own rule, the saldo awal. Made-up people: test_leave_api's
PT Tol Bersih (Rudi since 2020, Budi since Jan 2025, Citra since 1 Jun 2026; Mon-Sat), today moved to where each test needs it.
"""
from datetime import date, datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from apps.attendance.models import CompanyEvent
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.leave import annual
from apps.leave.models import AnnualLeaveOpening, AnnualLeaveRule, LeaveRequest, LeaveSettings
from apps.leave.services import annual_balance, annual_left_at_exit
from apps.leave.tests import test_leave_api as base
from apps.organizations.models import Organization

D = date
WIB = ZoneInfo("Asia/Jakarta")
ANNUAL = base.HR + "annual/"
JAN = D(2027, 1, 1)
MONTHLY = [annual.Rule(JAN, True, True, 6)]                            # 1 day a month, usable until 30 June
OLD = D(2020, 1, 6)                                                    # a worker from long before


def jars(rules, joined, opening, d, uses=(), **kw):
    return annual.jars_on(annual.lots(rules, joined, opening, D(2030, 12, 31), **kw), list(uses), d)


class JarTests(SimpleTestCase):
    """Dates and numbers only."""
    def test_a_year_and_a_half_then_the_old_jar_is_gone(self):         # the example HR gave, with nothing taken
        see = lambda d: jars(MONTHLY, OLD, {2026: 12}, d)
        self.assertEqual(see(JAN), {2026: 12})
        self.assertEqual(see(D(2027, 6, 30)), {2026: 12, 2027: 6})
        self.assertEqual(see(D(2027, 7, 1)), {2027: 6})
        self.assertEqual(see(D(2028, 6, 30)), {2027: 12, 2028: 6})
        self.assertEqual(see(D(2028, 7, 1)), {2028: 6})

    def test_everyone_from_zero(self):
        self.assertEqual(jars(MONTHLY, OLD, {2026: 0}, D(2027, 1, 30)), {})
        self.assertEqual(jars(MONTHLY, OLD, {2026: 0}, D(2027, 1, 31)), {2027: 1})
        early = [annual.Rule(JAN, True, False, 6)]                     # the day arrives on the 1st
        self.assertEqual(jars(early, OLD, {2026: 0}, JAN), {2027: 1})

    def test_the_jar_that_ends_first_is_used_first(self):
        uses = [(D(2027, 3, 8), 1), (D(2027, 3, 9), 1), (D(2027, 3, 10), 0.5)]
        self.assertEqual(jars(MONTHLY, OLD, {2026: 2}, D(2027, 3, 10), uses), {2027: 1.5})

    def test_a_new_worker_gets_12_days_after_12_months_and_never_loses_them_early(self):
        joined = D(2027, 8, 10)
        self.assertEqual(jars(MONTHLY, joined, {}, D(2028, 8, 9)), {})
        self.assertEqual(jars(MONTHLY, joined, {}, D(2028, 8, 10)), {2028: 12})
        self.assertEqual(jars(MONTHLY, joined, {}, D(2028, 9, 30)), {2028: 13})          # his 13th month is complete
        self.assertEqual(jars(MONTHLY, joined, {}, D(2029, 6, 30)), {2028: 16, 2029: 6})

    def test_twelve_at_once_with_three_months_more(self):
        rules = [annual.Rule(JAN, False, True, 3)]
        self.assertEqual(jars(rules, OLD, {2026: 6}, D(2027, 3, 31)), {2026: 6, 2027: 12})
        self.assertEqual(jars(rules, OLD, {2026: 6}, D(2027, 4, 1)), {2027: 12})

    def test_a_later_rule_leaves_the_earlier_years_alone(self):
        rules = MONTHLY + [annual.Rule(D(2028, 1, 1), False, True, 0)]
        self.assertEqual(jars(rules, OLD, {2026: 0}, D(2028, 1, 1)), {2027: 12, 2028: 12})
        self.assertEqual(annual.last_day(rules, 2027), D(2028, 6, 30))                   # 2027 keeps its own rule
        self.assertEqual(annual.last_day(rules, 2028), D(2028, 12, 31))

    def test_no_cuti_is_earned_in_a_year_with_istirahat_panjang_or_after_leaving(self):
        self.assertEqual(jars(MONTHLY, OLD, {2026: 3}, D(2027, 5, 31), skip_years={2027}), {2026: 3})
        self.assertEqual(jars(MONTHLY, OLD, {2026: 0}, D(2027, 5, 31), left_on=D(2027, 3, 30)), {2027: 2})

    def test_free_days_keep_what_is_already_asked_for(self):
        lots = annual.lots(MONTHLY, OLD, {2026: 2}, D(2027, 12, 31))
        booked = [(D(2027, 3, 8), 1), (D(2027, 3, 9), 1), (D(2027, 3, 10), 1)]
        self.assertEqual(annual.free_on(lots, [], D(2027, 2, 10)), 3)
        self.assertEqual(annual.free_on(lots, booked, D(2027, 2, 10)), 1)                # 28 Feb brings one more
        self.assertTrue(annual.fits(lots, booked, [(D(2027, 2, 15), 1)]))
        self.assertFalse(annual.fits(lots, booked, [(D(2027, 2, 15), 1), (D(2027, 2, 16), 1)]))

    def test_days_taken_without_having_them_are_paid_back_that_year(self):
        lots = annual.lots(MONTHLY, OLD, {2026: 0}, D(2028, 12, 31))
        uses = [(D(2027, 3, 18), 1), (D(2027, 3, 19), 1), (D(2027, 3, 20), 1)]           # had 2
        self.assertEqual(annual.count(lots, uses, on=D(2027, 3, 20)).debt, {2027: 1})
        self.assertEqual(annual.jars_on(lots, uses, D(2027, 3, 31)), {})
        self.assertEqual(annual.jars_on(lots, uses, D(2027, 4, 30)), {2027: 1})

    def test_who_needs_a_saldo_awal(self):
        self.assertEqual(annual.opening_years(MONTHLY), [2026])
        self.assertEqual(annual.opening_years([annual.Rule(JAN, True, True, 0)]), [])    # gone on 31 December anyway
        self.assertEqual(annual.opening_years([annual.Rule(D(2027, 2, 1), True, True, 3)]), [2026, 2027])
        self.assertTrue(annual.needs_opening(MONTHLY, OLD))
        self.assertFalse(annual.needs_opening(MONTHLY, D(2026, 6, 1)))                   # 12 days on 1 June 2027


class AnnualRuleTests(base.LeaveApiTests):
    def setUp(self):
        super().setUp()
        self.at(D(2026, 12, 19))

    def at(self, d):
        patcher = mock.patch("django.utils.timezone.now", return_value=datetime(d.year, d.month, d.day, 10, tzinfo=WIB))
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, path, body=None, status=200):
        self.as_("hr")
        r = self.client.post(ANNUAL + path, body or {}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def rule(self, status=200, **kw):
        return self.post("rule/", {"start": "2027-01-01", "monthly": True, "credit": "end", "carry_months": 6, **kw}, status)

    def opening(self, status=200, **days):
        return self.post("opening/", {"rows": [{"employee": str(getattr(self, who).pk), "days": {"2026": n}}
                                               for who, n in days.items()]}, status)

    def page(self):
        self.as_("hr")
        return self.client.get(ANNUAL).data

    # ── the settings ──
    def test_without_a_rule_nothing_changes(self):
        p = self.page()
        self.assertEqual((p["rules"], p["years"], p["people"]), ([], [], []))
        b = annual_balance(self.budi, D(2027, 3, 1))
        self.assertEqual((b["mode"], b["entitled"], b["left"]), ("year", 12, 12))

    def test_the_rule_and_the_saldo_awal(self):
        p = self.rule()
        self.assertEqual(p["years"], [{"year": 2026, "until": "2027-06-30"}])
        self.assertEqual((p["as_of"], p["missing"]), ("2026-12-31", 2))
        self.assertEqual([(x["employee"]["full_name"], x["needs"]) for x in p["people"]],
                         [("Budi", True), ("Citra", False), ("Rudi Mandor", True)])
        p = self.opening(budi=2, rudi=4.5)
        self.assertEqual((p["changed"], p["missing"]), (2, 0))
        self.assertEqual(AnnualLeaveOpening.objects.get(employee=self.rudi).days, 4.5)
        self.assertEqual(self.opening(budi=2)["changed"], 0)                             # the same number: nothing written
        self.assertEqual(AuditEntry.objects.filter(action="leave.annual_opening").count(), 1)
        self.assertEqual(self.opening(budi=None)["missing"], 1)
        self.assertEqual(annual_balance(self.budi, D(2026, 12, 31))["mode"], "year")     # 2026 stays the old count

    def test_who_left_before_the_rule_is_not_in_the_list(self):                         # G36-1c
        self.rule()
        Employee.objects.filter(pk=self.rudi.pk).update(end_date=D(2026, 11, 19))        # still marked Aktif
        p = self.page()
        self.assertEqual([x["employee"]["full_name"] for x in p["people"]], ["Budi", "Citra"])
        self.assertEqual(p["missing"], 1)
        Employee.objects.filter(pk=self.rudi.pk).update(end_date=D(2027, 1, 1))          # works one day under the rule
        self.assertEqual(len(self.page()["people"]), 3)

    def test_wrong_numbers_and_other_companies_are_refused(self):
        self.opening(400, budi=2)                                                        # no rule yet
        self.rule()
        for n in (2.3, 99, -1):
            self.opening(400, budi=n)
        self.post("opening/", {"rows": [{"employee": str(self.budi.pk), "days": {"2025": 1}}]}, 400)
        other = Employee.objects.create(organization=Organization.objects.create(name="PT Lain"), employee_no="L-1",
                                        full_name="Lain", join_date=OLD, base_rate=1)
        self.post("opening/", {"rows": [{"employee": str(other.pk), "days": {"2026": 1}}]}, 400)
        self.assertEqual(AnnualLeaveOpening.objects.count(), 0)
        self.assertEqual(annual_balance(other, D(2027, 2, 1))["mode"], "year")           # their company has no rule
        self.as_(self.budi)
        self.assertEqual(self.client.get(ANNUAL).status_code, 403)

    def test_a_waiting_rule_moves_and_can_be_taken_back_a_running_one_cannot(self):
        self.rule()
        self.opening(budi=2)
        self.assertEqual([r["start"] for r in self.rule(start="2027-02-01")["rules"]], ["2027-02-01"])
        self.assertEqual(AnnualLeaveOpening.objects.count(), 0)                          # counted for another day
        self.assertEqual(self.post("rule/cancel/")["rules"], [])
        self.rule()
        self.at(D(2027, 5, 3))
        self.post("rule/cancel/", status=400)
        self.rule(400, start="2027-06-01")                                               # a new rule: only a 1 January
        self.assertEqual(self.page()["starts"], ["2027-01-01", "2028-01-01", "2029-01-01"])
        p = self.rule(start="2028-01-01", monthly=False, carry_months=0)
        self.assertEqual([(r["start"], r["monthly"], r["started"]) for r in p["rules"]],
                         [("2027-01-01", True, True), ("2028-01-01", False, False)])
        self.rule(credit="start")                                                        # correct the running one
        self.assertEqual(list(AnnualLeaveRule.objects.order_by("start").values_list("credit", "monthly")),
                         [("start", True), ("end", False)])

    # ── asking ──
    def test_asking_uses_the_days_that_will_be_there(self):
        self.rule()
        self.opening(budi=2, rudi=0)
        self.at(D(2027, 2, 10))
        self.as_(self.budi)
        see = lambda a, b, half="": self.client.get(f"{base.MINE}preview/?start={a}&end={b}&half={half or 'false'}").data["preview"]
        self.assertEqual(see("2027-03-08", "2027-03-10"), {"days": 3, "before": 4, "after": 1, "problem": None})
        self.assertIn("4 hari. Pengajuan ini 6 hari", see("2027-03-08", "2027-03-13")["problem"])
        self.assertEqual(see("2027-03-08", "2027-03-08", "true")["after"], 3.5)
        self.assertIsNone(see("2027-03-08", "2027-03-01"))
        r = self.ask(self.budi, start_date="2027-03-08", end_date="2027-03-10")
        self.assertEqual(r.status_code, 201, r.data)
        mine = self.client.get(base.MINE).data["annual"]
        self.assertEqual((mine["mode"], mine["left"], mine["booked"]), ("jar", 1, 3))
        self.assertEqual(mine["jars"], [{"year": 2027, "left": 1, "until": "2028-06-30"}])
        self.assertEqual(mine["next"], {"date": "2027-02-28", "days": 1})
        self.assertEqual(self.ask(self.budi, start_date="2027-02-15", end_date="2027-02-16").status_code, 400)
        self.as_("hr")
        info = self.client.get(base.HR + "waiting/").data["requests"][0]["info"]["balance"]
        self.assertEqual(info, {"year": 2027, "left": 1, "over": False})
        r = self.client.get(f"{base.HR}preview/?employee={self.rudi.pk}&start=2027-02-15&end=2027-02-16").data["preview"]
        self.assertIn("1 hari. Pengajuan ini 2 hari", r["problem"])

    def test_no_saldo_awal_is_not_zero_and_not_twelve(self):
        self.rule()
        self.at(D(2027, 2, 10))
        r = self.ask(self.budi, start_date="2027-03-08", end_date="2027-03-08")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Saldo awal", r.data["errors"]["end_date"])
        b = annual_balance(self.budi, D(2027, 2, 10))
        self.assertEqual((b["needs_opening"], b["entitled"], b["left"]), (True, 0, 0))
        r = self.ask(self.budi, kind="unpaid", start_date="2027-03-08", end_date="2027-03-08")
        self.assertEqual(r.status_code, 201, r.data)                                     # only cuti tahunan waits for it
        self.assertEqual(annual_balance(self.citra, D(2027, 6, 1))["left"], 12)          # new: needs none

    def test_a_cuti_over_new_year_is_split(self):
        self.rule()
        self.opening(budi=1)
        r = self.ask(self.budi, start_date="2026-12-30", end_date="2027-01-02")          # Wed-Sat: 2 days in each year
        self.assertEqual(r.status_code, 400, r.data)                                     # 1 day left in January
        self.opening(budi=2)
        r = self.ask(self.budi, start_date="2026-12-30", end_date="2027-01-02")
        self.assertEqual((r.status_code, r.data["leave"]["days"]), (201, 4), r.data)
        self.assertEqual(annual_balance(self.budi, D(2026, 12, 31))["used"], 2)
        self.assertEqual(annual_balance(self.budi, D(2027, 1, 2))["left"], 0)

    def test_half_days(self):
        self.rule()
        self.opening(budi=0.5)
        self.at(D(2027, 1, 11))
        ask = lambda d: self.ask(self.budi, half="am", start_date=d, end_date=d, reason="Antar anak")
        first = ask("2027-01-12")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(annual_balance(self.budi, D(2027, 1, 12))["left"], 0)
        self.assertEqual(ask("2027-01-13").status_code, 400)
        self.as_(self.rudi)
        r = self.client.post(f"{base.MINE}{first.data['leave']['id']}/decide/", {"action": "approve"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)                                     # its own ½ day is free for it
        self.assertEqual(annual_balance(self.budi, D(2027, 1, 12))["left"], 0)

    def test_leaving_pays_what_is_really_left(self):
        self.rule()
        self.opening(budi=2)
        LeaveRequest.objects.create(organization=self.org, employee=self.budi, kind="annual", status="approved",
                                    start_date=D(2027, 3, 8), end_date=D(2027, 3, 10), days=3)
        self.assertEqual(annual_balance(self.budi, D(2027, 2, 28))["left"], 1)
        self.assertEqual(annual_left_at_exit(self.budi, D(2027, 2, 28)), 4)              # the March cuti won't happen
        self.assertEqual(annual_left_at_exit(self.budi, D(2027, 3, 31)), 2)

    def test_cuti_bersama_when_the_company_chose_so(self):
        self.rule()
        self.opening(budi=0, rudi=5)
        LeaveSettings.for_org(self.org)
        LeaveSettings.objects.filter(organization=self.org).update(collective_leave_reduces_annual=True)
        CompanyEvent.objects.create(organization=self.org, kind=CompanyEvent.Kind.HOLIDAY, reason="Cuti bersama",
                                    start=D(2027, 3, 18), end=D(2027, 3, 20), everyone=True, collective_leave=True)
        b = annual_balance(self.budi, D(2027, 3, 20))
        self.assertEqual((b["left"], b["debt"], b["collective"]), (0, 1, 3))             # had 2 (Jan, Feb)
        self.assertEqual(annual_balance(self.budi, D(2027, 4, 30))["left"], 1)           # March paid it back
        self.assertEqual(annual_balance(self.rudi, D(2027, 3, 20))["left"], 4)           # 5 + 2 - 3

    def test_the_phone_announces_the_rule(self):
        self.as_(self.budi)
        self.assertEqual(self.client.get(base.MINE).data["annual_coming"], "")
        self.rule()
        self.as_(self.budi)
        self.assertEqual(self.client.get(base.MINE).data["annual_coming"],
                         "Mulai 01-01-2027: cuti tahunan bertambah 1 hari setiap akhir bulan.")

    def test_aturan_perusahaan_vs_uu_names_the_rule(self):
        self.rule()
        self.at(D(2027, 1, 4))
        self.as_("hr")
        rows = {r["key"]: r for r in self.client.get("/api/hr/payroll/law-check/").data["rows"]}
        self.assertIn("1 hari setiap bulan", rows["annual_leave"]["company"])
        self.assertIn("Anthony", rows["annual_leave"]["changed"])


for _name in [n for n in dir(base.LeaveApiTests) if n.startswith("test_")]:             # they run in test_leave_api
    setattr(AnnualRuleTests, _name, None)
