"""
G33-1 (16 Des 2026) — "Profil perusahaan": name, address, phone and logo, by owner or admin only; on the slip;
in the audit log; and the old "Alamat di slip" copied over by migration. Made-up company and people.
"""
import base64
import importlib
import io
import shutil
import tempfile
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from django.apps import apps as registry
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from PIL import Image
from rest_framework.test import APITestCase

from apps.organizations import logo as L

MINE = "/api/organizations/mine/"
LOGO = "/api/organizations/mine/logo/"


def picture(size=(600, 300), color=(1, 61, 90), fmt="PNG", mode="RGB", **extra):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, fmt, **extra)
    return buf.getvalue()


def opened(png):
    return Image.open(io.BytesIO(png))


class LogoPictureTests(SimpleTestCase):
    def test_every_format_becomes_a_small_png(self):
        for fmt in ("PNG", "JPEG", "WEBP"):
            img = opened(L.normalize(picture((2000, 1000), fmt=fmt)))
            self.assertEqual((img.format, img.size), ("PNG", (480, 240)), fmt)

    def test_a_small_logo_is_not_blown_up(self):
        self.assertEqual(opened(L.normalize(picture((120, 80)))).size, (120, 80))

    def test_empty_transparent_border_is_cut_and_transparency_kept(self):
        img = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        img.paste((245, 166, 35, 255), (100, 150, 300, 250))
        img.putpixel((150, 200), (0, 0, 0, 0))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        out = opened(L.normalize(buf.getvalue()))
        self.assertEqual((out.size, out.mode, out.getpixel((50, 50))[3]), ((200, 100), "RGBA", 0))

    def test_a_phone_photo_is_turned_upright_and_loses_its_metadata(self):
        exif = Image.Exif()
        exif[0x0112] = 6                                             # "turn 90 degrees"
        exif[0x010E] = "rahasia"
        out = L.normalize(picture((800, 400), fmt="JPEG", exif=exif))
        self.assertEqual(opened(out).size, (240, 480))
        self.assertNotIn(b"rahasia", out)

    def test_cmyk_and_palette_pictures_work(self):
        self.assertEqual(opened(L.normalize(picture(mode="CMYK", color=(0, 50, 90, 0), fmt="JPEG"))).mode, "RGB")
        self.assertEqual(opened(L.normalize(picture(mode="P", color=3))).size, (480, 240))

    def test_a_busy_picture_stays_small(self):
        noise = Image.effect_noise((900, 900), 90).convert("RGB")
        noise.putalpha(Image.effect_noise((900, 900), 90))
        buf = io.BytesIO()
        noise.save(buf, "PNG")
        self.assertLess(len(L.normalize(buf.getvalue())), 400 * 1024)

    def test_what_cannot_be_a_logo_is_refused_in_plain_words(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        cases = [(b"", "kosong"), (svg, "bukan gambar"), (b"%PDF-1.7 bukan gambar", "bukan gambar"),
                 (picture(fmt="GIF"), "bukan gambar"), (picture((40, 30)), "terlalu kecil"),
                 (picture((9000, 5000), mode="1", color=1), "terlalu besar"),
                 (picture((300, 300), mode="RGBA", color=(0, 0, 0, 0)), "transparan"),
                 (Image_truncated(), "rusak"), (b"x" * (L.MAX_UPLOAD + 1), "5 MB")]
        for raw, words in cases:
            with self.assertRaises(L.LogoError, msg=words) as caught:
                L.normalize(raw)
            self.assertIn(words, str(caught.exception))


def Image_truncated():
    noise = io.BytesIO()
    Image.effect_noise((400, 400), 80).save(noise, "PNG")
    return noise.getvalue()[:20000]


class ProfileTests(APITestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        from apps.organizations.models import Organization
        self.org = Organization.objects.create(name="PT Contoh Beton", address="Jl. Lama 1")
        self.other = Organization.objects.create(name="PT Lain", address="Jl. Lain 9")
        self.owner, self.admin, self.hr = (self.user(r, self.org) for r in ("owner", "admin", "hr"))
        self.client.force_authenticate(self.owner)

    def user(self, role, org):
        from apps.authentication.models import CustomUser
        from apps.organizations.models import OrganizationMembership
        u = CustomUser.objects.create_user(email=f"{role}@contoh.id", password="pass12345!", full_name=role.title())
        OrganizationMembership.objects.create(organization=org, user=u, role=role)
        return u

    def upload(self, raw=None, expect=200):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(LOGO, {"logo": SimpleUploadedFile("logo kami.png", raw or picture())}, format="multipart")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def files(self):
        return sorted(p.name for p in (Path(self._media) / "logos" / str(self.org.pk)).glob("*"))

    def test_admin_changes_the_profile_and_it_is_in_the_audit_log(self):
        from apps.core.models import AuditEntry
        self.client.force_authenticate(self.admin)
        r = self.client.patch(MINE, {"name": "  PT  Contoh\nBeton Jaya ", "address": " Jl. Baru 2 \r\n\r\n Bintan ",
                                     "phone": "0771 123-456"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        got = r.data["organization"]
        self.assertEqual((got["name"], got["address"], got["phone"], got["logo"]),
                         ("PT Contoh Beton Jaya", "Jl. Baru 2\nBintan", "0771 123-456", None))
        entry = AuditEntry.objects.get(action="organization.profile")
        self.assertEqual((entry.actor, entry.data["before"]["name"], entry.data["after"]["name"]),
                         (self.admin, "PT Contoh Beton", "PT Contoh Beton Jaya"))
        self.other.refresh_from_db()
        self.assertEqual(self.other.name, "PT Lain")

    def test_saving_the_same_values_writes_nothing(self):
        from apps.core.models import AuditEntry
        self.assertEqual(self.client.patch(MINE, {"name": "PT Contoh Beton"}, format="json").status_code, 200)
        self.assertFalse(AuditEntry.objects.filter(action="organization.profile").exists())

    def test_wrong_values_are_refused_and_nothing_changes(self):
        for body in ({"name": "  "}, {"name": "..."}, {"name": "x" * 201}, {"phone": "telepon kami"}, {"phone": "12"},
                     {"address": "x" * 301}, {"address": "a\nb\nc\nd\ne"}):
            self.assertEqual(self.client.patch(MINE, body, format="json").status_code, 400, body)
        self.org.refresh_from_db()
        self.assertEqual((self.org.name, self.org.address, self.org.phone), ("PT Contoh Beton", "Jl. Lama 1", ""))

    def test_hr_sees_the_profile_but_cannot_change_it(self):
        self.upload()
        self.client.force_authenticate(self.hr)
        self.assertTrue(self.client.get(MINE).data["organization"]["logo"].startswith("data:image/png;base64,"))
        self.assertEqual(self.client.patch(MINE, {"name": "X Y"}, format="json").status_code, 403)
        self.upload(expect=403)
        self.assertEqual(self.client.delete(LOGO).status_code, 403)
        self.assertEqual(len(self.files()), 1)

    def test_a_temporary_password_is_changed_first(self):
        self.owner.must_change_password = True
        self.owner.save(update_fields=["must_change_password"])
        self.assertEqual(self.client.patch(MINE, {"name": "X Y"}, format="json").status_code, 403)

    def test_logo_is_stored_as_our_own_png_replaced_and_removed(self):
        from apps.core.models import AuditEntry
        url = self.upload(picture((1000, 500), fmt="JPEG"))["organization"]["logo"]
        self.assertEqual(opened(base64.b64decode(url.split(",", 1)[1])).size, (480, 240))
        first = self.files()
        self.upload(picture((300, 300)))
        second = self.files()
        self.assertEqual((len(first), len(second), first == second), (1, 1, False))        # the old file is gone
        with self.captureOnCommitCallbacks(execute=True):
            self.assertIsNone(self.client.delete(LOGO).data["organization"]["logo"])
        self.assertEqual(self.files(), [])
        self.assertEqual(AuditEntry.objects.filter(action="organization.logo").count(), 3)
        self.assertEqual(self.client.delete(LOGO).status_code, 200)                        # twice is harmless

    def test_a_bad_file_keeps_the_logo_there_was(self):
        self.upload()
        before = self.files()
        self.assertIn("bukan gambar", self.upload(b"<svg></svg>", expect=400)["message"])
        self.assertEqual(self.client.post(LOGO, {}, format="multipart").status_code, 400)
        self.assertEqual(self.files(), before)

    def test_a_lost_file_means_no_logo_not_an_error(self):
        self.upload()
        for p in (Path(self._media) / "logos" / str(self.org.pk)).glob("*"):
            p.unlink()
        with self.assertLogs("apps.organizations.logo", "WARNING"):
            r = self.client.get(MINE)
        self.assertEqual((r.status_code, r.data["organization"]["logo"]), (200, None))

    def test_the_slip_prints_name_address_and_logo_from_the_profile(self):
        from apps.employees.models import Employee
        from apps.payroll.models import PayrollSettings
        from apps.sites.models import Shift
        now = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 10, 26, 7, tzinfo=ZoneInfo("Asia/Jakarta")))
        now.start()
        self.addCleanup(now.stop)
        PayrollSettings.objects.create(organization=self.org, slip_address="alamat lama, tidak dipakai lagi")
        shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17),
                                     working_days="123456")
        Employee.objects.create(organization=self.org, employee_no="B-1", full_name="Sudar", join_date=date(2025, 1, 6),
                                default_shift=shift, base_rate=Decimal("4000000"))
        self.upload()
        run = self.client.post("/api/hr/payroll/runs/", {"month": "2026-11"}, format="json").data["run"]["id"]
        company = self.client.get(f"/api/hr/payroll/runs/{run}/slips/").data["company"]
        self.assertEqual((company["name"], company["address"]), ("PT Contoh Beton", "Jl. Lama 1"))
        self.assertTrue(company["logo"].startswith("data:image/png;base64,"))

    def test_migration_copies_the_address_that_slips_printed(self):
        from apps.payroll.models import PayrollSettings
        PayrollSettings.objects.create(organization=self.org, slip_address=" Jl. Di Slip 5 ")     # what slips printed
        PayrollSettings.objects.create(organization=self.other, slip_address="  ")                # nothing typed there
        folder = Path(importlib.import_module("apps.payroll.migrations").__path__[0])
        name = next(folder.glob("*_address_to_profile.py")).stem
        migration = importlib.import_module(f"apps.payroll.migrations.{name}")
        for _ in range(2):                                                                       # twice = the same
            migration.copy_address(registry, None)
        self.org.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual((self.org.address, self.other.address), ("Jl. Di Slip 5", "Jl. Lain 9"))
