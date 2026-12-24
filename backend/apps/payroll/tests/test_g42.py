"""
G42 (24 Des 2026) — Slip gaji di HP: the worker's own slip of a locked payroll, when Pengaturan payroll says so.
Made-up people: test_slips' PT Beton Bintan (Sudar the loader, Toni; Anthony HR). Today: 26 Okt 2026 07:00 WIB.
"""
from datetime import datetime
from unittest import mock

from apps.authentication.models import CustomUser
from apps.payroll.models import PhoneSlipOpen
from apps.payroll.tests import test_slips as base

RUNS, SETTINGS = base.RUNS, "/api/hr/payroll/settings/"
MINE = "/api/worker/slips/"


class PhoneSlipTests(base.SlipTests):
    def setUp(self):
        super().setUp()
        self.hr = CustomUser.objects.get(email="hr@beton.id")
        self.sudar_user = CustomUser.objects.create_user(email="sudar@beton.id", password="pass12345!", full_name="Sudar")
        self.loader.user = self.sudar_user
        self.loader.save(update_fields=["user"])

    def rules(self, status=200, **kw):
        self.client.force_authenticate(self.hr)
        r = self.client.patch(SETTINGS, {"phone_slips": kw}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def locked(self):
        self.client.force_authenticate(self.hr)
        run = self.make_run("2026-11")                                  # 26 Okt - 25 Nov, pay date 05 Des
        self.client.post(f"{RUNS}{run}/lock/", {"action": "lock"}, format="json")
        return run

    def as_sudar(self):
        self.client.force_authenticate(self.sudar_user)

    def test_off_until_hr_switches_it_on(self):
        run = self.locked()
        self.as_sudar()
        self.assertEqual(self.client.get(MINE).data, {"success": True, "enabled": False, "slips": [], "latest": None})
        self.assertEqual(self.client.get(f"{MINE}{run}/").status_code, 404)

    def test_on_lock_the_worker_sees_exactly_the_printed_slip(self):
        self.rules(enabled=True)
        self.client.force_authenticate(self.hr)
        draft = self.make_run("2026-11")
        self.as_sudar()
        self.assertEqual(self.client.get(MINE).data["slips"], [])                  # a draft never reaches the phone
        self.assertEqual(self.client.get(f"{MINE}{draft}/").status_code, 404)
        self.client.force_authenticate(self.hr)
        self.client.post(f"{RUNS}{draft}/lock/", {"action": "lock"}, format="json")
        printed = next(s for s in self.client.get(f"{RUNS}{draft}/slips/").data["slips"]
                       if s["employee"]["full_name"] == "Sudar")
        self.as_sudar()
        rows = self.client.get(MINE).data["slips"]
        self.assertEqual([(r["run_id"], r["new"]) for r in rows], [(draft, True)])
        self.assertNotIn("net", rows[0])                                            # no amounts in the list
        brief = self.client.get(MINE + "?brief=1").data
        self.assertEqual((brief["count"], brief["latest"]["new"]), (1, True))
        slip = self.client.get(f"{MINE}{draft}/").data
        self.assertEqual(slip["slip"], printed)
        self.assertEqual(slip["slip"]["employee"]["full_name"], "Sudar")           # his own line, from his login
        self.assertFalse(self.client.get(MINE).data["slips"][0]["new"])
        self.client.get(f"{MINE}{draft}/")
        self.assertEqual(PhoneSlipOpen.objects.get().times, 2)
        self.client.force_authenticate(self.hr)
        hr = self.client.get(f"{RUNS}{draft}/phone-slips/").data
        self.assertEqual((hr["visible"], hr["people"], hr["with_login"], hr["opened"]), (True, 2, 1, 1))

    def test_on_the_pay_date_at_the_hour_chosen(self):
        self.rules(enabled=True, when="pay_date", time="8:30")
        run = self.locked()
        self.as_sudar()
        self.assertEqual(self.client.get(MINE).data["slips"], [])
        self.client.force_authenticate(self.hr)
        hr = self.client.get(f"{RUNS}{run}/phone-slips/").data
        self.assertEqual((hr["visible"], hr["opens_at"][:16]), (False, "2026-12-05T08:30"))
        self.as_sudar()
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 5, 8, 29, tzinfo=base.WIB)):
            self.assertEqual(self.client.get(f"{MINE}{run}/").status_code, 404)
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 5, 8, 30, tzinfo=base.WIB)):
            self.assertEqual(len(self.client.get(MINE).data["slips"]), 1)

    def test_older_slips_stay_off_when_hr_says_so(self):
        self.rules(enabled=True, since="2026-12")
        run = self.locked()
        self.as_sudar()
        self.assertEqual(self.client.get(MINE).data["slips"], [])
        self.client.force_authenticate(self.hr)
        self.assertFalse(self.client.get(f"{RUNS}{run}/phone-slips/").data["listed"])
        self.rules(enabled=True, since="2026-11")
        self.as_sudar()
        self.assertEqual(len(self.client.get(MINE).data["slips"]), 1)

    def test_reopening_the_payroll_takes_the_slip_away(self):
        self.rules(enabled=True)
        run = self.locked()
        self.client.force_authenticate(self.hr)
        self.client.post(f"{RUNS}{run}/lock/", {"action": "reopen", "note": "salah lembur"}, format="json")
        self.as_sudar()
        self.assertEqual(self.client.get(f"{MINE}{run}/").status_code, 404)

    def test_wrong_settings_are_refused(self):
        for bad in ({"enabled": True, "when": "x"}, {"enabled": True, "time": "25:00"}, {"enabled": True, "since": "2026-13"}):
            self.rules(400, **bad)
        saved = self.rules(enabled=True, when="pay_date", time="7:05")["settings"]["phone_slips"]
        self.assertEqual(saved, {"enabled": True, "when": "pay_date", "time": "07:05", "since": None})


for _name in [n for n in dir(base.SlipTests) if n.startswith("test_")]:                  # they run in test_slips
    setattr(PhoneSlipTests, _name, None)
