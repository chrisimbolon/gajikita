"""
G51 (31 Des 2026) — two more fingerprint reports: "Catatan Kehadiran Karyawan" (.xls, a card per person) and the
"Data Transaksi" list as a PDF. The layouts are the real ones; every name, ID and time below is made up.
"""
import io
from datetime import date, datetime
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.attendance import fingerprint
from apps.attendance.fingerprint import FileError, read_punches
from apps.attendance.models import ClockEvent
from apps.authentication.models import CustomUser
from apps.core.legacy_excel import OLE_SIGNATURE
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership

HEAD = "No. ID Nama Waktu Status Status baru Pengecualian Operasi NIK"
URL = "/api/hr/attendance/fingerprint/import/"


def dt(s):
    return datetime.fromisoformat(s)


def pdf(*pages, password=None):
    """A PDF with real text, one drawn string per line, like "Microsoft Print to PDF" makes."""
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, encrypt=password)
    for lines in pages:
        for i, line in enumerate(lines):
            c.drawString(40, 800 - 14 * i, line)
        c.rect(10, 10, 5, 5)
        c.showPage()
    c.save()
    return buf.getvalue()


GOOD = ["Data Transaksi", HEAD,
        "76 Zeta 03/11/2026 06:03 C/Masuk Lembur Masuk Lembur Bebas",
        "76 Zeta 03/11/2026 15:31 C/Masuk Lembur Keluar Lembur Bebas",
        "4010 M. Budi Andri 12/11/2026 23:59 C/Masuk Invalid"]


class PdfTests(SimpleTestCase):
    def read(self, *pages, **kw):
        return read_punches("NOV.pdf", pdf(*pages, **kw))

    def refused(self, *pages, **kw):
        with self.assertRaises(FileError) as e:
            self.read(*pages, **kw)
        return str(e.exception)

    def test_every_tap_with_id_name_and_day_first_date(self):
        punches, bad, label = self.read(GOOD, [HEAD, "11098 Ana'ya 01/12/2026 07:00 C/Masuk OK C-11 TRN 2025"])
        self.assertEqual((label, bad), ("Data Transaksi (PDF)", 0))
        self.assertEqual([(p.machine_id, p.name, p.at) for p in punches],
                         [("76", "Zeta", dt("2026-11-03 06:03")), ("76", "Zeta", dt("2026-11-03 15:31")),
                          ("4010", "M. Budi Andri", dt("2026-11-12 23:59")), ("11098", "Ana'ya", dt("2026-12-01 07:00"))])

    def test_a_tap_without_a_name_and_an_english_title(self):
        punches, _, _ = self.read(["AC-No. Name Time State", "0007 03/11/2026 06:03:59 C/In"])
        self.assertEqual([(p.machine_id, p.name, p.at) for p in punches], [("7", "", dt("2026-11-03 06:03"))])

    def test_a_line_that_is_not_clear_refuses_the_whole_file_and_is_shown(self):
        for line in ("76 Zeta 31/02/2026 06:03 C/Masuk",             # no such date
                     "76 Zeta 11/13/2026 06:03 C/Masuk",             # month first: never guessed
                     "76 Zeta 03/11/2026 25:10 C/Masuk",             # no such time
                     "76 Zeta 03/11/2026 C/Masuk",                   # the time is missing
                     "Panjang 03/11/2026 06:03 C/Masuk",             # a wrapped name: whose tap is it?
                     "76 Zeta 03/11/2026 06:03 77 Eko 03/11/2026 06:04"):    # two taps on one line
            with self.subTest(line):
                text = self.refused(GOOD, [HEAD, line])
                self.assertIn("1 baris", text)
                self.assertIn("halaman 2", text)
                self.assertIn(line, text)

    def test_scans_and_other_pdfs_are_refused_with_the_reason(self):
        self.assertIn("hanya gambar", self.refused([]))
        self.assertIn("Halaman 2", self.refused(GOOD, [], GOOD))
        self.assertIn("bukan daftar absen", self.refused(["Slip gaji", "Gaji 01/11/2026 07:00"]))
        self.assertIn("Tidak ada baris absen", self.refused(["Data Transaksi", HEAD]))
        self.assertIn("password", self.refused(GOOD, password="rahasia"))
        with self.assertRaises(FileError) as e:
            read_punches("NOV.pdf", b"%PDF-1.7 rusak")
        self.assertIn("tidak bisa dibuka", str(e.exception))
        with mock.patch("apps.attendance.machine_reports.MAX_PAGES", 1):
            self.assertIn("2 halaman", self.refused(GOOD, GOOD))

    def test_a_pdf_is_known_by_its_content_too(self):
        self.assertEqual(len(read_punches("export.csv", pdf(GOOD))[0]), 3)


