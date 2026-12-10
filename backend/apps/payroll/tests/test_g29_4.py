"""
G29-4 (10 Des 2026): Anthony's answers. "Kasbon kecil itu 500k ... kasbon besar untuk permintaan dan approval khusus"
-> over the monthly limit he may still ask ("above_limit": "special", the default), HR / finance see it flagged;
"finance yg approve angka pastinya" -> the approved amount (at most what was asked) is what is handed over and
deducted. Same made-up company as test_g29_1 (Budi I-2, gaji pokok 3.000.000; today 26 Oct 2026).
"""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.core.models import AuditEntry
from apps.payroll import kasbon_rules as K
from apps.payroll.models import EmployeeLoan, KasbonRequest, PayRunItem
from apps.payroll.tests import test_g29_1 as g1

HR = g1.HR
PAY = {"paid_on": "2026-10-26", "via": "tunai"}


class AboveLimitRuleTests(SimpleTestCase):
    def test_rules(self):
        self.assertEqual(K.parse({"enabled": True}).above_limit, "special")
        self.assertEqual(K.parse({"enabled": True, "above_limit": "block"}).above_limit, "block")
        with self.assertRaises(K.KasbonRuleError):
            K.parse({"enabled": True, "above_limit": "kadang"})
        special = K.parse({"enabled": True, "limit": {"kind": "rp", "value": "500000"}})
        block = K.parse({"enabled": True, "limit": {"kind": "rp", "value": "500000"}, "above_limit": "block"})
        big, zero, lim = Decimal("1000000"), Decimal("0"), Decimal("500000")
        self.assertIsNone(K.ask_problem(special, K.KASBON, big, 1, "", zero, lim))
        self.assertIn("Melebihi batas", K.ask_problem(block, K.KASBON, big, 1, "", zero, lim))
        self.assertTrue(K.over_limit(K.KASBON, big, zero, lim))
        self.assertFalse(K.over_limit(K.CICILAN, big, zero, lim))
        self.assertFalse(K.over_limit(K.KASBON, big, zero, None))

    def test_the_approved_amount(self):
        asked = Decimal("1000000")
        self.assertIsNone(K.amount_problem(asked, Decimal("500000")))
        self.assertIsNone(K.amount_problem(asked, asked))
        self.assertIn("tidak boleh lebih", K.amount_problem(asked, Decimal("1000001")))
        self.assertIn("Rp 10.000", K.amount_problem(asked, Decimal("5000")))
        self.assertIn("Rp 10.000", K.amount_problem(asked, None))


class ApprovedAmountApiTests(g1.KasbonApiTests):
    def test_big_kasbon_is_asked_and_finance_sets_the_amount(self):
        self.rules(limit={"kind": "rp", "value": "500000"})                    # default: over the limit may be asked
        out = self.ask(self.budi, amount="1000000", reason="biaya rumah sakit")
        self.assertIn("persetujuan khusus", out["message"])
        x = out["mine"][0]
        self.assertEqual((x["above_limit"], x["approved_amount"], x["final_amount"]), (True, None, "1000000"))
        self.assertIn("persetujuan khusus", AuditEntry.objects.get(action="payroll.kasbon_ask").summary)
        self.as_(self.hr)
        row = self.client.get(HR).data["rows"][0]
        self.assertEqual((row["above_limit"], row["over_limit"]), (True, True))
        self.assertIn("tidak boleh lebih", self.hr_post(x["id"], "decide", 400, decision="approved", amount="1500000")["message"])
        self.assertIn("Rp 10.000", self.hr_post(x["id"], "decide", 400, decision="approved", amount="5.000")["message"])
        self.assertEqual(KasbonRequest.objects.get().status, "hr")                          # nothing changed
        out = self.hr_post(x["id"], "decide", decision="approved", amount="750.000")
        self.assertIn("Disetujui Rp 750.000 (diajukan Rp 1.000.000)", out["message"])
        self.assertFalse(EmployeeLoan.objects.exists())
        self.hr_post(x["id"], "pay", **PAY)
        loan = EmployeeLoan.objects.get()
        self.assertEqual((loan.amount, loan.installment, loan.original_amount),
                         (Decimal("750000"), Decimal("750000"), Decimal("1000000")))
        self.assertEqual(PayRunItem.objects.get(loan=loan).amount, Decimal("750000"))
        self.assertIn("Rp 750.000 (diajukan Rp 1.000.000)", AuditEntry.objects.get(action="payroll.kasbon_decide").summary)
        self.as_(self.budi)
        mine = self.client.get(g1.PHONE).data["mine"][0]
        self.assertEqual((mine["amount"], mine["approved_amount"], mine["final_amount"]), ("1000000", "750000", "750000"))

    def test_approve_as_asked_when_no_amount_is_given(self):
        self.rules()
        x = self.ask(self.budi)["mine"][0]
        self.hr_post(x["id"], "decide", decision="approved", note="", pay=PAY)
        self.assertEqual(KasbonRequest.objects.get().approved_amount, Decimal("500000"))
        self.assertEqual(EmployeeLoan.objects.get().amount, Decimal("500000"))
        self.assertFalse(KasbonRequest.objects.get().above_limit)

    def test_block_still_refuses(self):
        self.rules(limit={"kind": "rp", "value": "500000"}, above_limit="block")
        self.assertIn("Melebihi batas", self.ask(self.budi, 400, amount="600000")["message"])

    def test_the_limit_counts_what_was_approved(self):
        self.rules(limit={"kind": "rp", "value": "1000000"}, above_limit="block")
        x = self.ask(self.budi, amount="1000000")["mine"][0]
        self.hr_post(x["id"], "decide", decision="approved", amount="600000")          # approved, not handed over
        out = self.ask(self.budi, amount="400000")
        self.assertEqual(out["left"], "0")

    def test_a_smaller_cicilan(self):
        self.rules(installment=True, max_months=6)
        x = self.ask(self.budi, kind="cicilan", amount="3000000", months=3, reason="renovasi rumah")["mine"][0]
        self.hr_post(x["id"], "decide", decision="approved", amount="1500000", pay=PAY)
        loan = EmployeeLoan.objects.get()
        self.assertEqual((loan.amount, loan.installment), (Decimal("1500000"), Decimal("500000")))


for _name in [n for n in dir(g1.KasbonApiTests) if n.startswith("test_")]:
    setattr(ApprovedAmountApiTests, _name, None)
