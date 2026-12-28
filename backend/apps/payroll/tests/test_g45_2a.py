"""
G45-2a (28 Des 2026): «Isi sekaligus» — a period of karyawan tidak tetap from the table or SeeGaji's Excel.

The made-up company of test_item_grid ("today" 26 Okt 2026, open payroll 26 Sep - 25 Okt). Andi is a supir cadangan
(Hari Fuso + jam alat berat: 7,5 hari + 27 jam = 2.257.500), Budi drives with bagi hasil (test_g43_2a: 1.441.650 +
uang makan 250.000), the numbers of two real rekapan one month back.
"""
import io
import json
from datetime import date, datetime
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from openpyxl import Workbook, load_workbook

from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.organizations.models import OrganizationMembership
from apps.payroll import production_template as T
from apps.payroll.models import (FuelFill, PayRun, PayRunItem, PayRunLine, ProductionDayFix, ProductionEntry,
                                 ProductionUpload)
from apps.payroll.production_bulk import CHANGED, NEW, SAME, STALE, plan_group, tool_hint
from apps.payroll.tests import test_item_grid as base
from apps.payroll.tests.test_g43_2a import BATU, FILLS, ISI, PASIR, ROUTES, TRIPS

SETTINGS = "/api/hr/payroll/settings/"
BULK = "/api/hr/production/bulk/"
FUSO, PC = "Fuso BP 1111 AA", "PC 200"
TU = "Fuso BP 9325 TU"
D = date
# the supir cadangan: (date, trips) and (date, hours)
DAYS = [(D(2026, 9, 28), 2), (D(2026, 9, 29), 4), (D(2026, 9, 30), 4), (D(2026, 10, 1), 4), (D(2026, 10, 16), 1),
        (D(2026, 10, 20), 1), (D(2026, 10, 21), 1), (D(2026, 10, 23), 2), (D(2026, 10, 24), 2)]
HOURS = [(D(2026, 10, 4), 3), (D(2026, 10, 5), 4), (D(2026, 10, 6), 4), (D(2026, 10, 17), 4), (D(2026, 10, 19), 4),
         (D(2026, 10, 25), 8)]
NAMES = {PASIR: ROUTES[0]["name"], BATU: ROUTES[1]["name"], ISI: ROUTES[2]["name"]}


class PlanTests(SimpleTestCase):
    def test_what_a_row_means(self):
        d = Decimal
        self.assertEqual(plan_group([], [(d(2),), (d(2),)]), [(NEW, None), (NEW, None)])
        self.assertEqual(plan_group([("a", (d(2), "tu", "x"))], [(d(2), "tu", "x")]), [(SAME, "a")])
        # one there, two in the file: the second is new; one there and another number: HR decides
        self.assertEqual(plan_group([("a", (d(2), "tu", "x"))], [(d(2), "tu", "x"), (d(2), "tu", "x")]), [(SAME, "a"), (NEW, None)])
        self.assertEqual(plan_group([("a", (d(2), "tu", "x"))], [(d(3), "tu", "x")]), [(CHANGED, "a")])
        # a corrected vehicle or route is a change of that row, never a second trip
        self.assertEqual(plan_group([("a", (d(2), "bu", "x")), ("b", (d(1), "tu", "y"))], [(d(1), "tu", "z"), (d(2), "tu", "x")]),
                         [(CHANGED, "b"), (CHANGED, "a")])

    def test_a_vehicle_that_looks_like_a_known_one(self):
        self.assertEqual(tool_hint("FUSO BP 9325 BU", [TU, PC]), TU)
        self.assertIsNone(tool_hint("fuso  bp 9325 tu", [TU, PC]))
        self.assertIsNone(tool_hint("XCMG XE75DA", [TU, PC]))

    def test_cells_the_way_excel_gives_them(self):
        self.assertEqual([T.number_text(v) for v in (2.0, 7.5, 0.1 + 0.2, 35000, "7,5", None)], ["2", "7.5", "0.3", "35000", "7,5", ""])
        self.assertEqual([T.day_text(v) for v in (datetime(2026, 2, 1), datetime(2026, 1, 2), "1/2", 0.5, 1, None)],
                         ["½", "½", "½", "0.5", "1", ""])


