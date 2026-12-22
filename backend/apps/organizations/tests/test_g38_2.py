"""
G38-2 (22 Des 2026) — Staf HR (tanpa uang) works Perlu Tinjau, Catatan HR, Kejadian, Lembur and the Log: minutes and
days, never rupiah (organizations/money.py takes it out of every answer), and never about themselves.
Made-up company from test_payrun (PT Beton Bintan): Andi B-1 (Rp 4.000.000, 30 minutes late on 6 Okt = Rp 12.500),
Budi B-2 (Rp 3.000.000 = Rp 100.000 a day, absent 7 and 8 Okt), Citra B-3 (daily Rp 150.000) — and Citra is the
Staf HR here, so her own days are hers to keep her hands off.
"""
import json
import re
from datetime import date

from django.test import SimpleTestCase
from openpyxl import load_workbook

from apps.attendance.models import AttendanceDay
from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.organizations.models import OrganizationMembership
from apps.organizations.money import money_key, strip_money, strip_text
from apps.organizations.permissions import OWN
from apps.attendance.tests import test_g28_4 as notes

HR = "/api/hr/"
# every rupiah figure of the made-up company (wages, day rates, the late fine, overtime and meal rates)
NUMBERS = ["4000000", "4.000.000", "3000000", "3.000.000", "150000", "150.000", "133333", "133.333", "100000",
           "100.000", "12500", "12.500", "120000", "120.000", "15000", "15.000", "50000", "50.000"]


