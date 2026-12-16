"""
G28-4 (8 Des 2026): Catatan HR — SeeGaji's own template, one row per exception, each row a "Apa yang terjadi hari
ini?" answer. Made-up people (test_payrun's PT Beton Bintan: Andi B-1 late 6 Okt = Rp 12.500, Budi B-2 absent 7
and 8 Okt = Rp 100.000 a day).
"""
import io
from datetime import date, time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.attendance import day_resolve as R
from apps.attendance import hr_notes_template as T
from apps.attendance.models import AttendanceDay, AttendanceExemption
from apps.core.models import AuditEntry
from apps.leave.models import LeaveRequest
from apps.payroll.tests import test_payrun as base

TEMPLATE = "/api/hr/attendance/hr-notes/template/"
IMPORT = "/api/hr/attendance/hr-notes/import/"
HEAD = ["Tanggal", "No. Karyawan", "Nama", "Apa yang terjadi", "Jam masuk", "Jam pulang", "Lembur", "Alasan"]


class ReadingTests(SimpleTestCase):
    def test_rows_read_in_hr_words(self):
        rows = [HEAD, ["Petunjuk: DD-MM-YYYY", "pilih", "", "pilih", "", "", "", ""],
                ["04-11-2026", "DK03", "Feny", "Ada alasan, jangan dipotong", None, None, "", "Belanja alat genset"],
                [date(2026, 11, 2), "DK20", "", "sakit, TANPA surat dokter", None, None, None, "Sakit"],
                ["27/10/2026", "DK12", "", "Cuti tahunan 1/2 hari", None, None, None, "Antar orang tua"],
                ["05-11-2026", "DK04", "", "Kerja biasa, jam mesin salah (isi jam)", None, 17 / 24, "Tidak dibayar", "Lupa"],
                [None, None, "=formula", None, None, None, None, None]]                      # an empty row: skipped
        items = T.parse_rows(rows)
        self.assertEqual([it["row"] for it in items], [3, 4, 5, 6])
        self.assertEqual([it["error"] for it in items], [None] * 4)
        self.assertEqual((items[0]["choice"], items[0]["date"]), (R.FORGIVE, date(2026, 11, 4)))
        self.assertEqual((items[1]["choice"], items[1]["leave_kind"], items[1]["mc"]), (R.LEAVE, R.SICK, R.MC_NONE))
        self.assertEqual((items[2]["leave_kind"], items[2]["leave_length"]), (R.ANNUAL, R.HALF))
        self.assertEqual((items[3]["clock_out"], items[3]["overtime"]), (time(17, 0), 0))
        self.assertIsNone(items[0]["overtime"])                                            # empty = as the taps show

    def test_ul_is_understood_in_every_spelling(self):                                  # G33-2
        full = ["Izin tanpa upah (UL) 1 hari", "Izin tanpa upah 1 hari", "UL", "ul 1 hari", "1 hari UL"]
        half = ["Izin tanpa upah (UL) ½ hari", "Izin tanpa upah ½ hari", "UL 1/2 hari", "½ hari UL", "UL setengah hari"]
        rows = [HEAD] + [[f"{n:02d}-11-2026", "DK28", "", w, None, None, None, "UL"] for n, w in enumerate(full + half, 1)]
        items = T.parse_rows(rows)
        self.assertEqual([(it["error"], it["choice"], it["leave_kind"], it["leave_length"]) for it in items],
                         [(None, R.LEAVE, R.UNPAID, R.FULL)] * 5 + [(None, R.LEAVE, R.UNPAID, R.HALF)] * 5)
        self.assertEqual({it["label"] for it in items}, {full[0], half[0]})                  # shown as the dropdown says

    def test_what_is_wrong_with_a_row(self):
        rows = [HEAD, ["31-02-2026", "DK03", "", "Tugas luar", None, None, None, "x"],
                ["04-11-2026", "", "", "Tugas luar", None, None, None, "x"],
                ["04-11-2026", "DK03", "", "Libur bersama", None, None, None, "x"],
                ["04-11-2026", "DK03", "", "Tugas luar", "25:00", None, None, "x"],
                ["09-11-2026", "DK03", "", "Tugas luar", None, None, None, "Belanja"],
                ["09-11-2026", "dk03", "", "Izin tanpa upah 1 hari", None, None, None, "UL"]]
        e = [it["error"] or "" for it in T.parse_rows(rows)]
        self.assertIn("Tanggal", e[0])
        self.assertIn("No. Karyawan kosong", e[1])
        self.assertIn("tidak ada di daftar", e[2])
        self.assertIn("Jam tidak dikenal", e[3])
        self.assertIn("baris 7", e[4])                       # the same person and day twice: both refused
        self.assertIn("baris 6", e[5])

    def test_no_title_row(self):
        with self.assertRaises(T.FileError):
            T.parse_rows([["Nama", "Gaji"], ["Feny", 1]])


