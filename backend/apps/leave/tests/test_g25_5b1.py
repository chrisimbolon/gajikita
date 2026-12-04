"""
G25-5b-1 (4 Des 2026): sakit dari HP -> atasan -> HR memeriksa surat dokter (Anthony, WA 3 Des: "sakit: SPV, lalu
HR cek MC; MC fisik ke HR; sakit tanpa MC = UL"). A switch in Pengaturan cuti, off by default (atasan only, as
before). On: the atasan's yes keeps the request waiting for HR; HR approves with "surat dokter ada" (paid) or
"tanpa surat dokter" (the days unpaid = UL, tunjangan kehadiran hangus) and can change it later.
Made-up people: test_leave_api's PT Tol Bersih (Rudi the mandor, Budi his crew, Citra without a mandor) and
test_g13_3's PT Contoh Hadir (Tari sick on 7 Okt).
"""
from django.test import SimpleTestCase

from apps.attendance import rekap_codes
from apps.core.models import AuditEntry
from apps.leave import rules
from apps.leave.models import LeaveRequest, LeaveSettings
from apps.leave.tests import test_leave_api as base
from apps.payroll.tests import test_g13_3 as pay

MINE, HR = base.MINE, base.HR
SETTINGS = "/api/hr/leave/settings/"


class RuleTests(SimpleTestCase):
    def test_pay_kind_and_label(self):
        self.assertEqual(rules.pay_kind(rules.SICK, rules.MC_NONE), rules.SICK_NO_MC)
        self.assertEqual((rules.pay_kind(rules.SICK, rules.MC_OK), rules.pay_kind(rules.SICK, "")), (rules.SICK, rules.SICK))
        self.assertEqual(rules.pay_kind(rules.ANNUAL, rules.MC_NONE), rules.ANNUAL)          # only sick
        self.assertEqual(rules.label_of(rules.SICK, "", rules.MC_NONE), "Sakit tanpa surat dokter")
        self.assertEqual(rules.label_of(rules.SICK, "", rules.MC_OK), "Sakit")
        self.assertFalse(rules.PAID[rules.SICK_NO_MC])
        self.assertIn(rules.SICK_NO_MC, rules.UNPAID_PAY_KINDS)
        self.assertNotIn(rules.SICK_NO_MC, rules.KIND_LABELS)                                # never asked for

    def test_rekap_code(self):
        self.assertEqual(rekap_codes.LEAVE_CODES[rules.SICK_NO_MC], "STS")
        self.assertIn(("STS", "Sakit tanpa surat dokter (tidak dibayar)"), rekap_codes.LEGEND)