class BulkTests(base.ItemGridTests):
    def setUp(self):
        super().setUp()
        self.cadangan, self.fuso = Employee.objects.get(employee_no="I-1"), Employee.objects.get(employee_no="I-2")
        a, b = str(self.cadangan.pk), str(self.fuso.pk)
        self.set_rates([
            {"label": "Hari Fuso", "unit": "hari", "rate": "175000", "source": "produksi", "eligible": [a], "ask_tool": True,
             "per_day": {"unit": "trip", "full_from": "2", "short": "half"}},
            {"label": "Jam alat berat", "unit": "jam", "rate": "35000", "source": "produksi", "eligible": [a], "ask_tool": True},
            {"label": "Bagi hasil Fuso", "unit": "trip", "source": "bagi_hasil", "share": "30", "fuel_price": "18.500",
             "eligible": [b], "ask_tool": True, "routes": ROUTES},
            {"label": "Uang makan harian", "unit": "hari", "rate": "25000", "source": "hari_kerja", "eligible": [b],
             "from_codes": ["bagi_hasil_fuso"]}])

    # ── helpers ──
    def set_rates(self, rates):
        r = self.client.patch(SETTINGS, {"piece_rates": rates}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def e(self, emp, code, d, q, tool="", **kw):
        return {"type": "entry", "employee": str(emp.pk), "code": code, "date": d.isoformat(), "quantity": str(q), "tool": tool, **kw}

    def month(self):
        """The two rekapan as table rows: 15 + 10 trips + 10 fills."""
        out = [self.e(self.cadangan, "hari_fuso", d, q, FUSO, note="Angkut") for d, q in DAYS]
        out += [self.e(self.cadangan, "jam_alat_berat", d, q, PC) for d, q in HOURS]
        out += [self.e(self.fuso, "bagi_hasil_fuso", d, q, TU, route=r) for d, r, q in TRIPS]
        return out + [{"type": "fuel", "employee": str(self.fuso.pk), "date": d.isoformat(), "quantity": str(l), "tool": TU}
                      for d, l in FILLS]

    def post(self, rows, status=200, **kw):
        r = self.client.post(BULK, {"month": "2026-10", "rows": rows, **kw}, format="json")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def save(self, rows, **kw):
        return self.post(rows, 201, commit=True, checksum=self.post(rows, **kw)["checksum"], **kw)

    def upload(self, data, status=200, **kw):
        r = self.client.post(BULK, {"month": "2026-10", "file": SimpleUploadedFile("tt.xlsx", data), **kw}, format="multipart")
        self.assertEqual(r.status_code, status, getattr(r, "data", r))
        return r if "download" in kw else r.data

    def undo(self, up, status=200):
        r = self.client.post(f"{BULK}uploads/{up['id']}/undo/")
        self.assertEqual(r.status_code, status, r.data)
        return r.data

    def paid(self):
        res = lambda l: {e["code"]: e["amount"] for e in PayRunLine.objects.get(pk=l).result["earnings"] if e["code"] != "base"}
        return res(self.andi), res(self.budi)

    def template(self, fill):
        """The real template from the API, filled in like HR does. fill(wb, {sheet: {title: column}})"""
        r = self.client.get(f"{BULK}template/?month=2026-10")
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        fill(wb, {ws.title: {c.value: c.column for c in ws[1]} for ws in wb})
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def put(self, ws, cols, row, **cells):
        for title, v in cells.items():
            ws.cell(row=row, column=cols[title.replace("_", " ")], value=v)

    BOTH = ({"hari_fuso": "1312500", "jam_alat_berat": "945000"}, {"bagi_hasil_fuso": "1441650", "uang_makan_harian": "250000"})

    # ── the table ──
    def test_the_whole_month_in_one_go_and_back(self):
        before = self.paid()
        p = self.post(self.month())
        self.assertEqual(p["counts"], {"rows": 35, "new": 35, "same": 0, "changed": 0, "error": 0, "undecided": 0, "will_save": 35})
        self.assertEqual([(x["employee"]["full_name"], x["rows"], x["before_amount"], x["after_amount"]) for x in p["people"]],
                         [("Andi Contoh", 15, "0", "2257500"), ("Budi Contoh", 20, "0", "1691650")])
        self.assertEqual((p["total_after_amount"], p["saved"], p["period"]["label"]), ("3949150", False, "Oktober 2026"))
        self.assertEqual([(r["counted"], r["worth_amount"]) for r in (p["rows"][0], p["rows"][4], p["rows"][9], p["rows"][15], p["rows"][25])],
                         [("1 hari", "175000"), ("½ hari", "87500"), ("3 jam", "105000"), ("3 trip", "1350000"), ("80 L", "-1480000")])
        self.assertEqual((ProductionEntry.objects.count(), FuelFill.objects.count(), AuditEntry.objects.filter(
            action__startswith="payroll.production").count(), self.paid()), (0, 0, 0, before))      # a preview saves nothing

        s = self.save(self.month())
        self.assertEqual((s["saved"], self.paid()), (True, self.BOTH))
        self.assertEqual(s["people"][0]["after_net"], str(PayRunLine.objects.get(pk=self.andi).net))
        self.assertEqual(AuditEntry.objects.filter(action="payroll.production_add").count(), 25)      # one line per row
        again = self.post(self.month())                                                               # the same again
        self.assertEqual((again["counts"]["same"], again["counts"]["will_save"]), (35, 0))
        self.assertIn("Belum ada yang bisa disimpan", self.post(self.month(), 400, commit=True, checksum=again["checksum"])["message"])

        self.assertEqual([(u["rows"], u["can_undo"], u["source"]) for u in self.client.get(f"{BULK}uploads/").data["uploads"]], [(35, True, "table")])
        self.assertIn("35 baris", self.undo(s["upload"])["message"])
        self.assertEqual((ProductionEntry.objects.count(), FuelFill.objects.count(), self.paid()), (0, 0, before))
        self.assertIn("Sudah diurungkan", self.undo(s["upload"], 400)["message"])

    def test_only_what_was_previewed_is_saved(self):
        rows = [self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 5), 4, PC)]
        c = self.post(rows)["checksum"]
        other = [self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 5), 5, PC)]
        r = self.post(other, 400, commit=True, checksum=c)
        self.assertEqual((r["message"], r["stale"]), (STALE, True))
        ProductionEntry.objects.create(organization=self.org, employee=self.cadangan, code="jam_alat_berat", date=D(2026, 10, 6),
                                       quantity=Decimal("1"), unit="jam", tool=PC)             # somebody else, meanwhile
        self.assertTrue(self.post(rows, 400, commit=True, checksum=c)["stale"])
        self.assertEqual(ProductionEntry.objects.count(), 1)

    def test_a_changed_number_waits_for_hr(self):
        d = D(2026, 10, 5)
        self.save([self.e(self.cadangan, "jam_alat_berat", d, 4, PC)])
        rows = [self.e(self.cadangan, "jam_alat_berat", d, 6, PC), self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 6), 1, PC)]
        p = self.post(rows)
        x = p["rows"][0]
        self.assertEqual((x["status"], x["was"], x["choices"], x["will_save"]), ("changed", "4 jam · PC 200", ["replace", "add"], False))
        self.assertEqual((p["counts"]["undecided"], p["counts"]["will_save"], p["people"][0]["after_amount"]), (1, 1, "175000"))
        self.assertEqual(self.post(rows, choices={x["id"]: "add"})["people"][0]["after_amount"], "385000")    # 4 + 6 + 1
        s = self.save(rows, choices={x["id"]: "replace"})
        self.assertEqual(sorted(ProductionEntry.objects.values_list("quantity", flat=True)), [Decimal("1.00"), Decimal("6.00")])
        self.assertTrue(AuditEntry.objects.filter(action="payroll.production_change", summary__contains="4 jam -> 6 jam").exists())
        self.undo(s["upload"])
        self.assertEqual(ProductionEntry.objects.get().quantity, Decimal("4.00"))

    def test_undo_is_all_or_nothing(self):
        s = self.save([self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 5), 4, PC), self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 6), 4, PC)])
        x = ProductionEntry.objects.get(date=D(2026, 10, 6))
        ProductionEntry.objects.filter(pk=x.pk).update(quantity=Decimal("5"))
        self.assertIn("06-10-2026 dari simpanan ini sudah diubah", self.undo(s["upload"], 400)["message"])
        ProductionEntry.objects.filter(pk=x.pk).update(quantity=Decimal("4"))
        s3 = self.save([self.e(self.cadangan, "hari_fuso", D(2026, 10, 7), 1, FUSO)])
        fix = self.client.post("/api/hr/production/day-fix/", {"code": "hari_fuso", "employee": str(self.cadangan.pk),
                                                               "date": "2026-10-07", "value": "1", "reason": "x"}, format="json")
        self.assertEqual(fix.status_code, 200, fix.data)
        self.assertIn("Hitungan hari 07-10-2026 sudah diubah", self.undo(s3["upload"], 400)["message"])
        x.delete()
        self.assertIn("sudah dihapus", self.undo(s["upload"], 400)["message"])
        self.assertEqual(ProductionEntry.objects.count(), 2)
        PayRun.objects.filter(organization=self.org).update(status=PayRun.Status.LOCKED)
        self.assertIn("dikunci", self.undo(s["upload"], 400)["message"])
        r = self.post([self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 7), 4, PC)])
        self.assertIn("dikunci", r["rows"][0]["message"])

    def test_a_day_counted_by_hand(self):
        d = D(2026, 10, 16)
        rows = [self.e(self.cadangan, "hari_fuso", d, 1, FUSO, day="1", reason="hari pertama"),
                self.e(self.fuso, "uang_makan_harian", D(2026, 10, 2), "", day="1", reason="klaim uang makan")]
        p = self.post(rows)
        self.assertEqual([(r["counted"], r["worth_amount"]) for r in p["rows"]], [("1 hari", "175000"), ("1 hari", "25000")])
        s = self.save(rows)
        self.assertEqual(self.paid(), ({"hari_fuso": "175000"}, {"uang_makan_harian": "25000"}))
        self.assertEqual(self.post(rows)["counts"]["same"], 2)
        half = [{**rows[0], "day": "", "reason": ""}]
        self.assertEqual(self.post(half)["counts"]["same"], 1)                                   # empty = nothing said
        zero = [{**rows[0], "day": "0", "reason": "salah catat"}]
        x = self.post(zero)["rows"][0]
        self.assertEqual((x["status"], x["was"], x["choices"]), ("changed", "dihitung 1 hari", ["replace"]))
        s2 = self.save(zero, choices={x["id"]: "replace"})
        self.assertEqual(ProductionDayFix.objects.get(code="hari_fuso").value, Decimal("0"))
        self.assertIn("Hitungan hari 16-10-2026 sudah diubah", self.undo(s["upload"], 400)["message"])   # newest first
        self.undo(s2["upload"])
        self.assertEqual(ProductionDayFix.objects.get(code="hari_fuso").reason, "hari pertama")
        self.undo(s["upload"])
        self.assertEqual((ProductionDayFix.objects.count(), ProductionEntry.objects.count()), (0, 0))

    def test_two_jobs_on_one_date_count_once(self):
        d = D(2026, 10, 5)
        p = self.post([self.e(self.cadangan, "hari_fuso", d, 1, FUSO, note="Pasir"), self.e(self.cadangan, "hari_fuso", d, 1, FUSO, note="Batu"),
                       self.e(self.cadangan, "hari_fuso", D(2026, 10, 6), 1, FUSO), self.e(self.cadangan, "hari_fuso", D(2026, 10, 6), 1, FUSO)])
        self.assertEqual([r["counted"] for r in p["rows"]], ["1 hari", "dihitung di baris 1", "1 hari", "dihitung di baris 3"])
        self.assertEqual([bool(r["warnings"]) for r in p["rows"]], [False, False, False, True])   # written twice?
        self.assertEqual(p["people"][0]["after_amount"], "350000")

    def test_a_wrong_row_never_stops_the_others(self):
        a, b, d = self.cadangan, self.fuso, D(2026, 10, 5)
        bad = [(self.e(a, "hari_fuso", d, 2), "Isi alat / kendaraan"), (self.e(a, "hari_fuso", d, "dua", FUSO), "Isi jumlah trip"),
               (self.e(b, "hari_fuso", d, 2, FUSO), "tidak ada di daftar yang berhak"), (self.e(a, "lain", d, 2, FUSO), "Jenis kosong"),
               (self.e(a, "hari_fuso", D(2025, 10, 5), 2, FUSO), "di luar periode Oktober 2026 (26-09-2026 s/d 25-10-2026)"),
               (self.e(b, "bagi_hasil_fuso", d, 1, TU), "Pilih rutenya"),
               (self.e(a, "bukan_tanggal", d, 1, FUSO, date="5 Okt"), "Pilih tanggalnya"),
               (self.e(a, "hari_fuso", d, 1, FUSO, day="1"), "tulis juga alasannya"),
               (self.e(a, "jam_alat_berat", d, 1, PC, day="1", reason="x"), "Hitung hari tidak dipakai"),
               (self.e(b, "uang_makan_harian", d, 1), "dihitung sendiri dari catatan harian"),
               ({"type": "fuel", "employee": str(a.pk), "date": d.isoformat(), "quantity": "10"}, "tidak punya tarif bagi hasil"),
               ({"type": "item", "employee": str(a.pk), "code": "pinjaman", "quantity": "500000"}, "Pinjaman & kasbon"),
               ({"type": "item", "employee": str(a.pk), "code": "insentif_lainnya", "quantity": "-1"}, "Isi jumlah rupiah"),
               ({"type": "entry", "employee": "", "code": "hari_fuso", "date": d.isoformat(), "quantity": "1"}, "Pilih karyawannya")]
        rows = [x for x, _ in bad] + [self.e(a, "jam_alat_berat", D(2026, 10, 6), 2, PC)]
        p = self.post(rows)
        for r, (_, words) in zip(p["rows"], bad):
            self.assertEqual(r["status"], "error", r)
            self.assertIn(words, r["message"])
        self.assertEqual((p["counts"]["error"], p["counts"]["will_save"]), (len(bad), 1))
        self.save(rows)
        self.assertEqual(ProductionEntry.objects.get().quantity, Decimal("2.00"))

    def test_komponen_gaji(self):
        item = {"type": "item", "employee": str(self.cadangan.pk), "code": "insentif_lainnya", "quantity": "35.000", "note": "contoh"}
        net = self.net(self.andi)
        p = self.post([item])
        self.assertEqual((p["people"][0]["before_net"], p["people"][0]["after_net"]), (str(net), str(net + 35000)))
        s = self.save([item])
        self.assertEqual((self.net(self.andi), self.post([item])["counts"]["same"]), (net + 35000, 1))
        twice = self.post([item, {**item, "quantity": "1"}])
        self.assertEqual(twice["counts"]["error"], 2)
        more = [{**item, "quantity": "50000"}]
        x = self.post(more)["rows"][0]
        self.assertEqual((x["status"], x["was_amount"], x["choices"]), ("changed", "35000", ["replace"]))
        self.assertEqual(self.post(more, choices={x["id"]: "add"})["counts"]["will_save"], 0)          # not offered
        s2 = self.save(more, choices={x["id"]: "replace"})
        self.assertEqual(self.net(self.andi), net + 50000)
        self.undo(s2["upload"]), self.undo(s["upload"])
        self.assertEqual((self.net(self.andi), PayRunItem.objects.count()), (net, 0))
        none = self.client.post(BULK, {"month": "2026-09", "rows": [item]}, format="json").data["rows"][0]
        self.assertIn("Payroll September 2026 belum dibuat", none["message"])
        later = self.client.post(BULK, {"month": "2026-11", "rows": [
            self.e(self.fuso, "uang_makan_harian", D(2026, 11, 2), "", day="1", reason="x")]}, format="json").data["rows"][0]
        self.assertIn("belum lewat", later["message"])

    # ── the Excel ──
    def test_more_hours_than_a_day_has_is_asked_about(self):                                    # G45-2b
        """Asked, not refused: HR may write several days on one date."""
        hours = lambda *q: [self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 10), n, PC) for n in q]
        for rows, said in ((hours("30.5"), "30,5 jam dalam satu hari"), (hours("20", "4.5"), "24,5 jam dalam satu hari"),
                           (hours("20", "4"), None)):
            for r in self.post(rows)["rows"]:
                self.assertEqual([w.split(". ")[0] for w in r["warnings"]], [said] if said else [])
        self.assertEqual(self.post(hours("30.5"))["counts"]["will_save"], 1)

    def test_the_template_filled_in_gives_the_same_month(self):
        def fill(wb, cols):
            ws, c = wb["Catatan harian"], cols["Catatan harian"]
            rows = [(d, "I-1", "Hari Fuso", None, FUSO, q) for d, q in DAYS] + [(d, "I-1", "Jam alat berat", None, PC, q) for d, q in HOURS]
            rows += [(d, "I-2", "Bagi hasil Fuso", NAMES[r], TU, q) for d, r, q in TRIPS]
            for n, (d, no, jenis, route, tool, q) in enumerate(rows, start=3):
                self.put(ws, c, n, Tanggal=d, **{"No. Karyawan": no}, Jenis=jenis, Rute=route, Jumlah=q)
                ws.cell(row=n, column=c["Alat / kendaraan"], value=tool)
            for n, (d, l) in enumerate(FILLS, start=3):
                self.put(wb["Isi solar"], cols["Isi solar"], n, Tanggal=f"{d:%d-%m-%Y}", **{"No. Karyawan": "I-2"}, Liter=l)
                wb["Isi solar"].cell(row=n, column=cols["Isi solar"]["Alat / kendaraan"], value="Fuso BP 9325 BU")   # a typo
            self.put(wb["Komponen gaji"], cols["Komponen gaji"], 3, Komponen="Insentif / penerimaan lainnya", **{"No. Karyawan": "I-1", "Jumlah (Rp)": 35000})
        data = self.template(fill)
        p = self.upload(data)
        self.assertEqual((p["counts"]["new"], p["counts"]["error"], p["total_after_amount"]), (36, 0, "3984150"))
        fuel = [r for r in p["rows"] if r["type"] == "fuel"]
        self.assertIn("tidak sama dengan «Fuso BP 9325 TU». Salah ketik?", fuel[0]["warnings"][0])
        s = self.upload(data, 201, commit="1", checksum=p["checksum"])
        self.assertEqual((s["upload"]["file"], s["upload"]["source"]), ("tt.xlsx", "excel"))
        got = self.paid()
        self.assertEqual((got[0].pop("insentif_lainnya"), got), ("35000", self.BOTH))
        self.assertEqual(self.upload(data)["counts"]["same"], 36)
        self.assertEqual(self.post(self.month())["counts"]["same"], 25)        # the table agrees; only the plate differs

    def test_wrong_rows_come_back_as_a_file(self):
        def fill(wb, cols):
            ws, c = wb["Catatan harian"], cols["Catatan harian"]
            self.put(ws, c, 3, Tanggal=D(2026, 10, 5), Jenis="Jam alat berat", Jumlah=7.5, **{"No. Karyawan": "I-1", "Alat / kendaraan": PC})
            self.put(ws, c, 4, Tanggal=D(2026, 10, 6), Jenis="Hari Fuso", Jumlah=2, **{"No. Karyawan": "I-1"})
            self.put(ws, c, 5, Tanggal="32-10-2026", Jenis="Hari Fuso", Jumlah=2, **{"No. Karyawan": "I-9"})
            self.put(ws, c, 6, Tanggal=D(2026, 10, 7), Jenis="Hari Motor", Jumlah=2, **{"No. Karyawan": "I-1"})
            self.put(wb["Komponen gaji"], cols["Komponen gaji"], 3, Komponen="Kasbon", **{"No. Karyawan": "I-1", "Jumlah (Rp)": 500000})
        data = self.template(fill)
        p = self.upload(data)
        self.assertEqual([(r["sheet"], r["row"], r["status"]) for r in p["rows"]],
                         [("Catatan harian", 3, "new"), ("Catatan harian", 4, "error"), ("Catatan harian", 5, "error"),
                          ("Catatan harian", 6, "error"), ("Komponen gaji", 3, "error")])
        self.assertIn("«I-9» tidak ada", p["rows"][2]["message"])
        self.assertIn("«Hari Motor» tidak ada", p["rows"][3]["message"])
        self.assertIn("tidak terpotong dua kali", p["rows"][4]["message"])
        r = self.upload(data, download="errors")
        wb = load_workbook(io.BytesIO(r.content))
        ws = wb["Catatan harian"]
        c = {x.value: x.column for x in ws[1]}
        self.assertEqual([ws.cell(row=n, column=c["No. Karyawan"]).value for n in (3, 4, 5, 6)], ["I-1", "I-9", "I-1", None])
        self.assertIn("alat / kendaraan", ws.cell(row=3, column=c["Yang perlu diperbaiki"]).value)
        ws.cell(row=3, column=c["Alat / kendaraan"], value=FUSO)                       # fixed, sent back
        buf = io.BytesIO()
        wb.save(buf)
        self.assertEqual(self.upload(buf.getvalue())["rows"][0]["status"], "new")

    def test_files_that_are_not_the_template(self):
        self.assertIn("bukan Excel .xlsx", self.upload(b"a,b,c", 400)["message"])
        self.assertIn("tidak bisa dibuka", self.upload(b"PK rusak", 400)["message"])
        wb = Workbook()
        buf = io.BytesIO()
        wb.save(buf)
        self.assertIn("Gunakan template", self.upload(buf.getvalue(), 400)["message"])
        wb.active.title = "Catatan harian"
        wb.active.append(["Tanggal", "Siapa"])
        buf = io.BytesIO()
        wb.save(buf)
        self.assertIn("Baris judul", self.upload(buf.getvalue(), 400)["message"])
        self.assertIn("Tidak ada baris", self.upload(self.template(lambda wb, cols: None), 400)["message"])
        self.assertIn("Bulan tidak dikenal", self.post([], 400, month="2026-13")["message"])

    # ── Staf HR ──
    def test_a_staf_hr_fills_in_without_rupiah_or_herself(self):
        me = Employee.objects.create(organization=self.org, employee_no="I-3", full_name="Rina Contoh", join_date=D(2025, 1, 6),
                                     base_rate=Decimal("3000000"))
        hr_save = self.save([self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 5), 4, PC)])
        user = CustomUser.objects.create_user(email="rina@item.id", password="pass12345!", full_name="Rina")
        m = OrganizationMembership.objects.create(organization=self.org, user=user, role="staff", employee=me)
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(BULK).status_code, 200)                                  # Lihat: reads
        r = self.client.post(BULK, {"month": "2026-10", "rows": []}, format="json")
        self.assertEqual(r.status_code, 403)
        from apps.organizations.models import AccessRole
        m.access_role = AccessRole.objects.create(organization=self.org, name="Produksi", template="staf_hr", levels={"produksi": "edit"})
        m.save()
        opts = self.client.get(f"{BULK}?month=2026-10").data
        self.assertEqual((opts["components"], opts["item_people"], "rate" in opts["jenis"][0], "fare_amount" in opts["jenis"][2]["routes"][0]),
                         ([], [], False, False))
        wb = load_workbook(io.BytesIO(self.client.get(f"{BULK}template/?month=2026-10").content))
        self.assertNotIn("Komponen gaji", wb.sheetnames)
        self.assertNotIn("Harga per liter (Rp)", [c.value for c in wb["Isi solar"][1]])

        self.fuso_trip = self.e(self.fuso, "bagi_hasil_fuso", D(2026, 10, 1), 1, TU, route=PASIR)
        rows = [self.fuso_trip, {"type": "fuel", "employee": str(self.fuso.pk), "date": "2026-10-01", "quantity": "30", "tool": TU},
                self.e(me, "hari_fuso", D(2026, 10, 5), 2, FUSO),
                {"type": "item", "employee": str(self.fuso.pk), "code": "insentif_lainnya", "quantity": "35000"}]
        p = self.post(rows)
        self.assertEqual([x["status"] for x in p["rows"]], ["new", "new", "error", "error"])
        self.assertIn("data atau pengajuan Anda sendiri", p["rows"][2]["message"])
        self.assertIn("hanya bisa diisi HR", p["rows"][3]["message"])
        text = json.dumps(p)
        for secret in ("450000", "450.000", "555000", "555.000", "18500", "amount", "net"):
            self.assertNotIn(secret, text)
        mine = self.save(rows)
        ups = {u["id"]: u for u in self.client.get(f"{BULK}uploads/").data["uploads"]}
        self.assertEqual((ups[mine["upload"]["id"]]["can_undo"], ups[hr_save["upload"]["id"]]["can_undo"]), (True, False))
        self.assertIn("orang lain", self.undo(hr_save["upload"], 400)["message"])
        self.undo(mine["upload"])
        self.assertEqual(FuelFill.objects.count(), 0)

    def test_another_company_is_never_reached(self):
        s = self.save([self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 5), 4, PC)])
        from apps.organizations.models import Organization
        other = Organization.objects.create(name="PT Lain")
        user = CustomUser.objects.create_user(email="hr@lain.id", password="pass12345!", full_name="HR Lain")
        OrganizationMembership.objects.create(organization=other, user=user, role="hr")
        self.client.force_authenticate(user)
        self.assertEqual(self.client.post(f"{BULK}uploads/{s['upload']['id']}/undo/").status_code, 404)
        r = self.post([self.e(self.cadangan, "jam_alat_berat", D(2026, 10, 5), 4, PC)])
        self.assertIn("Pilih karyawannya", r["rows"][0]["message"])
        self.assertEqual(ProductionUpload.objects.filter(organization=other).count(), 0)


for _name in [n for n in dir(base.ItemGridTests) if n.startswith("test_")]:
    setattr(BulkTests, _name, None)
