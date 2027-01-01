"""
G52 (31 Des 2026) — our own employee template: its instruction row (row 2) and example rows are not data, so the preview
asks nothing about the words in them, and the template carries the name SeeGaji.
"""
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.authentication.models import CustomUser
from apps.employees.importer import TEMPLATE_COLUMNS, build_template
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership

URL = "/api/hr/employees/import/"
COLUMN = {f: i for i, (f, *_) in enumerate(TEMPLATE_COLUMNS, start=1)}


class TemplateImportTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="PT Contoh")                       # new: no shift, no site yet
        hr = CustomUser.objects.create_user(email="hr@contoh.id", password="Pass-12345!", full_name="Hr Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=hr, role="hr")
        self.client.force_authenticate(hr)

    def send(self, *people, commit="0", change=None):
        wb = load_workbook(io.BytesIO(build_template()))
        ws = wb["Data Karyawan"]
        if change:
            change(ws)
        for r, person in enumerate(people, start=5):                                   # below the two examples
            for field, value in person.items():
                ws.cell(row=r, column=COLUMN[field], value=value)
        buf = io.BytesIO()
        wb.save(buf)
        resp = self.client.post(URL, {"file": SimpleUploadedFile("karyawan.xlsx", buf.getvalue()), "commit": commit},
                                format="multipart")
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp.data

    def person(self, no="C-1", **kw):
        return {"employee_no": no, "full_name": f"Orang {no}", "join_date": "06/01/2025", "base_rate": 3000000, **kw}

    def test_the_untouched_template_asks_nothing(self):
        data = self.send()
        self.assertEqual((data["unknown_values"], data["counts"]["skip"], data["counts"]["error"]), ([], 3, 0))
        self.assertEqual([c["sample"] for c in data["columns"] if c["sample"]], [])

    def test_only_words_from_real_rows_are_asked(self):
        data = self.send(self.person(), self.person("C-2", shift="Malam", ptkp_status="kawin"))
        self.assertEqual([(u["field"], u["raw"], u["count"]) for u in data["unknown_values"]],
                         [("ptkp_status", "kawin", 1), ("shift", "Malam", 1)])
        self.assertEqual(next(c["sample"] for c in data["columns"] if c["field"] == "employee_no"), ["C-1", "C-2"])

    def test_an_example_row_that_hr_filled_in_is_data_again(self):
        def rename(ws):
            ws.cell(row=3, column=COLUMN["full_name"], value="Orang Nyata")
        data = self.send(change=rename)
        self.assertEqual((data["counts"]["skip"], [u["field"] for u in data["unknown_values"]]), (2, ["shift", "site"]))

    def test_an_old_template_with_the_old_name_still_works_and_saves(self):
        def old(ws):
            for f in ("shift", "site"):
                c = ws.cell(row=2, column=COLUMN[f])
                c.value = c.value.replace("SeeGaji", "GajiKita")
        data = self.send(self.person(), commit="1", change=old)
        self.assertEqual((data["unknown_values"], data["counts"]["create"]), ([], 1))
        self.assertEqual(list(Employee.objects.values_list("employee_no", flat=True)), ["C-1"])

    def test_the_template_says_seegaji(self):
        resp = self.client.get("/api/hr/employees/import/template/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Template_Data_Karyawan_SeeGaji.xlsx", resp["Content-Disposition"])
        wb = load_workbook(io.BytesIO(b"".join(resp.streaming_content) if resp.streaming else resp.content))
        text = " ".join(str(c) for ws in wb for row in ws.iter_rows(values_only=True) for c in row if c)
        self.assertIn("SeeGaji", text)
        self.assertNotIn("GajiKita", text)
