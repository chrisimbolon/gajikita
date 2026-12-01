"""
G25-3 (1 Des 2026): the atasan (SPV) records tugas luar (DL) for his crew on the phone. Each person gets a one-day
"tidak wajib absen" per date ("Tugas luar: <tugas>"), exactly as HR's "Tandai tugas luar": final, HR sees it in
Siap gajian? and can undo it. Made-up company, people and times (test_payrun's PT Beton Bintan: Andi is the atasan of
Budi and Eka; "today" is Tuesday 20 Oct 2026).
"""
from datetime import date, timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone as dj_timezone

from apps.attendance import supervisor as V
from apps.attendance.checklist import build as checklist
from apps.attendance.models import AttendanceDay, AttendanceExemption
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.employees.worker_login import enable_login
from apps.payroll.tests import test_payrun as base

TODAY = date(2026, 10, 20)
HOME = "/api/worker/overtime/"
DL = "/api/worker/overtime/dl/"
UNDO = "/api/hr/attendance/review/undo/"


class DLRuleTests(SimpleTestCase):
    def test_dates(self):
        self.assertIsNone(V.dl_dates_problem(TODAY, TODAY, TODAY))
        self.assertIsNone(V.dl_dates_problem(TODAY - timedelta(days=7), TODAY, TODAY))
        self.assertIn("7 hari", V.dl_dates_problem(TODAY - timedelta(days=8), TODAY, TODAY))
        self.assertIn("sebelum", V.dl_dates_problem(TODAY, TODAY - timedelta(days=1), TODAY))
        self.assertIn("14 hari", V.dl_dates_problem(TODAY, TODAY + timedelta(days=14), TODAY))
        self.assertIn("31 hari", V.dl_dates_problem(TODAY + timedelta(days=32), TODAY + timedelta(days=32), TODAY))

    def test_people_and_task(self):
        crew = {"b", "e"}
        self.assertIsNone(V.dl_problem("a", ["e"], crew, "Belanja alat TMS"))
        self.assertIn("minimal satu", V.dl_problem("a", [], crew, "x"))
        self.assertIn("sendiri", V.dl_problem("a", ["a"], crew, "x"))
        self.assertIn("bukan anggota", V.dl_problem("a", ["c"], crew, "x"))
        self.assertIn("dua kali", V.dl_problem("a", ["e", "e"], crew, "x"))
        self.assertIn("Tulis tugasnya", V.dl_problem("a", ["e"], crew, "  "))
        self.assertIn("terlalu panjang", V.dl_problem("a", ["e"], crew, "x" * (V.DL_REASON_MAX + 1)))
        self.assertIsNone(V.dl_problem("a", ["e"], crew, "x" * V.DL_REASON_MAX))


