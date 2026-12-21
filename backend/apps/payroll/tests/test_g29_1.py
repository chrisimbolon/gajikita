"""
G29-1 (9 Des 2026): pengajuan kasbon dari HP. The worker asks on his phone, (his atasan,) HR decides, HR hands the
money over ("Dicairkan") and only then the payroll deducts it. Made-up people: test_item_grid's PT Contoh Item
(Andi I-1, Budi I-2, gaji pokok 3.000.000 a month); "today" is 26 Oct 2026, so the November payroll (26 Okt -
25 Nov) is the one a kasbon handed over today lands in.
"""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll import kasbon_rules as K
from apps.payroll.models import EmployeeLoan, KasbonRequest, PayRunItem, PayRunLine
from apps.payroll.tests import test_item_grid as base

SETTINGS = "/api/hr/payroll/settings/"
RUNS = "/api/hr/payroll/runs/"
PHONE = "/api/worker/kasbon/"
HR = "/api/hr/payroll/kasbon/"
ON = {"enabled": True}


class KasbonRuleTests(SimpleTestCase):
    def test_settings(self):
        self.assertEqual(K.parse(None), K.Rules())
        self.assertFalse(K.parse({}).enabled)
        r = K.parse({"enabled": True, "approver": "atasan_hr", "limit": {"kind": "pct", "value": "50"},
                     "cutoff_day": "20", "installment": True, "max_months": 6})
        self.assertEqual(r.as_json(), {"enabled": True, "approver": "atasan_hr", "limit": {"kind": "pct", "value": "50"},
                                       "cutoff_day": 20, "installment": True, "max_months": 6,
                                       "above_limit": "special", "ask_until_day": None})            # G29-4, G37-K
        for bad in ({"enabled": "ya"}, {"approver": "bos"}, {"limit": {"kind": "pct", "value": "150"}},
                    {"limit": {"kind": "rp", "value": "500"}}, {"limit": {"kind": "rp", "value": "12,5"}},
                    {"cutoff_day": 32}, {"max_months": 1}, [1]):
            with self.assertRaises(K.KasbonRuleError):
                K.parse(bad)
        self.assertEqual(K.parse_or_off({"approver": "bos"}), K.Rules())

    def test_the_month_that_deducts(self):
        self.assertEqual(K.pay_month(date(2026, 11, 12), 26), date(2026, 11, 1))
        self.assertEqual(K.pay_month(date(2026, 10, 28), 26), date(2026, 11, 1))
        self.assertEqual(K.pay_month(date(2026, 11, 26), 26), date(2026, 12, 1))
        self.assertEqual(K.pay_month(date(2026, 12, 30), 26), date(2027, 1, 1))
        self.assertEqual(K.pay_month(date(2026, 11, 20), 26, 20), date(2026, 11, 1))
        self.assertEqual(K.pay_month(date(2026, 11, 21), 26, 20), date(2026, 12, 1))     # after the cut-off
        self.assertEqual(K.pay_month(date(2026, 10, 28), 26, 20), date(2026, 11, 1))     # 28 Okt is before 20 Nov
        self.assertEqual(K.pay_month(date(2026, 11, 21), 1, 20), date(2026, 12, 1))
        self.assertEqual(K.pay_month(date(2026, 11, 30), 1), date(2026, 11, 1))
        self.assertEqual(K.pay_month(date(2026, 11, 24), 26, 28), date(2026, 11, 1))     # a cut-off after the end

    def test_money(self):
        for raw, want in (("500.000", 500000), ("500000", 500000), (500000, 500000), ("Rp 500.000,00", 500000)):
            self.assertEqual(K.amount_of(raw), Decimal(want), raw)
        for raw in ("12,5", "abc", -5, 0, True, None, "", "1.5e3x"):
            self.assertIsNone(K.amount_of(raw), raw)
        rules = K.parse({"enabled": True, "limit": {"kind": "pct", "value": "33"}})
        self.assertEqual(K.limit_for(rules, Decimal("2800000")), Decimal("924000"))
        self.assertEqual(K.limit_for(rules, K.monthly_base("daily", Decimal("100000"))), Decimal("825000"))
        self.assertIsNone(K.limit_for(rules, K.monthly_base("piece", Decimal("100000"))))
        self.assertIsNone(K.limit_for(K.parse(ON), Decimal("3000000")))
        self.assertEqual(K.installment_for(Decimal("2500000"), 8), Decimal("313000"))
        self.assertEqual(K.installment_for(Decimal("1000000"), 3), Decimal("334000"))
        self.assertEqual(K.installment_for(Decimal("500000"), 1), Decimal("500000"))

    def test_what_may_be_asked(self):
        on = K.parse({"enabled": True, "limit": {"kind": "rp", "value": "1000000"}, "above_limit": "block"})   # G29-4
        ask = lambda rules, amount, kind=K.KASBON, months=1, reason="", used=Decimal("0"): K.ask_problem(
            rules, kind, amount, months, reason, used, K.limit_for(rules, Decimal("3000000")))
        self.assertEqual(ask(K.Rules(), Decimal("500000")), K.DISABLED)
        self.assertIsNone(ask(on, Decimal("500000")))
        self.assertIn("Rp 10.000", ask(on, Decimal("5000")))
        self.assertIn("Yang masih bisa diajukan: Rp 400.000", ask(on, Decimal("500000"), used=Decimal("600000")))
        self.assertIn("sudah terpakai", ask(on, Decimal("500000"), used=Decimal("1000000")))
        self.assertIn("lewat HR", ask(on, Decimal("3000000"), K.CICILAN, 3, "renovasi"))
        both = K.parse({"enabled": True, "installment": True, "max_months": 6})
        self.assertIsNone(ask(both, Decimal("3000000"), K.CICILAN, 3, "renovasi"))
        self.assertIn("2 sampai 6", ask(both, Decimal("3000000"), K.CICILAN, 7, "renovasi"))
        self.assertIn("keperluan", ask(both, Decimal("3000000"), K.CICILAN, 3, ""))

    def test_steps(self):
        self.assertEqual(K.first_status(K.parse(ON), True), K.HR)
        self.assertEqual(K.first_status(K.parse({**ON, "approver": "atasan_hr"}), True), K.ATASAN)
        self.assertEqual(K.first_status(K.parse({**ON, "approver": "atasan_hr"}), False), K.HR)
        self.assertIsNone(K.withdraw_problem(K.ATASAN))
        self.assertIsNotNone(K.withdraw_problem(K.APPROVED))
        self.assertIn("alasan", K.hr_problem(K.HR, K.REJECTED, ""))
        self.assertIsNone(K.hr_problem(K.APPROVED, K.REJECTED, "tidak jadi"))
        self.assertIsNotNone(K.hr_problem(K.PAID, K.REJECTED, "tidak jadi"))
        self.assertIsNotNone(K.hr_problem(K.APPROVED, K.APPROVED, ""))
        today = date(2026, 10, 26)
        self.assertEqual(K.pay_problem(K.HR, today, K.TUNAI, today, today), "Setujui dulu sebelum dicairkan.")
        self.assertIn("belum lewat", K.pay_problem(K.APPROVED, date(2026, 10, 27), K.TUNAI, today, today))
        self.assertIn("sebelum tanggal pengajuan", K.pay_problem(K.APPROVED, date(2026, 10, 20), K.TUNAI, today, today))
        self.assertIn("tunai atau transfer", K.pay_problem(K.APPROVED, today, "cek", today, today))
        self.assertIsNone(K.pay_problem(K.APPROVED, today, K.TRANSFER, today, today))


