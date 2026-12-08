"""
G28-3 (8 Des 2026): "Potong sesuai aturan" — the third button beside Maafkan and Tugas luar in Siap gajian?.
HR checked the days and the fines stand: the rupiah never changes, the lembur is never touched, the row closes.
Made-up people (test_payrun's PT Beton Bintan: period 26 Sep - 25 Okt, today 26 Okt; Andi 08:30 on 6 Okt =
25 min x Rp 500, Andi 3 Okt 17:00 -> 21:36 approved with 276 min lembur).
"""
from datetime import date

from apps.attendance import day_resolve as R
from apps.attendance.models import AttendanceDay
from apps.core.models import AuditEntry
from apps.payroll.tests import test_payrun as base

BULK, UNDO, CHECK = "/api/hr/attendance/review/bulk/", "/api/hr/attendance/review/undo/", "/api/hr/attendance/checklist/"
RESOLVE = "/api/hr/attendance/day-resolve/"
LATE, OT = date(2026, 10, 6), date(2026, 10, 3)


class PotongSesuaiAturanTests(base.PayRunTests):
    def day(self, d, emp=None):
        return AttendanceDay.objects.get(employee=emp or self.andi, date=d)

    def bulk(self, action, *days, status=200, note=""):
        r = self.client.post(BULK, {"action": action, "ids": [str(x.pk) for x in days], "note": note,
                                    "waive_late": False}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def money(self):
        """What payroll counts per day for Andi: rupiah, lembur paid / open, meals."""
        return {d: (v["rupiah"], v["overtime_paid"], v["overtime_open"], v["meals"])
                for d, v in R.period_effects(self.org, self.andi, date(2026, 9, 26), date(2026, 10, 25)).items()}

    def check(self):
        c = self.client.get(CHECK, {"month": "2026-10"}).data
        andi = next(p for p in c["late"]["people"] if p["employee"]["id"] == str(self.andi.id))
        return c, next(x for x in andi["days"] if x["date"] == LATE.isoformat())

    def state(self, d):
        x = self.day(d)
        return x.decision, x.waive_late, x.late_confirmed, x.overtime_approved_minutes

    def test_the_fine_stays_and_the_row_closes(self):
        before = self.money()
        c, row = self.check()
        self.assertEqual((row["confirmed"], row["forgiven"], row["rupiah"], c["late"]["open"]), (False, False, 12500, 1))
        r = self.bulk("confirm", self.day(LATE), note="sesuai buku")
        self.assertEqual((r["decided"], r["skipped"]), (1, 0))
        self.assertEqual(self.state(LATE), ("approved", False, True, None))
        self.assertEqual(self.money(), before)                                     # not one rupiah moves
        c, row = self.check()
        self.assertEqual((row["confirmed"], row["forgiven"], row["rupiah"]), (True, False, 12500))
        self.assertEqual((c["late"]["open"], c["late"]["count"], c["late"]["rupiah"]), (0, 1, 12500))
        self.assertTrue(AuditEntry.objects.filter(action="attendance.confirm_fine", data__batch=r["batch"]).exists())
        self.assertEqual(self.client.post(UNDO, {"batch": r["batch"]}, format="json").data["undone"], 1)
        self.assertEqual(self.state(LATE), ("", False, False, None))
        self.assertEqual(self.check()[0]["late"]["open"], 1)

    def test_lembur_is_never_touched(self):
        before = self.money()
        self.bulk("confirm", self.day(OT))                                          # decided, 276 min paid
        self.assertEqual(self.state(OT), ("approved", False, True, 276))
        self.assertEqual(self.money(), before)
        AttendanceDay.objects.filter(pk=self.day(OT).pk).update(decision="", overtime_approved_minutes=None,
                                                                 late_confirmed=False)
        waiting = self.money()
        self.assertEqual(self.bulk("confirm", self.day(OT))["decided"], 1)          # lembur still open
        self.assertEqual(self.state(OT), ("", False, True, None))                   # ... and it keeps waiting
        self.assertEqual(self.money(), waiting)
        self.assertEqual(self.client.get(CHECK, {"month": "2026-10"}).data["overtime"]["open_days"], 1)
        self.assertNotEqual(waiting, before)                                        # (the test changed something real)

    def test_what_it_skips(self):
        self.bulk("confirm", self.day(LATE))
        r = self.bulk("confirm", self.day(LATE))
        self.assertEqual((r["decided"], r["skipped_list"][0]["message"]), (0, "sudah dicek: dipotong sesuai aturan"))
        self.bulk("forgive", self.day(LATE))                                         # Maafkan afterwards: forgiven wins
        self.assertEqual(self.state(LATE), ("approved", True, False, None))
        self.assertTrue(self.check()[1]["forgiven"])
        r = self.bulk("confirm", self.day(LATE))
        self.assertEqual((r["decided"], r["skipped"]), (0, 1))                       # forgiven: urungkan first
        self.bulk("reset", self.day(LATE))
        self.assertEqual(self.state(LATE), ("", False, False, None))
        AttendanceDay.objects.filter(pk=self.day(LATE).pk).update(decision="rejected")
        self.assertEqual(self.bulk("confirm", self.day(LATE))["skipped"], 1)
        r = self.client.post(BULK, {"action": "confirm", "month": "2026-10"}, format="json")   # never a whole filter
        self.assertEqual(r.status_code, 400)

    def test_the_day_box_says_the_same(self):
        body = {"employee": str(self.andi.id), "date": LATE.isoformat(), "reason": ""}
        self.assertEqual(self.client.post(RESOLVE, {**body, "choice": R.RULE}, format="json").status_code, 200)
        self.assertEqual(self.state(LATE)[:3], ("approved", False, True))           # "sesuai aturan" = checked
        self.client.post(RESOLVE, {**body, "choice": R.FORGIVE, "reason": "Izin atasan"}, format="json")
        self.assertEqual(self.state(LATE)[:3], ("approved", True, False))


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(PotongSesuaiAturanTests, _name, None)
