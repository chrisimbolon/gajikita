"""
G33-3 (16 Des 2026): ½ hari cuti tahunan / izin tanpa upah asked on the phone, decided by the atasan or HR. What counts
stays AttendanceDay.half_day_leave; the day itself stays undecided. Made-up people (test_leave_api's PT Tol Bersih:
today Wed 28 Okt 2026, Mon-Sat 08:00-17:00; Budi -> atasan Rudi, 12 days of cuti; Citra new, no atasan).
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from apps.attendance.day_status import ShiftInfo, Status, Tap, evaluate_day
from apps.attendance.fingerprint_delete import apply as delete_import, plan as plan_delete
from apps.attendance.models import AttendanceDay, ClockEvent
from apps.core.models import AuditEntry
from apps.leave.models import HalfDayRequest, LeaveSettings
from apps.leave.services import annual_balance
from apps.leave.tests import test_leave_api as base
from apps.payroll.models import PayrollSettings
from apps.payroll.payrun import _days_by_employee, collect_numbers

MINE, HR = base.MINE, base.HR
WIB = ZoneInfo("Asia/Jakarta")
THU = date(2026, 10, 29)


class DayRuleTests(SimpleTestCase):
    """The pure rule: approved beforehand + nobody came = the other half is cut too."""
    def see(self, kind, taps=(), hour=20, **kw):
        args = dict(half_leave=kind, half_unchecked=True)
        args.update(kw)
        return evaluate_day(THU, ShiftInfo(time(8), time(17), 5, "123456"), list(taps),
                            datetime(2026, 10, 29, hour, tzinfo=WIB), WIB, **args)

    def test_nobody_came(self):
        r = self.see("unpaid")
        self.assertEqual((r.status, r.half_leave), (Status.ABSENT, ""))                  # 1 day, not 1½
        r = self.see("paid")
        self.assertEqual((r.status, r.half_leave, r.half_day, r.needs_review),
                         (Status.NO_CLOCK_IN, "unpaid", False, True))                    # ½ cuti + ½ cut

    def test_not_before_the_shift_ends_and_not_when_hr_decided(self):
        self.assertEqual(self.see("unpaid", hour=12).half_leave, "unpaid")
        self.assertEqual(self.see("paid", half_unchecked=False, decision="approved").half_leave, "paid")

    def test_a_power_cut_still_forgives_missing_taps(self):
        self.assertEqual(self.see("unpaid", event=("gangguan", "Mati lampu")).status, Status.ON_TIME)

    def test_someone_who_need_not_tap_is_still_cut_the_half_he_asked(self):
        r = self.see("unpaid", exempt="Kerja di Lobam")
        self.assertEqual((r.status, r.half_leave), (Status.EXEMPT, "unpaid"))

    def test_came_in_the_afternoon_and_stayed_late(self):
        at = lambda h, m=0: datetime(2026, 10, 29, h, m, tzinfo=WIB)
        r = self.see("unpaid", [Tap("in", at(13, 5)), Tap("out", at(19))])
        self.assertEqual((r.status, r.half_leave, r.overtime_proposed_minutes, r.needs_review),
                         (Status.ON_TIME, "unpaid", 120, True))                          # no late fine; lembur is asked


class HalfRequestTests(base.LeaveApiTests):
    def half(self, who, part="am", **body):
        return self.ask(who, **{"kind": "unpaid", "start_date": "2026-10-29", "end_date": "2026-10-29",
                                "reason": "Antar orang tua", "half": part, **body})

    def decide(self, who, pk, action="approve", note=""):
        self.as_(who)
        return self.client.post(f"{HR if who == 'hr' else MINE}{pk}/decide/", {"action": action, "note": note},
                                format="json")

    def approved(self, who=None, **body):
        pk = self.half(who or self.budi, **body).data["leave"]["id"]
        r = self.decide(self.rudi, pk)
        self.assertEqual(r.status_code, 200, r.data)
        return pk

    def day(self, d=THU):
        return AttendanceDay.objects.filter(employee=self.budi, date=d).first()

    def tap(self, *hours, d=THU):
        day, _ = AttendanceDay.objects.get_or_create(employee=self.budi, date=d, defaults={
            "organization": self.org, "shift": self.budi.default_shift})
        for kind, h in zip(("in", "out"), hours):
            at = datetime(d.year, d.month, d.day, h, tzinfo=WIB)
            ClockEvent.objects.create(organization=self.org, day=day, employee=self.budi, kind=kind,
                                      source="fingerprint", occurred_at=at, received_at=at)
        return day

    def numbers(self, d=THU):
        days = _days_by_employee(self.org, d, d, [self.budi.id]).get(self.budi.id, {})
        n = collect_numbers(self.budi, d, d, PayrollSettings.for_org(self.org), days, {},
                            datetime(2026, 11, 3, 9, tzinfo=WIB))
        return {k: n[k] for k in ("unpaid_days", "late_minutes", "overtime_open_days")}

    # ── asking ──
    def test_ask_and_the_atasan_approves(self):
        r = self.half(self.budi)
        self.assertEqual(r.status_code, 201, r.data)
        x = r.data["leave"]
        self.assertEqual((x["half"], x["days"], x["status"], x["paid"], x["label"]),
                         ("am", 0.5, "pending", False, "½ hari izin tanpa upah (pagi)"))
        self.assertIn("Rudi Mandor", r.data["message"])
        self.assertIsNone(self.day())                                                  # nothing counts yet

        self.as_(self.rudi)
        mine = self.client.get(MINE).data
        self.assertEqual([(q["employee"]["full_name"], q["half"]) for q in mine["to_approve"]], [("Budi", "am")])
        r = self.decide(self.rudi, x["id"])
        self.assertEqual((r.data["leave"]["status"], r.data["leave"]["decided_by"]), ("approved", "Rudi Mandor"))
        day = self.day()
        self.assertEqual((day.half_day_leave, day.decision, day.waive_late), ("unpaid", "", False))
        self.as_(self.budi)
        self.assertEqual([q["status"] for q in self.client.get(MINE).data["requests"]], ["approved"])
        self.assertEqual(sorted(AuditEntry.objects.filter(target_id=x["id"]).values_list("action", flat=True)),
                         ["leave.half_approved", "leave.half_ask"])
        self.assertEqual(self.decide(self.rudi, x["id"]).status_code, 400)              # decided once

    def test_what_is_refused(self):
        self.assertIn("½ hari hanya untuk", self.half(self.budi, kind="sick").data["message"])
        self.assertIn("keterangan", self.half(self.budi, reason=" ").data["message"])
        self.assertIn("bukan hari kerja", self.half(self.budi, start_date="2026-11-01").data["message"])
        self.assertIn("Belum berhak", self.half(self.citra, kind="annual").data["message"])
        self.assertEqual(self.half(self.budi, part="noon").status_code, 400)
        LeaveSettings.objects.update_or_create(organization=self.org, defaults={"notice_days": 2})
        self.assertIn("H-2", self.half(self.budi).data["message"])
        self.assertEqual(HalfDayRequest.objects.count(), 0)

    def test_one_request_per_date_whole_or_half(self):
        self.assertEqual(self.half(self.budi).status_code, 201)
        self.assertIn("Sudah ada pengajuan ½ hari", self.half(self.budi, part="pm").data["message"])
        whole = self.ask(self.budi, start_date="2026-10-28", end_date="2026-10-30")
        self.assertIn("Sudah ada ½ hari", whole.data["message"])
        self.assertEqual(self.ask(self.budi).status_code, 201)                          # cuti 2-7 Nov
        self.assertIn("Sudah ada cuti tahunan", self.half(self.budi, start_date="2026-11-03").data["message"])

    def test_waiting_cuti_keeps_half_a_day_aside_once(self):
        pk = self.half(self.budi, kind="annual").data["leave"]["id"]
        left = lambda: annual_balance(self.budi, date(2026, 10, 28))["left"]
        self.assertEqual(left(), 11.5)
        self.decide(self.rudi, pk)
        self.assertEqual((left(), self.day().half_day_leave), (11.5, "paid"))            # not counted twice
        self.as_("hr")
        self.assertEqual(self.decide("hr", pk, "cancel").data["leave"]["status"], "cancelled")
        self.assertEqual((left(), self.day().half_day_leave), (12, ""))

    def test_the_last_half_day_can_be_approved(self):
        for i in range(23):                                                             # 11,5 days gone
            AttendanceDay.objects.create(organization=self.org, employee=self.budi, date=date(2026, 3, i + 1),
                                         decision="approved", half_day_leave="paid")
        pk = self.half(self.budi, kind="annual").data["leave"]["id"]
        self.assertEqual(annual_balance(self.budi, THU)["left"], 0)
        self.assertEqual(self.decide(self.rudi, pk).status_code, 200)
        self.assertIn("Sisa cuti tahunan 0 hari",
                      self.half(self.budi, kind="annual", start_date="2026-10-30").data["message"])

    # ── who may decide ──
    def test_only_the_atasan_or_hr_and_the_worker_while_waiting(self):
        pk = self.half(self.budi).data["leave"]["id"]
        self.assertEqual(self.decide(self.citra, pk).status_code, 403)
        self.assertEqual(self.decide(self.budi, pk).status_code, 403)
        self.assertEqual(self.decide(self.rudi, pk, "reject").status_code, 400)         # a reason is needed
        self.as_(self.citra)
        self.assertEqual(self.client.post(f"{MINE}{pk}/cancel/").status_code, 404)
        self.as_(self.budi)
        self.assertEqual(self.client.post(f"{MINE}{pk}/cancel/").data["leave"]["status"], "cancelled")
        pk = self.approved()                                                            # the date is free again
        self.as_(self.budi)
        self.assertEqual(self.client.post(f"{MINE}{pk}/cancel/").status_code, 400)

    def test_hr_sees_counts_and_decides(self):
        pk = self.half(self.citra).data["leave"]["id"]                                  # no atasan: HR
        self.as_("hr")
        data = self.client.get(HR).data
        self.assertEqual((data["counts"]["pending"], [r["half"] for r in data["requests"]]), (1, ["am"]))
        self.assertEqual(self.client.get("/api/hr/summary/").data["leave"]["pending"], 1)
        self.assertEqual(self.client.get(HR, {"q": "budi"}).data["requests"], [])
        self.assertEqual(self.decide("hr", pk, "reject", "Sedang cor").data["leave"]["status"], "rejected")
        self.assertIsNone(AttendanceDay.objects.filter(employee=self.citra, date=THU).first())

    def test_another_company_cannot_touch_it(self):
        from apps.authentication.models import CustomUser
        from apps.organizations.models import Organization, OrganizationMembership
        pk = self.half(self.budi).data["leave"]["id"]
        other = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="Lain")
        OrganizationMembership.objects.create(organization=Organization.objects.create(name="PT Lain"), user=other, role="hr")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.post(f"{HR}{pk}/decide/", {"action": "approve"}, format="json").status_code, 404)
        self.assertEqual(self.client.get(HR, {"status": "all"}).data["requests"], [])

    # ── the money ──
    def test_payroll_counts_it_and_still_asks_about_lembur(self):
        self.approved()
        self.assertEqual(self.numbers()["unpaid_days"], 1)                              # never came: the whole day
        self.tap(13, 19)
        self.assertEqual(self.numbers(), {"unpaid_days": 0.5, "late_minutes": 0, "overtime_open_days": 1})

    def test_paid_half_is_not_cut_but_the_missed_half_is(self):
        self.approved(kind="annual", part="pm")
        self.assertEqual(self.numbers()["unpaid_days"], 0.5)                            # ½ cuti, ½ not there
        self.tap(8, 12)
        self.assertEqual(self.numbers(), {"unpaid_days": 0, "late_minutes": 0, "overtime_open_days": 0})

    def test_a_locked_day_is_never_changed(self):
        pk = self.half(self.budi).data["leave"]["id"]
        AttendanceDay.objects.create(organization=self.org, employee=self.budi, date=THU, is_locked=True)
        self.assertIn("dikunci", self.decide(self.rudi, pk).data["message"])
        AttendanceDay.objects.filter(employee=self.budi, date=THU).update(is_locked=False)
        self.assertEqual(self.decide(self.rudi, pk).status_code, 200)
        AttendanceDay.objects.filter(employee=self.budi, date=THU).update(is_locked=True)
        self.assertEqual(self.decide("hr", pk, "cancel").status_code, 400)
        self.assertEqual(self.day().half_day_leave, "unpaid")

    # ── beside HR's own tools ──
    def test_hr_resets_the_day_and_the_approved_half_stays(self):
        pk = self.approved()
        day = self.tap(13, 19)
        self.as_("hr")
        url = f"/api/hr/attendance/days/{day.pk}/decide/"
        r = self.client.post(url, {"action": "approve", "overtime_minutes": 0}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.client.post(url, {"action": "reset"}, format="json").status_code, 200)
        day.refresh_from_db()
        self.assertEqual((day.decision, day.half_day_leave), ("", "unpaid"))
        self.assertEqual(HalfDayRequest.objects.get(pk=pk).status, "approved")

    def test_hr_cancels_it_in_the_half_day_list(self):
        pk = self.approved()
        self.as_("hr")
        row = self.client.get(f"{HR}half-day/", {"year": 2026}).data["rows"][0]
        self.assertEqual((row["decided_by"], row["phone"], row["reason"]), ("Rudi Mandor", True, "Antar orang tua"))
        self.assertEqual(self.client.post(f"{HR}half-day/{row['id']}/cancel/").status_code, 200)
        self.assertEqual((self.day().half_day_leave, HalfDayRequest.objects.get(pk=pk).status), ("", "cancelled"))

    def test_hr_form_waits_for_the_request(self):
        self.half(self.budi)
        self.as_("hr")
        r = self.client.post(f"{HR}half-day/", {"employee": str(self.budi.pk), "date": "2026-10-29", "kind": "unpaid",
                                                "reason": "UL"}, format="json")
        self.assertIn("menunggu persetujuan", r.data["message"])

    def test_the_day_panel_replaces_it(self):
        pk = self.approved()
        self.tap(13, 17)
        from apps.attendance import day_resolve as R
        from django.db import transaction
        v = {"choice": R.LEAVE, "leave_kind": R.UNPAID, "leave_length": R.HALF, "reason": "UL", "overtime": None}
        with transaction.atomic():
            R.apply(self.org, self.hr, self.budi, THU, v)                               # the same ½ day: kept
        self.assertEqual((HalfDayRequest.objects.get(pk=pk).status, self.day().decision), ("approved", "approved"))
        with transaction.atomic():
            R.apply(self.org, self.hr, self.budi, THU, {"choice": R.RULE, "reason": "", "overtime": None})
        self.assertEqual((HalfDayRequest.objects.get(pk=pk).status, self.day().half_day_leave), ("cancelled", ""))

    def test_deleting_an_import_keeps_the_approved_half(self):
        self.approved()
        self.tap(13, 17)
        delete_import(self.org, plan_delete(self.org, THU, THU), self.hr, "salah file")
        self.assertEqual((self.day().half_day_leave, self.day().events.count()), ("unpaid", 0))

    def test_a_day_hr_changed_shows_on_the_phone(self):
        self.approved()
        AttendanceDay.objects.filter(employee=self.budi, date=THU).update(half_day_leave="", decision="rejected")
        self.as_(self.budi)
        self.assertEqual(self.client.get(MINE).data["requests"][0]["status_label"], "Diubah HR")


for _name in [n for n in dir(base.LeaveApiTests) if n.startswith("test_")]:
    setattr(HalfRequestTests, _name, None)