class HrNotesApiTests(base.PayRunTests):
    def filled(self, rows):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(self.client.get(TEMPLATE).content))
        ws = wb[T.SHEET]
        for r, row in enumerate(rows, start=3):
            for c, v in enumerate(row, start=1):
                if c != 3:                                   # leave the Nama formula alone
                    ws.cell(row=r, column=c, value=v)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def upload(self, data, commit=False, checksum=None, status=200, name="catatan.xlsx"):
        body = {"file": SimpleUploadedFile(name, data), "commit": "1" if commit else "0"}
        if checksum:
            body["checksum"] = checksum
        r = self.client.post(IMPORT, body, format="multipart")
        self.assertEqual(r.status_code, status, getattr(r, "data", None))
        return r.data

    ROWS = [
        ["06-10-2026", "B-1", None, "Ada alasan, jangan dipotong", None, None, None, "Belanja alat"],
        ["07-10-2026", "B-2", None, "Tugas luar", None, None, None, "Antar dokumen"],
        ["08-10-2026", "B-2", None, "Sakit, tanpa surat dokter", None, None, None, "Sakit"],
        ["09-10-2026", "X-9", None, "Tugas luar", None, None, None, "Belanja"],
    ]

    def test_the_template(self):
        from openpyxl import load_workbook
        r = self.client.get(TEMPLATE)
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Catatan HR", "Petunjuk", "Karyawan", "Pilihan"])
        self.assertEqual([c.value for c in wb["Catatan HR"][1]], HEAD)
        self.assertEqual([r[0] for r in wb["Karyawan"].iter_rows(min_row=2, values_only=True)], ["B-1", "B-2", "B-3", "B-4"])
        self.assertEqual(len(wb["Catatan HR"].data_validations.dataValidation), 3)

    def test_preview_then_save(self):
        data = self.filled(self.ROWS)
        p = self.upload(data)
        self.assertEqual((p["saved"], p["counts"]), (False, {"rows": 4, "saved": 3, "refused": 1, "people": 2}))
        rows = {r["row"]: r for r in p["rows"]}
        self.assertEqual((rows[3]["before"], rows[3]["after"]), ("-12500", "0"))
        self.assertEqual((rows[4]["before"], rows[4]["after"]), ("-100000", "0"))
        self.assertEqual(rows[5]["after"], "-100000")                         # sick without a letter: still unpaid
        self.assertIn("X-9", rows[6]["message"])
        self.assertEqual((p["total_before"], p["total_after"], p["delta"]), ("-212500", "-100000", "112500"))
        self.assertFalse(AttendanceExemption.objects.exists())                   # a preview saves nothing
        self.assertFalse(LeaveRequest.objects.filter(kind="sick").exists())
        self.assertFalse(AuditEntry.objects.filter(action="attendance.resolve").exists())

        self.upload(data, commit=True, checksum="0" * 64, status=400)            # not the previewed file
        s = self.upload(data, commit=True, checksum=p["checksum"])
        self.assertEqual((s["saved"], s["counts"]["saved"], s["delta"]), (True, 3, "112500"))
        self.assertEqual(AttendanceExemption.objects.get(employee=self.budi).reason, "Tugas luar: Antar dokumen")
        self.assertEqual(LeaveRequest.objects.get(employee=self.budi, kind="sick").mc, "none")
        self.assertTrue(AttendanceDay.objects.get(employee=self.andi, date=date(2026, 10, 6)).waive_late)
        self.assertEqual(AuditEntry.objects.filter(action="attendance.resolve").count(), 3)
        self.assertTrue(AuditEntry.objects.filter(action="attendance.hr_notes_import").exists())

        again = self.upload(self.filled([["07-10-2026", "B-2", None, "Izin tanpa upah 1 hari", None, None, None, "UL"]]))
        self.assertEqual((again["rows"][0]["before"], again["rows"][0]["after"]), ("0", "-100000"))     # replaces

    def test_rows_the_box_refuses(self):
        run = self.make_run()
        self.client.post(f"{base.RUNS}{run['id']}/lock/", {"action": "lock"}, format="json")
        p = self.upload(self.filled(self.ROWS[:1]))
        self.assertEqual(p["counts"]["refused"], 1)
        self.assertIn("dikunci", p["rows"][0]["message"])

    def test_files_it_cannot_read(self):
        self.assertIn("judul", self.upload(b"Nama,Gaji\nFeny,1\n", status=400, name="catatan.csv")["message"])
        self.assertIn("Tidak ada baris", self.upload(self.filled([]), status=400)["message"])


for _name in [n for n in dir(base.PayRunTests) if n.startswith("test_")]:
    setattr(HrNotesApiTests, _name, None)