class TeamDLTests(base.PayRunTests):
    def setUp(self):
        super().setUp()
        real = dj_timezone.localdate
        patcher = mock.patch("django.utils.timezone.localdate",
                             side_effect=lambda value=None, timezone=None: TODAY if value is None else real(value, timezone))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.eka = Employee.objects.create(organization=self.org, employee_no="B-5", full_name="Eka",
                                           join_date=date(2024, 1, 1), default_shift=self.shift, base_rate="4000000")
        Employee.objects.filter(pk__in=[self.budi.pk, self.eka.pk]).update(mandor=self.andi)
        for e, phone in ((self.andi, "081200000001"), (self.budi, "081200000002"), (self.eka, "081200000005"),
                         (self.citra, "081200000003")):
            enable_login(e, phone)
            e.refresh_from_db()

    def as_(self, e):
        self.client.force_authenticate(e.user)

    def dl(self, people, start, end=None, reason="Belanja alat TMS", by=None):
        self.as_(by or self.andi)
        return self.client.post(DL, {"people": [str(p.pk) for p in people], "start_date": start,
                                     "end_date": end or start, "reason": reason}, format="json")

    def test_the_spv_records_a_dl_like_hrs_tugas_luar(self):
        r = self.dl([self.eka], "2026-10-19", "2026-10-20")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("2 hari (1 orang)", r.data["message"])
        xs = list(AttendanceExemption.objects.filter(employee=self.eka).order_by("start"))
        self.assertEqual([(x.start, x.end, x.reason, x.created_by_id) for x in xs],
                         [(date(2026, 10, 19), date(2026, 10, 19), "Tugas luar: Belanja alat TMS", self.andi.user_id),
                          (date(2026, 10, 20), date(2026, 10, 20), "Tugas luar: Belanja alat TMS", self.andi.user_id)])
        rows = r.data["team"]["dl"]
        self.assertEqual([(x["date"], x["reason"], x["can_cancel"]) for x in rows],
                         [("2026-10-20", "Belanja alat TMS", True), ("2026-10-19", "Belanja alat TMS", True)])
        entries = AuditEntry.objects.filter(organization=self.org, action="attendance.exemption_create")
        self.assertEqual(entries.count(), 2)
        self.assertEqual(len({e.data["batch"] for e in entries}), 1)
        dl = checklist(self.org, "2026-10")["dl"]
        self.assertEqual((dl["days"], dl["people"][0]["employee"]["full_name"], dl["people"][0]["items"][0]["atasan"]),
                         (2, "Eka", "Andi"))

    def test_the_rules(self):
        self.assertIn("sendiri", self.dl([self.andi], "2026-10-19").data["message"])
        self.assertIn("bukan anggota", self.dl([self.citra], "2026-10-19").data["message"])
        self.assertIn("7 hari", self.dl([self.eka], "2026-10-12").data["message"])
        self.assertIn("Tulis tugasnya", self.dl([self.eka], "2026-10-19", reason=" ").data["message"])
        self.assertEqual(self.dl([self.budi], "2026-10-19", by=self.eka).status_code, 403)       # not an atasan
        self.assertFalse(AttendanceExemption.objects.exists())

    def test_days_already_covered_are_skipped(self):
        AttendanceExemption.objects.create(organization=self.org, employee=self.eka, start=date(2026, 10, 19),
                                           end=date(2026, 10, 19), reason="Kerja di Lobam")
        r = self.dl([self.eka], "2026-10-18", "2026-10-19")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("1 hari dilewati", r.data["message"])
        self.assertEqual(AttendanceExemption.objects.filter(employee=self.eka).count(), 2)
        r = self.dl([self.eka], "2026-10-19")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Tidak ada yang dicatat", r.data["message"])

    def test_cancel_only_his_own_and_not_locked(self):
        self.dl([self.eka, self.budi], "2026-10-19")
        mine = AttendanceExemption.objects.get(employee=self.eka)
        hr = AttendanceExemption.objects.create(organization=self.org, employee=self.eka, start=date(2026, 10, 15),
                                                end=date(2026, 10, 15), reason="Tugas luar: dari HR", created_by=self.hr)
        self.as_(self.andi)
        self.assertEqual(self.client.post(f"{DL}{hr.pk}/cancel/", {}, format="json").status_code, 404)
        r = self.client.post(f"{DL}{mine.pk}/cancel/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(AttendanceExemption.objects.filter(pk=mine.pk).exists())
        self.assertTrue(AuditEntry.objects.filter(action="attendance.exemption_delete").exists())
        budi = AttendanceExemption.objects.get(employee=self.budi)
        day, _ = AttendanceDay.objects.get_or_create(organization=self.org, employee=self.budi, date=date(2026, 10, 19),
                                                    defaults={"shift": self.shift})
        AttendanceDay.objects.filter(pk=day.pk).update(is_locked=True)
        self.assertIn("dikunci", self.client.post(f"{DL}{budi.pk}/cancel/", {}, format="json").data["message"])
        self.assertIn("dikunci", self.dl([self.budi], "2026-10-19").data["message"])

    def test_hr_can_undo_the_whole_save(self):
        self.dl([self.eka, self.budi], "2026-10-19")
        batch = AuditEntry.objects.filter(action="attendance.exemption_create").first().data["batch"]
        self.client.force_authenticate(self.hr)
        r = self.client.post(UNDO, {"batch": batch}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(AttendanceExemption.objects.exists())

    def test_only_the_spv_who_recorded_it_can_cancel(self):
        self.dl([self.eka], "2026-10-19")
        x = AttendanceExemption.objects.get()
        self.as_(self.eka)                                    # not the one who recorded it
        self.assertEqual(self.client.post(f"{DL}{x.pk}/cancel/", {}, format="json").status_code, 404)
        self.assertEqual(self.client.get(HOME).data.get("team"), None)


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(TeamDLTests, _name, None)