class KasbonApiTests(base.ItemGridTests):
    def setUp(self):
        super().setUp()
        self.hr = CustomUser.objects.get(email="hr@item.id")
        self.andi = Employee.objects.get(employee_no="I-1")
        self.budi = Employee.objects.get(employee_no="I-2")
        for e, phone in ((self.andi, "081200000021"), (self.budi, "081200000022")):
            enable_login(e, phone)
            e.refresh_from_db()
        self.nov = self.client.post(RUNS, {"month": "2026-11"}, format="json").data["run"]

    # ── helpers ──
    def as_(self, who):
        self.client.force_authenticate(who if isinstance(who, CustomUser) else who.user)

    def rules(self, **kw):
        self.as_(self.hr)
        r = self.client.patch(SETTINGS, {"kasbon_requests": {"enabled": True, **kw}}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def ask(self, who, status=201, **body):
        self.as_(who)
        r = self.client.post(PHONE, {"kind": "kasbon", "amount": "500.000", "reason": "", **body}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def hr_post(self, x, what, status=200, **body):
        self.as_(self.hr)
        r = self.client.post(f"{HR}{x}/{what}/", body, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def nov_line(self, who):
        return PayRunLine.objects.get(run_id=self.nov["id"], employee=who)

    # ── tests ──
    def test_off_until_hr_turns_it_on(self):
        self.as_(self.budi)
        home = self.client.get(PHONE).data
        self.assertEqual((home["enabled"], home["mine"]), (False, []))
        self.assertEqual(self.ask(self.budi, 403)["message"], K.DISABLED)
        self.as_(self.hr)
        self.assertEqual(self.client.get(SETTINGS).data["settings"]["kasbon_requests"], {})
        r = self.client.patch(SETTINGS, {"kasbon_requests": {"enabled": True, "limit": {"kind": "pct", "value": "150"}}},
                              format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("1 sampai 100", str(r.data))
        self.rules()
        self.assertTrue(self.client.get(SETTINGS).data["settings"]["kasbon_requests"]["enabled"])
        self.as_(self.budi)
        self.assertTrue(self.client.get(PHONE).data["enabled"])

    def test_ask_approve_hand_over_and_it_is_deducted(self):
        self.rules()
        before = self.nov_line(self.budi).net
        x = self.ask(self.budi, reason="bayar sekolah")["mine"][0]
        self.assertEqual((x["status"], x["amount"], x["can_withdraw"]), ("hr", "500000", True))
        self.assertIn("menunggu", self.ask(self.budi, 400, amount="100000")["message"])     # one at a time
        self.as_(self.hr)
        listing = self.client.get(HR).data
        self.assertEqual((listing["to_handle"], listing["month"]), (1, "November 2026"))
        row = listing["rows"][0]
        self.assertEqual((row["employee"]["employee_no"], row["can_approve"], row["can_pay"]), ("I-2", True, False))
        self.assertEqual(row["estimate"]["net"], str(before.quantize(Decimal("1"))))
        self.assertFalse(EmployeeLoan.objects.exists())                       # nothing deducted while it waits
        out = self.hr_post(x["id"], "decide", decision="approved", note="",
                           pay={"paid_on": "2026-10-26", "via": "tunai"})
        self.assertIn("dipotong penuh di gaji November 2026", out["message"])
        loan = EmployeeLoan.objects.get()
        self.assertEqual((loan.amount, loan.installment, loan.start_month, loan.note),
                         (Decimal("500000"), Decimal("500000"), date(2026, 11, 1), "HP, cair 26 Okt"))
        self.assertEqual(KasbonRequest.objects.get().loan, loan)
        item = PayRunItem.objects.get(line__run_id=self.nov["id"], loan=loan)
        self.assertEqual((item.amount, item.label), (Decimal("500000"), "Kasbon (HP, cair 26 Okt)"))
        self.assertEqual(self.nov_line(self.budi).net, before - Decimal("500000"))
        self.assertFalse(PayRunItem.objects.filter(line__run_id=self.run["id"], loan=loan).exists())   # not October
        self.as_(self.budi)
        mine = self.client.get(PHONE).data["mine"][0]
        self.assertEqual((mine["status"], mine["deduct_month"], mine["via"], mine["can_withdraw"]),
                         ("paid", "November 2026", "tunai", False))
        self.assertNotIn("estimate", mine)                                      # never his pay on the phone
        self.assertEqual(set(AuditEntry.objects.filter(action__startswith="payroll.kasbon").values_list("action", flat=True)),
                         {"payroll.kasbon_ask", "payroll.kasbon_decide", "payroll.kasbon_pay"})

    def test_approve_first_hand_over_later(self):
        self.rules()
        x = self.ask(self.budi)["mine"][0]
        self.assertIn("Cairkan", self.hr_post(x["id"], "decide", decision="approved")["message"])
        self.assertFalse(EmployeeLoan.objects.exists())
        self.assertTrue(self.client.get(HR).data["rows"][0]["can_pay"])
        self.assertIn("belum lewat", self.hr_post(x["id"], "pay", 400, paid_on="2026-10-27", via="tunai")["message"])
        self.assertIn("tunai atau transfer", self.hr_post(x["id"], "pay", 400, paid_on="2026-10-26", via="cek")["message"])
        self.hr_post(x["id"], "pay", paid_on="2026-10-26", via="transfer")
        self.assertEqual(KasbonRequest.objects.get().paid_via, "transfer")
        self.assertEqual(self.hr_post(x["id"], "pay", 400, paid_on="2026-10-26", via="tunai")["message"], "Sudah dicairkan.")
        self.assertIsNotNone(self.hr_post(x["id"], "decide", 400, decision="rejected", note="batal")["message"])
        self.assertEqual(EmployeeLoan.objects.count(), 1)

    def test_rejected_with_a_reason_he_can_read(self):
        self.rules()
        x = self.ask(self.budi)["mine"][0]
        self.assertIn("alasan", self.hr_post(x["id"], "decide", 400, decision="rejected", note="")["message"])
        self.hr_post(x["id"], "decide", decision="rejected", note="Kasbon bulan ini sudah cukup")
        self.as_(self.budi)
        latest = self.client.get(PHONE, {"brief": "1"}).data["latest"]
        self.assertEqual((latest["status"], latest["decision_note"]), ("rejected", "Kasbon bulan ini sudah cukup"))
        self.ask(self.budi)                                                     # he may ask again

    def test_he_takes_it_back(self):
        self.rules()
        x = self.ask(self.budi)["mine"][0]
        self.as_(self.budi)
        self.assertEqual(self.client.post(f"{PHONE}{x['id']}/withdraw/").data["mine"][0]["status"], "cancelled")
        self.assertEqual(self.client.post(f"{PHONE}{x['id']}/withdraw/").status_code, 400)
        self.as_(self.andi)
        self.assertEqual(self.client.post(f"{PHONE}{x['id']}/withdraw/").status_code, 404)   # not his
        self.hr_post(x["id"], "decide", 400, decision="approved")

    def test_the_monthly_limit(self):
        self.rules(limit={"kind": "pct", "value": "50"}, above_limit="block")  # 50% of 3.000.000 (G29-4: block)
        self.as_(self.budi)
        self.assertEqual((self.client.get(PHONE).data["limit"], self.client.get(PHONE).data["left"]),
                         ("1500000", "1500000"))
        x = self.ask(self.budi, amount="1000000")["mine"][0]
        self.hr_post(x["id"], "decide", decision="approved", pay={"paid_on": "2026-10-26", "via": "tunai"})
        self.assertIn("Yang masih bisa diajukan: Rp 500.000", self.ask(self.budi, 400, amount="600000")["message"])
        self.assertEqual(self.ask(self.budi, amount="500000")["left"], "0")
        self.as_(self.hr)                                                       # G29-1b: HR's list, as HR
        self.assertFalse(self.client.get(HR).data["rows"][0]["over_limit"])

    def test_atasan_first(self):
        self.rules(approver="atasan_hr")
        Employee.objects.filter(pk=self.budi.pk).update(mandor=self.andi)
        x = self.ask(self.budi)["mine"][0]
        self.assertEqual(x["status"], "atasan")
        self.assertEqual(self.ask(self.andi)["mine"][0]["status"], "hr")          # no atasan: straight to HR
        self.as_(self.andi)
        home = self.client.get(PHONE).data
        self.assertEqual((home["to_decide"], home["team"][0]["employee"]["employee_no"]), (1, "I-2"))
        self.assertEqual(self.client.get(PHONE, {"brief": "1"}).data["to_decide"], 1)
        self.as_(self.budi)
        self.assertEqual(self.client.post(f"{PHONE}{x['id']}/decide/", {"decision": "approved"}).status_code, 404)
        self.as_(self.andi)
        r = self.client.post(f"{PHONE}{x['id']}/decide/", {"decision": "rejected", "note": ""}, format="json")
        self.assertIn("alasan", r.data["message"])
        r = self.client.post(f"{PHONE}{x['id']}/decide/", {"decision": "approved", "note": "ok"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(KasbonRequest.objects.get(pk=x["id"]).status, "hr")
        self.assertEqual(self.client.post(f"{PHONE}{x['id']}/decide/", {"decision": "approved"}).status_code, 400)
        self.as_(self.hr)
        rows = {r["id"]: r["atasan"] for r in self.client.get(HR).data["rows"]}    # G33-4c: same clock time = any order
        self.assertEqual((len(rows), rows[x["id"]]), (2, "Andi Contoh"))

    def test_hr_need_not_wait_for_the_atasan(self):
        self.rules(approver="atasan_hr")
        Employee.objects.filter(pk=self.budi.pk).update(mandor=self.andi)
        x = self.ask(self.budi)["mine"][0]
        self.hr_post(x["id"], "decide", decision="approved", note="urgent")
        self.assertIn("tanpa menunggu atasan", AuditEntry.objects.get(action="payroll.kasbon_decide").summary)

    def test_cicilan(self):
        self.rules()
        self.assertIn("lewat HR", self.ask(self.budi, 400, kind="cicilan", amount="3000000", months=3,
                                           reason="renovasi")["message"])
        self.rules(installment=True, max_months=6)
        self.assertIn("2 sampai 6", self.ask(self.budi, 400, kind="cicilan", amount="3000000", months=12,
                                             reason="renovasi")["message"])
        x = self.ask(self.budi, kind="cicilan", amount="3000000", months=3, reason="renovasi rumah")["mine"][0]
        self.assertEqual((x["kind"], x["months"], x["installment"]), ("cicilan", 3, "1000000"))
        out = self.hr_post(x["id"], "decide", decision="approved", pay={"paid_on": "2026-10-26", "via": "transfer"})
        self.assertIn("3× Rp 1.000.000", out["message"])
        loan = EmployeeLoan.objects.get()
        self.assertEqual((loan.amount, loan.installment, loan.is_kasbon), (Decimal("3000000"), Decimal("1000000"), False))
        self.assertEqual(PayRunItem.objects.get(loan=loan).amount, Decimal("1000000"))

    def test_the_badge_counts_what_waits_for_hr(self):                       # G29-3
        self.as_(self.hr)
        self.assertEqual(self.client.get(HR, {"brief": "1"}).data, {"success": True, "enabled": False, "to_handle": 0})
        self.rules(approver="atasan_hr")
        Employee.objects.filter(pk=self.budi.pk).update(mandor=self.andi)
        b = self.ask(self.budi)["mine"][0]                                      # waits for his atasan: not HR's yet
        a = self.ask(self.andi)["mine"][0]                                      # no atasan: HR's
        self.as_(self.hr)
        self.assertEqual(self.client.get(HR, {"brief": "1"}).data["to_handle"], 1)
        self.hr_post(a["id"], "decide", decision="approved")                    # approved, not handed over: still HR's
        self.assertEqual(self.client.get(HR, {"brief": "1"}).data["to_handle"], 1)
        self.hr_post(a["id"], "pay", paid_on="2026-10-26", via="tunai")
        self.hr_post(b["id"], "decide", decision="rejected", note="belum bisa")
        self.assertEqual(self.client.get(HR, {"brief": "1"}).data, {"success": True, "enabled": True, "to_handle": 0})

    def test_other_companies_see_nothing(self):
        self.rules()
        x = self.ask(self.budi)["mine"][0]
        org = Organization.objects.create(name="PT Lain")
        other = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="HR Lain")
        OrganizationMembership.objects.create(organization=org, user=other, role="hr")
        self.as_(other)
        self.assertEqual(self.client.get(HR).data["rows"], [])
        r = self.client.post(f"{HR}{x['id']}/decide/", {"decision": "approved"}, format="json")
        self.assertEqual(r.status_code, 404)


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:
    setattr(KasbonApiTests, _name, None)