def leaks(body):
    """What in this answer is money: "Rp", a money key, or one of the company's rupiah figures."""
    found = ["Rp"] if "Rp" in body else []
    found += [n for n in NUMBERS if re.search(rf"(?<![0-9A-Za-z.]){re.escape(n)}(?![0-9A-Za-z])", body)]
    try:
        data = json.loads(body)
    except ValueError:
        return found

    def keys(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if money_key(k):
                    found.append(f"key {k}")
                keys(v)
        elif isinstance(x, list):
            for v in x:
                keys(v)
    keys(data)
    return found


class StripTests(SimpleTestCase):
    def test_text_and_keys(self):
        self.assertEqual(strip_text("Ada tap hilang (potong 1 hari, Rp 150.000). Ada cuti?"),
                         "Ada tap hilang (potong 1 hari). Ada cuti?")
        self.assertEqual(strip_text("denda Rp 500/menit setelah 5 menit"), "denda setelah 5 menit")
        self.assertEqual(strip_text("Tersimpan: Hadir · -Rp 75.000"), "Tersimpan: Hadir")
        self.assertEqual(strip_text("3 kali · 24 menit"), "3 kali · 24 menit")
        self.assertEqual(strip_money({"rupiah": 12500, "minutes": 24, "people": [{"money": ["Rp 1"], "name": "Andi"}],
                                      "rules": {"late_fine_per_minute": "500", "late_tolerance_minutes": 5},
                                      "pay_as": "overtime", "overtime_pay": {"amount": "1"}, "pay": 3}),
                         {"minutes": 24, "people": [{"name": "Andi"}], "rules": {"late_tolerance_minutes": 5},
                          "pay_as": "overtime", "pay": 3})


class StaffWorkTests(notes.HrNotesApiTests):
    def setUp(self):
        super().setUp()
        self.staff_user = CustomUser.objects.create_user(email="citra@beton.id", password="pass12345!",
                                                         full_name="Citra Staf")
        OrganizationMembership.objects.create(organization=self.org, user=self.staff_user, role="staff",
                                              employee=self.citra)
        self.late = AttendanceDay.objects.get(employee=self.andi, date=date(2026, 10, 6))
        self.mine = AttendanceDay.objects.get(employee=self.citra, date=date(2026, 10, 6))

    def as_staff(self):
        self.client.force_authenticate(self.staff_user)

    def as_hr(self):
        self.client.force_authenticate(self.hr)

    def body(self, r):
        if "spreadsheetml" in r.get("Content-Type", ""):
            ws = load_workbook(__import__("io").BytesIO(r.content))
            return " ".join(str(c.value) for sh in ws.worksheets for row in sh.iter_rows() for c in row if c.value is not None)
        return r.content.decode("utf-8", "replace")

    GETS = ["attendance/checklist/?month=2026-10", "attendance/review/?days=31", "attendance/review/period/?month=2026-10",
            "attendance/review/period/?month=2026-10&state=decided", "attendance/note-decisions/?month=2026-10",
            "attendance/events/", "attendance/spl/?month=2026-10", "attendance/log/?month=2026-10",
            "overtime/?month=2026-10", "attendance/hr-notes/template/"]

    def test_hr_still_sees_the_money(self):                                   # so the search below means something
        self.as_hr()
        for url in ("overtime/?month=2026-10", "attendance/checklist/?month=2026-10", "attendance/log/?month=2026-10"):
            self.assertTrue(leaks(self.body(self.client.get(HR + url))), url)

    def test_no_money_in_anything_opened(self):
        self.as_staff()
        for url in self.GETS + [f"attendance/day-resolve/?employee={self.andi.pk}&date=2026-10-06",
                                f"attendance/days/{self.late.pk}/"]:
            r = self.client.get(HR + url)
            self.assertEqual(r.status_code, 200, url)
            self.assertEqual(leaks(self.body(r)), [], url)
        r = self.client.post(HR + "attendance/day-resolve/", {"employee": str(self.andi.pk), "date": "2026-10-06",
                                                               "choice": "forgive", "reason": "Belanja", "dry_run": True},
                             format="json")
        self.assertEqual((r.status_code, leaks(self.body(r))), (200, []))
        p = self.upload(self.filled(self.ROWS))                                          # Catatan HR, preview
        self.assertEqual(leaks(json.dumps(p)), [])
        self.assertTrue(p["rows"][0]["ok"])

    def test_works_the_days_but_never_her_own(self):
        self.as_staff()
        self.assertFalse(self.client.get(f"{HR}attendance/days/{self.late.pk}/").data["day"]["read_only"])
        self.assertTrue(self.client.get(f"{HR}attendance/days/{self.mine.pk}/").data["day"]["read_only"])
        r = self.client.post(f"{HR}attendance/days/{self.mine.pk}/decide/", {"action": "approve"}, format="json")
        self.assertEqual((r.status_code, r.data["message"]), (403, OWN))
        r = self.client.post(HR + "attendance/day-resolve/", {"employee": str(self.citra.pk), "date": "2026-10-06",
                                                               "choice": "forgive", "reason": "x"}, format="json")
        self.assertEqual(r.status_code, 403)
        r = self.client.post(HR + "attendance/review/bulk/", {"action": "approve", "note": "",
                                                               "ids": [str(self.late.pk), str(self.mine.pk)]}, format="json")
        self.assertEqual((r.status_code, r.data["decided"], r.data["own_skipped"]), (200, 1, 1))
        self.assertEqual(AttendanceDay.objects.get(pk=self.mine.pk).decision, "")
        self.assertEqual(self.client.post(HR + "attendance/review/undo/", {"batch": r.data["batch"]},
                                          format="json").status_code, 200)               # her own batch: yes
        self.as_hr()
        b = self.client.post(HR + "attendance/review/bulk/", {"action": "approve", "note": "", "ids": [str(self.late.pk)]},
                             format="json").data["batch"]
        self.as_staff()
        r = self.client.post(HR + "attendance/review/undo/", {"batch": b}, format="json")
        self.assertEqual(r.status_code, 403)                                             # HR's batch: no
        r = self.client.post(HR + "attendance/checklist/dismiss/", {"employee": str(self.citra.pk)}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_kejadian_spl_and_notes_not_about_herself(self):
        self.as_staff()
        ev = {"start": "2026-10-27", "end": "2026-10-27", "kind": "gangguan", "reason": "Mati lampu", "everyone": False,
              "employee_ids": [str(self.citra.pk)]}
        self.assertEqual(self.client.post(HR + "attendance/events/", ev, format="json").status_code, 403)
        ev["employee_ids"] = [str(self.andi.pk)]
        self.assertEqual(self.client.post(HR + "attendance/events/", ev, format="json").status_code, 201)
        spl = {"start_date": "2026-10-27", "work": "Cor lantai", "employee_ids": [str(self.citra.pk), str(self.andi.pk)]}
        self.assertEqual(self.client.post(HR + "attendance/spl/", spl, format="json").status_code, 403)
        spl["employee_ids"] = [str(self.andi.pk)]
        self.assertEqual(self.client.post(HR + "attendance/spl/", spl, format="json").status_code, 201)
        rows = self.ROWS[:1] + [["06-10-2026", "B-3", None, "Tugas luar", None, None, None, "Antar dokumen"]]
        p = self.upload(self.filled(rows))
        self.assertEqual([(x["ok"], x["message"]) for x in p["rows"]], [(True, None), (False, OWN)])
        self.assertTrue(AuditEntry.objects.filter(actor=self.staff_user, action="attendance.event_create").exists())


for _name in [n for n in dir(notes.HrNotesApiTests) if n.startswith("test_")]:
    if _name not in StaffWorkTests.__dict__:
        setattr(StaffWorkTests, _name, None)
