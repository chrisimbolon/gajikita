"""
G41 (23 Des 2026): cuti tahunan on the payroll period's first day (DKCB: the 26th), "start from 0" and how a new worker
starts. The example HR gave: the rule for periode Januari 2027 (26 Des 2026 - 25 Jan 2027) gives everyone 1 day on
26 Dec 2026, and that day is cuti 2027 (usable until 30 Jun 2028). Nothing is carried from 2026. A worker who joined
on 3 Sep 2026 gets nothing until 12 months, then 1 day every 26th (no 12 at once).
Made-up people: test_leave_api's PT Tol Bersih (Rudi since 2020, Budi since Jan 2025, Citra since 1 Jun 2026; Mon-Sat).
"""
from datetime import date

from django.test import SimpleTestCase

from apps.leave import annual
from apps.leave.models import AnnualLeaveRule
from apps.leave.services import annual_balance
from apps.leave.tests import test_g36_1 as g36
from apps.leave.tests import test_leave_api as base
from apps.payroll.models import PayrollSettings

D = date
JAN = D(2027, 1, 1)
OLD = D(2020, 1, 6)
PERIOD = [annual.Rule(JAN, True, False, 6, period_day=26, zero_before=True, newcomer_monthly=True)]


def days(rules, joined, until, opening=None):
    return [(l.day, l.jar, l.until) for l in annual.lots(rules, joined, opening or {}, until)]


class PeriodJarTests(SimpleTestCase):
    """Dates and numbers only."""
    def test_the_first_day_comes_on_26_december_and_is_cuti_2027(self):
        got = days(PERIOD, OLD, D(2027, 2, 28))
        self.assertEqual(got, [(D(2026, 12, 26), 2027, D(2028, 6, 30)), (D(2027, 1, 26), 2027, D(2028, 6, 30)),
                               (D(2027, 2, 26), 2027, D(2028, 6, 30))])
        self.assertEqual(annual.begin(PERIOD[0]), D(2026, 12, 26))
        self.assertIsNone(annual.rule_on(PERIOD, D(2026, 12, 25)))
        self.assertIs(annual.rule_on(PERIOD, D(2026, 12, 26)), PERIOD[0])

    def test_twelve_days_a_year_and_26_december_starts_the_next_year(self):
        got = days(PERIOD, OLD, D(2027, 12, 31))
        self.assertEqual(len([1 for _, jar, _ in got if jar == 2027]), 12)               # 26 Dec 2026 .. 26 Nov 2027
        self.assertEqual(got[-1], (D(2027, 12, 26), 2028, D(2029, 6, 30)))

    def test_nothing_is_carried_from_before(self):
        self.assertEqual(annual.opening_years(PERIOD), [])
        self.assertFalse(annual.needs_opening(PERIOD, OLD))
        self.assertEqual(days(PERIOD, OLD, D(2026, 12, 31), opening={2026: 5})[0][0], D(2026, 12, 26))

    def test_a_new_worker_waits_12_months_then_one_day_every_26th(self):
        joan = D(2026, 9, 3)
        got = days(PERIOD, joan, D(2027, 11, 30))
        self.assertEqual([d for d, _, _ in got], [D(2027, 9, 26), D(2027, 10, 26), D(2027, 11, 26)])
        self.assertEqual(days(PERIOD, D(2026, 4, 10), D(2027, 4, 30))[0][0], D(2027, 4, 26))
        self.assertEqual(days(PERIOD, D(2026, 9, 26), D(2027, 9, 30))[0][0], D(2027, 9, 26))  # 12 months that day
        self.assertEqual(days(PERIOD, D(2026, 9, 27), D(2027, 10, 31))[0][0], D(2027, 10, 26))

    def test_twelve_at_once_for_a_new_worker_is_still_there_when_chosen(self):
        lump = [annual.Rule(JAN, True, False, 6, period_day=26, zero_before=True)]
        self.assertEqual(annual.lots(lump, D(2026, 9, 3), {}, D(2027, 9, 3))[-1].days, 12)

    def test_period_from_the_1st_and_short_months(self):
        first = [annual.Rule(JAN, True, False, 6, period_day=1)]
        self.assertEqual(days(first, OLD, JAN, {2026: 0}), [(JAN, 2027, D(2028, 6, 30))])
        thirty_one = [annual.Rule(D(2027, 3, 1), True, False, 6, period_day=31, zero_before=True)]
        self.assertEqual(days(thirty_one, OLD, D(2027, 3, 31))[0][0], D(2027, 2, 28))   # no 31 Feb: its last day

    def test_the_old_rules_are_untouched(self):
        self.assertEqual(annual.begin(g36.MONTHLY[0]), JAN)
        self.assertEqual(annual.opening_years(g36.MONTHLY), [2026])
        self.assertEqual(days(g36.MONTHLY, OLD, D(2027, 2, 28), {2026: 0}),
                         [(D(2027, 1, 31), 2027, D(2028, 6, 30)), (D(2027, 2, 28), 2027, D(2028, 6, 30))])