class SickHrTests(base.LeaveApiTests):
    def switch(self, on=True):
        self.as_("hr")
        r = self.client.patch(SETTINGS, {"sick_needs_hr": on}, format="json")
        self.assertEqual((r.status_code, r.data["settings"]["sick_needs_hr"]), (200, on), r.data)

    def sick(self, who, day="2026-10-27"):
        r = self.ask(who, kind="sick", start_date=day, end_date=day, reason="Demam")
        self.assertEqual(r.status_code, 201, r.data)
        return r

    def decide(self, who, leave_id, **body):
        self.as_(who)
        url = f"{HR if who == 'hr' else MINE}{leave_id}/decide/"
        return self.client.post(url, body, format="json")

    def test_off_by_default_the_atasan_decides_as_before(self):
        self.assertFalse(LeaveSettings.for_org(self.org).sick_needs_hr)
        r = self.sick(self.budi)
        self.assertNotIn("surat dokter asli", r.data["message"])
        r = self.decide(self.rudi, r.data["leave"]["id"], action="approve")
        self.assertEqual((r.data["leave"]["status"], r.data["leave"]["mc"], r.data["leave"]["paid"]), ("approved", "", True))

    def test_atasan_then_hr_without_letter_is_unpaid(self):
        self.switch()
        r = self.sick(self.budi)
        self.assertIn("serahkan surat dokter asli ke HR", r.data["message"])
        leave_id = r.data["leave"]["id"]

        r = self.decide(self.rudi, leave_id, action="approve")                       # the atasan: on to HR
        self.assertEqual(r.status_code, 200, r.data)
        lv = r.data["leave"]
        self.assertEqual((lv["status"], lv["waiting_hr"], lv["status_label"], lv["supervisor_ok_by"]),
                         ("pending", True, "Menunggu HR (surat dokter)", "Rudi Mandor"))
        mine = self.client.get(MINE).data
        self.assertEqual((mine["to_approve"], [x["id"] for x in mine["crew_recent"]]), ([], [leave_id]))
        again = self.decide(self.rudi, leave_id, action="reject", note="salah")
        self.assertEqual(again.status_code, 400)
        self.assertIn("menunggu HR", again.data["message"])

        self.as_("hr")
        data = self.client.get(HR, {"status": "waiting_hr"}).data
        self.assertEqual(([x["id"] for x in data["requests"]], data["counts"]["waiting_hr"], data["counts"]["pending"],
                          data["sick_needs_hr"]), ([leave_id], 1, 1, True))
        r = self.decide("hr", leave_id, action="approve")                            # HR must say: letter or not
        self.assertEqual(r.status_code, 400)
        self.assertIn("mc", r.data["errors"])
        r = self.decide("hr", leave_id, action="approve", mc="none")
        self.assertEqual(r.status_code, 200, r.data)
        lv = r.data["leave"]
        self.assertEqual((lv["status"], lv["mc"], lv["label"], lv["paid"], lv["waiting_hr"]),
                         ("approved", "none", "Sakit tanpa surat dokter", False, False))

        r = self.decide("hr", leave_id, action="mc", mc="ok")                        # the letter came after all
        self.assertEqual((r.data["leave"]["label"], r.data["leave"]["paid"], r.data["leave"]["mc_label"]),
                         ("Sakit", True, "Ada surat dokter (dibayar)"))
        actions = sorted(AuditEntry.objects.filter(target_id=leave_id).values_list("action", flat=True))
        self.assertEqual(actions, ["leave.approve", "leave.create", "leave.mc", "leave.supervisor_ok"])

    def test_without_a_mandor_hr_decides_with_the_letter(self):
        self.switch()
        leave_id = self.sick(self.citra).data["leave"]["id"]
        r = self.decide("hr", leave_id, action="approve", mc="ok")
        self.assertEqual((r.data["leave"]["status"], r.data["leave"]["mc"], r.data["leave"]["paid"]), ("approved", "ok", True))

    def test_other_leave_and_paper_forms_are_not_touched(self):
        self.switch()
        leave_id = self.ask(self.budi).data["leave"]["id"]                           # cuti tahunan
        r = self.decide(self.rudi, leave_id, action="approve")
        self.assertEqual((r.data["leave"]["status"], r.data["leave"]["waiting_hr"]), ("approved", False))
        self.as_("hr")
        r = self.client.post(HR, {"employee": str(self.citra.id), "kind": "sick", "start_date": "2026-10-28",
                                  "end_date": "2026-10-28", "reason": "Demam"}, format="multipart")
        self.assertEqual((r.data["leave"]["status"], r.data["leave"]["paid"]), ("approved", True))

    def test_mc_only_on_approved_sick_and_cancel_while_waiting(self):
        self.switch()
        leave_id = self.sick(self.budi).data["leave"]["id"]
        self.decide(self.rudi, leave_id, action="approve")
        r = self.decide("hr", leave_id, action="mc", mc="none")
        self.assertEqual(r.status_code, 400)
        self.as_(self.budi)
        r = self.client.post(f"{MINE}{leave_id}/cancel/")                            # recovered: still his to cancel
        self.assertEqual(r.data["leave"]["status"], "cancelled")

    def test_hr_can_still_reject_after_the_atasan(self):
        self.switch()
        leave_id = self.sick(self.budi).data["leave"]["id"]
        self.decide(self.rudi, leave_id, action="approve")
        r = self.decide("hr", leave_id, action="reject", note="Tidak ada keterangan")
        self.assertEqual(r.data["leave"]["status"], "rejected")

    def test_switch_is_audited(self):
        self.switch()
        self.assertTrue(AuditEntry.objects.filter(action="leave.settings",
                                                  summary__contains="sakit dari HP diperiksa HR").exists())


for _name in [n for n in dir(base.LeaveApiTests) if n.startswith("test_")]:
    setattr(SickHrTests, _name, None)


class PayrollTests(pay.PayRunTests):
    def test_sick_without_letter_is_unpaid_on_the_slip(self):
        LeaveRequest.objects.filter(employee=self.tari).update(mc=rules.MC_NONE)
        tari = self.lines()["Tari Contoh"]
        a = tari["auto"]
        self.assertEqual((a["sick_days"], a["unpaid_leave_days"]), (0, 1))
        self.assertIn("Tunjangan kehadiran Rp 150.000 hangus: tidak masuk tanpa upah 1 hari.", tari["result"]["warnings"])

    def test_with_letter_as_before(self):
        LeaveRequest.objects.filter(employee=self.tari).update(mc=rules.MC_OK)
        a = self.lines()["Tari Contoh"]["auto"]
        self.assertEqual((a["sick_days"], a["unpaid_leave_days"]), (1, 0))


for _name in [n for n in dir(pay.PayRunTests) if n.startswith("test_")]:
    setattr(PayrollTests, _name, None)