def card(machine_id, name, dept, taps, days=range(1, 31)):
    """Three rows as the machine writes them: the card, its own day numbers, the taps."""
    head = [None] * 32
    head[4], head[5], head[10], head[11], head[22], head[23] = "User ID.：", machine_id, "Nama：", name, "Departemen：", dept
    cells = [None] * 32
    for d, text in taps.items():
        cells[d] = text
    return [head, [None] + [float(d) for d in days], cells]


def report(*cards, period="2026-11-01~2026-11-30"):
    title = [[None] * 8 + ["Catatan Kehadiran Karyawan"], [], [None] * 25 + [f"Tanggal Kehadiran:{period}"],
             [None] * 25 + ["Tanggal Dibuat:2026-12-01 10:48:03"]]
    return title + [r for c in cards for r in c]


class CardTests(SimpleTestCase):
    def read(self, rows):
        with mock.patch.object(fingerprint, "read_legacy_excel", return_value=[("Catatan Kehadiran Karyawan", rows)]):
            return read_punches("Absensi.xls", OLE_SIGNATURE + b"..")

    def test_each_person_and_day(self):
        punches, unread, label = self.read(report(
            card("1", "tanpa tap", "hrd", {}),
            card("7", "eko", "pa", {2: "06:51\n     15:01\n     ", 30: "06:4915:00"}),
            card("0012", "sari", "bc", {1: "11:17\n16:00"})))
        self.assertEqual((label, unread), ("Catatan Kehadiran Karyawan (Excel .xls)", 0))
        self.assertEqual([(p.machine_id, p.name, p.dept, p.at) for p in punches], [
            ("7", "eko", "pa", dt("2026-11-02 06:51")), ("7", "eko", "pa", dt("2026-11-02 15:01")),
            ("7", "eko", "pa", dt("2026-11-30 06:49")), ("7", "eko", "pa", dt("2026-11-30 15:00")),
            ("12", "sari", "bc", dt("2026-11-01 11:17")), ("12", "sari", "bc", dt("2026-11-01 16:00"))])

    def test_a_period_over_two_months_and_a_missing_taps_row(self):
        days = [26, 27, 28, 29, 30, 31] + list(range(1, 26))
        no_taps = card("3", "budi", "pa", {}, days)[:2]
        punches, _, _ = self.read(report(no_taps, card("7", "eko", "pa", {1: "07:00", 7: "08:00"}, days),
                                         period="2026-10-26 ~ 2026-11-25"))
        self.assertEqual([(p.machine_id, p.at) for p in punches], [("7", dt("2026-10-26 07:00")), ("7", dt("2026-11-01 08:00"))])

    def test_what_cannot_be_read_is_counted_or_refused(self):
        self.assertEqual(self.read(report(card("7", "eko", "pa", {2: "06:51 7:5", 31: "06:00"})))[1], 2)
        with self.assertRaises(FileError):
            self.read(report(card("7", "eko", "pa", {})))
        broken = card("7", "eko", "pa", {2: "06:51"})
        with self.assertRaises(FileError) as e:
            self.read(report([broken[0], broken[2]]))
        self.assertIn("ID 7", str(e.exception))

    def test_csv_with_no_id_as_its_title(self):
        data = "No. ID;Nama;Waktu;NIK\n76;Zeta;03/11/2026 06:03;\n".encode()
        self.assertEqual([p.machine_id for p in read_punches("a.csv", data)[0]], ["76"])


class ImportTests(APITestCase):
    def test_the_pdf_through_the_import_preview_then_saved_once(self):
        org = Organization.objects.create(name="PT Contoh")
        user = CustomUser.objects.create_user(email="hr@contoh.id", password="Pass-12345!", full_name="Hr Contoh")
        OrganizationMembership.objects.create(organization=org, user=user, role="owner")
        Employee.objects.create(organization=org, employee_no="C-1", full_name="Zeta", join_date=date(2025, 1, 6), fingerprint_id="76")
        self.client.force_authenticate(user)
        send = lambda data, commit="0": self.client.post(
            URL, {"file": SimpleUploadedFile("NOV.pdf", data), "commit": commit}, format="multipart")
        r = send(pdf(GOOD))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["punches"], r.data["totals"]["people"], r.data["unknown"][0]["name"]), (3, 1, "M. Budi Andri"))
        self.assertEqual(ClockEvent.objects.count(), 0)
        self.assertEqual(send(pdf(GOOD), "1").data["applied"], {"events": 2, "days": 1})
        self.assertEqual(send(pdf(GOOD), "1").data["applied"], {"events": 0, "days": 0})
        r = send(pdf(GOOD, [HEAD, "76 Zeta 04/11/2026 25:10"]), "1")
        self.assertEqual(r.status_code, 400)
        self.assertIn("25:10", r.data["message"])
        self.assertEqual(ClockEvent.objects.count(), 2)