class PeriodRuleTests(g36.AnnualRuleTests):
    def period(self, status=200, **kw):
        return self.rule(status, **{"credit": "period", "opening": "zero", "newcomer": "monthly", **kw})

    def test_the_settings_keep_the_payroll_day(self):
        p = self.period()
        r = p["rules"][0]
        self.assertEqual((r["credit"], r["period_day"], r["begins"], r["started"]), ("period", 26, "2026-12-26", False))
        self.assertEqual((r["opening"], r["newcomer"], p["period_day"]), ("zero", "monthly", 26))
        self.assertEqual((p["years"], p["missing"]), ([], 0))                             # no saldo awal to fill in
        self.period(400, monthly=False)                                                  # 12 at once has no period day

    def test_26_december_brings_one_day_of_cuti_2027(self):
        self.period()
        self.assertEqual(annual_balance(self.rudi, D(2026, 12, 25))["mode"], "year")     # the old count until then
        b = annual_balance(self.rudi, D(2026, 12, 26))
        self.assertEqual((b["mode"], b["left"]), ("jar", 1))
        self.assertEqual(b["jars"], [{"year": 2027, "left": 1, "until": "2028-06-30"}])
        self.assertEqual(b["next"], {"date": "2027-01-26", "days": 1})
        self.at(D(2026, 12, 26))
        r = self.ask(self.rudi, start_date="2026-12-28", end_date="2026-12-28")          # a Monday, from the new day
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.ask(self.rudi, start_date="2026-12-29", end_date="2026-12-29").status_code, 400)

    def test_a_new_worker_sees_when_his_first_day_comes(self):
        self.period()
        b = annual_balance(self.citra, D(2027, 3, 1))                                    # joined 1 Jun 2026
        self.assertEqual((b["left"], b["entitled"], b["from_date"]), (0, 0, "2027-06-26"))
        self.at(D(2027, 3, 1))
        r = self.ask(self.citra, start_date="2027-06-14", end_date="2027-06-14")
        self.assertEqual(r.status_code, 400)
        self.assertIn("mulai 26-06-2027", r.data["errors"]["end_date"])
        self.assertEqual(annual_balance(self.citra, D(2027, 6, 26))["left"], 1)

    def test_the_phone_says_the_same_day_before_the_rule_starts(self):                    # G41b
        self.assertEqual(annual_balance(self.citra, D(2026, 12, 23))["from_date"], "2027-06-01")   # no rule yet
        self.rule()                                                                      # 12 at once after 12 months
        self.assertEqual(annual_balance(self.citra, D(2026, 12, 23))["from_date"], "2027-06-01")
        self.period()
        b = annual_balance(self.citra, D(2026, 12, 23))
        self.assertEqual((b["mode"], b["from_date"]), ("year", "2027-06-26"))            # the old count, the new day

    def test_a_running_rule_keeps_its_day_a_waiting_one_follows_the_payroll(self):
        PayrollSettings.for_org(self.org)
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=21)
        self.assertEqual(self.period()["rules"][0]["begins"], "2026-12-21")               # waiting: today's payroll day
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=26)
        self.assertEqual(self.period()["rules"][0]["begins"], "2026-12-26")
        self.at(D(2027, 1, 4))
        PayrollSettings.objects.filter(organization=self.org).update(period_start_day=1)
        p = self.period(carry_months=3)                                                  # running: days given stay put
        self.assertEqual((p["rules"][0]["period_day"], p["rules"][0]["carry_months"]), (26, 3))
        self.assertEqual(p["period_day"], 1)                                             # the page shows the difference

    def test_the_phone_and_the_law_page_say_it(self):
        self.period()
        self.as_(self.budi)
        self.assertEqual(self.client.get(base.MINE).data["annual_coming"],
                         "Mulai 26-12-2026: cuti tahunan bertambah 1 hari setiap tanggal 26.")
        self.at(D(2027, 1, 4))
        self.as_("hr")
        row = {r["key"]: r for r in self.client.get("/api/hr/payroll/law-check/").data["rows"]}["annual_leave"]
        self.assertEqual(row["status"], "differs")
        self.assertIn("tanggal 26", row["company"])
        self.assertEqual(AnnualLeaveRule.objects.get().period_day, 26)


for _name in [n for n in dir(g36.AnnualRuleTests) if n.startswith("test_")]:            # they run in test_g36_1
    setattr(PeriodRuleTests, _name, None)
