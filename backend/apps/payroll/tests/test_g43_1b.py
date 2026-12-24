"""
G43-1b (24 Des 2026): the «Dicatat per hari» screens' server side — «Per karyawan» as an Excel rekapan (like DKCB's
paper "Rekapan Supir Cadangan") and the operator's phone asking the vehicle / machine. Same made-up company and
Basri's November numbers as test_g43_1a (one month back).
"""
import io
from datetime import date

from openpyxl import load_workbook

from apps.employees.worker_login import enable_login
from apps.payroll.models import ProductionEntry
from apps.payroll.tests import test_g43_1a as base

PHONE = "/api/worker/production/"


class RekapanTests(base.DailyRecordTests):
    def rows(self, response):
        ws = load_workbook(io.BytesIO(response.content)).active
        return [[c for c in r if c is not None] for r in ws.iter_rows(values_only=True)]

    def test_the_rekapan_as_excel(self):
        self.record_basri()
        url = f"{base.HR}person/"
        self.assertIn("Pilih karyawannya", self.client.get(url, {"month": "2026-10", "download": "xlsx"}).data["message"])
        r = self.client.get(url, {"month": "2026-10", "employee": str(self.basri.pk), "download": "xlsx"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        self.assertIn('filename="Rekapan_Budi_Contoh_2026-10.xlsx"', r["Content-Disposition"])
        rows = self.rows(r)
        self.assertEqual(rows[0], ["REKAPAN BUDI CONTOH"])
        first = rows[4]
        self.assertEqual((first[1], first[2], first[3], first[4], first[5]),
                         ("Hari Fuso", "Angkut Pasir Cor (PT TNI - DKCB)", base.FUSO, "2 trip", "1 hari"))
        self.assertEqual(len([x for x in rows if x and x[0] and hasattr(x[0], "year")]), 15)   # every entry
        report = {x[0]: x[1:] for x in rows if x and isinstance(x[0], str)}
        self.assertEqual(report["Hari Fuso"], ["21 trip = 7,5 hari", "× 175.000", 1312500])
        self.assertEqual(report["Jam alat berat"], ["27 jam", "× 35.000", 945000])
        self.assertEqual(report["Sub total"], [2257500])                                    # his paper rekapan
        self.assertIn("Gaji bersih di payroll (semua baris slip)", report)

    def test_the_operators_phone_asks_the_vehicle(self):
        rates = base.rates_json(str(self.basri.pk), str(self.andi.pk))
        rates[0]["operators"] = [str(self.andi.pk)]                                          # Andi writes Basri's trips
        self.assertEqual(self.client.patch(base.SETTINGS, {"piece_rates": rates}, format="json").status_code, 200)
        enable_login(self.andi, "081200000021")
        self.andi.refresh_from_db()
        self.client.force_authenticate(self.andi.user)
        [jenis] = self.client.get(PHONE).data["jenis"]
        self.assertEqual((jenis["code"], jenis["unit"], jenis["ask_tool"]), ("hari_fuso", "trip", True))
        body = {"code": "hari_fuso", "date": "2026-10-20", "employee": str(self.basri.pk), "quantity": "2"}
        r = self.client.post(PHONE, body, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("alat / kendaraan", r.data["message"])
        r = self.client.post(PHONE, {**body, "tool": base.FUSO, "note": "Angkut Batu 3/4"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn("2 trip", r.data["message"])
        x = ProductionEntry.objects.get()
        self.assertEqual((x.tool, x.unit, x.source, x.date), (base.FUSO, "trip", "phone", date(2026, 10, 20)))
        self.assertEqual(self.lines(self.basri_line)["hari_fuso"]["quantity"], "1.00")


for _name in [n for n in dir(base.DailyRecordTests) if n.startswith("test_")]:
    if _name not in RekapanTests.__dict__:
        setattr(RekapanTests, _name, None)
