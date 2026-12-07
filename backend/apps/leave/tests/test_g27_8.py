"""
G27-8 (7 Des 2026): HR records a ½ hari cuti tahunan / ½ hari izin tanpa upah in Cuti & Izin, without importing the
customer's Excel notes (Prayuda's "Cuti 1/2 hari antar orang tua", 27 Okt). It writes AttendanceDay.half_day_leave,
which payroll (G17-4) and the cuti balance (G23-3) already count. Made-up people (test_leave_api's PT Tol Bersih:
today Wed 28 Okt 2026, shift Mon-Sat; Budi entitled to 12 days, Citra not yet).
"""
from datetime import date, datetime

from django.test import SimpleTestCase

from apps.attendance.models import AttendanceDay, ClockEvent
from apps.core.models import AuditEntry
from apps.leave import half_day as H
from apps.leave.services import annual_balance
from apps.leave.tests import test_leave_api as base

URL = "/api/hr/leave/half-day/"


def ok(**over):
    args = dict(kind=H.PAID, d=date(2026, 10, 27), today=date(2026, 10, 28), joined=date(2025, 1, 6), left_on=None,
                working=True, full_leave="", half_already=False, locked=False, overtime_open=False, annual_left=12,
                entitled=12, reason="Antar orang tua")
    args.update(over)
    return H.problem(**args)


class RuleTests(SimpleTestCase):
    def test_what_is_refused(self):
        self.assertIsNone(ok())
        self.assertIsNone(ok(kind=H.UNPAID, entitled=0, annual_left=0))           # unpaid needs no cuti
        self.assertIn("Pilih", ok(kind="full"))
        self.assertIn("alasan", ok(reason=" a "))
        self.assertIn("masa kerja", ok(d=date(2024, 12, 1)))
        self.assertIn("masa kerja", ok(left_on=date(2026, 10, 20)))
        self.assertIn("60 hari", ok(d=date(2027, 1, 30)))
        self.assertIn("bukan hari kerja", ok(working=False))
        self.assertIn("Sudah ada cuti tahunan", ok(full_leave="cuti tahunan"))
        self.assertIn("Batalkan dulu", ok(half_already=True))
        self.assertIn("dikunci", ok(locked=True))
        self.assertIn("lembur yang belum diputuskan", ok(overtime_open=True))
        self.assertIn("Belum berhak", ok(entitled=0, annual_left=0))
        self.assertIn("Sisa cuti tahunan 0 hari", ok(annual_left=0))


class HalfDayApiTests(base.LeaveApiTests):
    def post(self, emp, d="2026-10-27", kind="paid", reason="Antar orang tua"):
        self.as_("hr")
        return self.client.post(URL, {"employee": str(emp.pk), "date": d, "kind": kind, "reason": reason}, format="json")

    def test_paid_half_day_takes_half_a_day_of_cuti(self):
        r = self.post(self.budi)
        self.assertEqual(r.status_code, 201, r.data)
        day = AttendanceDay.objects.get(employee=self.budi, date=date(2026, 10, 27))
        self.assertEqual((day.decision, day.waive_late, day.half_day_leave), ("approved", True, "paid"))
        self.assertEqual(r.data["annual_left"], 11.5)
        self.assertIn("Sisa cuti tahunan 11,5 hari", r.data["message"])
        self.assertTrue(AuditEntry.objects.filter(action="leave.half_day").exists())
        rows = self.client.get(URL, {"year": 2026}).data["rows"]
        self.assertEqual([(x["date"], x["kind"], x["reason"]) for x in rows], [("2026-10-27", "paid", "Antar orang tua")])
        self.assertIn("Batalkan dulu", self.post(self.budi).data["message"])               # one ½ day per date

    def test_unpaid_without_cuti_and_paid_refused(self):
        self.assertIn("Belum berhak", self.post(self.citra).data["message"])
        r = self.post(self.citra, kind="unpaid")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(AttendanceDay.objects.get(employee=self.citra, date=date(2026, 10, 27)).half_day_leave, "unpaid")

    def test_not_on_a_day_off_or_inside_a_full_leave(self):
        self.assertIn("bukan hari kerja", self.post(self.budi, d="2026-11-01").data["message"])   # Sunday
        self.assertEqual(self.ask(self.budi).status_code, 201)                                    # cuti 2-7 Nov
        self.assertIn("Sudah ada", self.post(self.budi, d="2026-11-03").data["message"])

    def test_undecided_lembur_is_never_dropped(self):
        d = date(2026, 10, 26)
        day = AttendanceDay.objects.create(organization=self.org, employee=self.budi, date=d,
                                           shift=self.budi.default_shift)
        for kind, h in (("in", 8), ("out", 20)):
            at = datetime(2026, 10, 26, h, tzinfo=base.WIB)
            ClockEvent.objects.create(organization=self.org, day=day, employee=self.budi, kind=kind,
                                      source="fingerprint", occurred_at=at, received_at=at)
        self.assertIn("lembur yang belum diputuskan", self.post(self.budi, d="2026-10-26").data["message"])

    def test_cancel_puts_the_day_back(self):
        self.post(self.budi)
        day = AttendanceDay.objects.get(employee=self.budi, date=date(2026, 10, 27))
        r = self.client.post(f"{URL}{day.pk}/cancel/")
        self.assertEqual(r.status_code, 200, r.data)
        day.refresh_from_db()
        self.assertEqual((day.decision, day.waive_late, day.half_day_leave), ("", False, ""))
        self.assertEqual(annual_balance(self.budi, date(2026, 10, 28))["left"], 12)
        self.assertEqual(self.client.post(f"{URL}{day.pk}/cancel/").status_code, 404)         # nothing to cancel

    def test_other_companies_cannot_touch_it(self):
        self.post(self.budi)
        day = AttendanceDay.objects.get(employee=self.budi, date=date(2026, 10, 27))
        from apps.authentication.models import CustomUser
        from apps.organizations.models import Organization, OrganizationMembership
        other = Organization.objects.create(name="PT Lain")
        u = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="Lain")
        OrganizationMembership.objects.create(organization=other, user=u, role="hr")
        self.client.force_authenticate(u)
        self.assertEqual(self.client.post(f"{URL}{day.pk}/cancel/").status_code, 404)
        r = self.client.post(URL, {"employee": str(self.budi.pk), "date": "2026-10-24", "kind": "unpaid",
                                   "reason": "Coba"}, format="json")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get(URL).data["rows"], [])


for _name in [n for n in dir(base.LeaveApiTests) if n.startswith("test_")]:
    setattr(HalfDayApiTests, _name, None)
