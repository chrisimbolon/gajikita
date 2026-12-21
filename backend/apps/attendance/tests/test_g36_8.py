"""
G36-8 (21 Des 2026): Siap gajian?'s "Pengajuan dari HP karyawan" also lists tugas luar asked from the phone, with its
days inside the period. Made-up company of test_g25_3 (PT Beton Bintan, period 26 Sep - 25 Okt 2026, "today" 20 Okt;
Andi is the atasan of Budi and Eka).
"""
from datetime import date

from apps.attendance.checklist import build as checklist
from apps.attendance.models import AttendanceExemption
from apps.attendance.tests import test_g25_3 as base

DL = base.DL


class DutyInChecklistTests(base.TeamDLTests):
    def duty(self):
        return checklist(self.org, "2026-10")["duty"]

    def test_waiting_then_approved_counted_in_days(self):
        self.assertEqual(self.duty(), {"approved": 0, "waiting": 0, "approved_days": 0, "waiting_days": 0, "rows": []})
        self.assertEqual(self.ask(self.eka, "2026-10-19", "2026-10-20").status_code, 201)
        d = self.duty()
        self.assertEqual((d["approved"], d["waiting"], d["approved_days"], d["waiting_days"]), (0, 1, 0, 2))
        self.assertEqual((d["rows"][0]["employee"]["full_name"], d["rows"][0]["days"], d["rows"][0]["task"],
                          d["rows"][0]["atasan"]), ("Eka", 2, "Belanja alat TMS", ""))
        self.assertEqual(self.decide(self.req(self.eka)).status_code, 200)
        d = self.duty()
        self.assertEqual((d["approved"], d["waiting"], d["approved_days"], d["waiting_days"]), (1, 0, 2, 0))
        self.assertEqual((d["rows"][0]["status"], d["rows"][0]["atasan"]), ("approved", "Andi"))

    def test_only_the_days_inside_the_period_and_never_refused_ones(self):
        self.assertEqual(self.ask(self.budi, "2026-10-24", "2026-10-27").status_code, 201)     # 26-27 Okt: next period
        self.assertEqual(self.duty()["rows"][0]["days"], 2)
        self.assertEqual(self.duty()["waiting_days"], 2)
        self.decide(self.req(self.budi), "rejected", note="Tidak ada tugas")
        self.assertEqual(self.ask(self.eka, "2026-10-14").status_code, 201)
        self.as_(self.eka)
        self.client.post(f"{DL}{self.req(self.eka).pk}/withdraw/")
        self.assertEqual(self.duty()["rows"], [])                                              # refused / withdrawn
        AttendanceExemption.objects.create(organization=self.org, employee=self.budi, start=date(2026, 10, 15),
                                           end=date(2026, 10, 15), reason="Tugas luar: dicatat HR")
        self.assertEqual(self.duty()["rows"], [])                                              # HR's own: not a request


for _name in [n for n in dir(base.TeamDLTests) if n.startswith("test_")]:
    setattr(DutyInChecklistTests, _name, None)
