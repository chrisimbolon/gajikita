"""
G43-3a (26 Des 2026) — kontrak & masa percobaan: SeeGaji reminds, HR decides (contract_rules.py, contracts.py,
reminder_email.py), and the signature boxes of «Cetak rekapan» (payroll/rekap_signatures.py).
Made-up people of PT Contoh Beton (organizations/tests/test_g38_1.py); dates fixed where the rule depends on them.
"""
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core import mail
from django.core.management import call_command
from django.test import SimpleTestCase
from django.utils import timezone
from openpyxl import load_workbook

from apps.core.models import AuditEntry
from apps.employees import contract_rules as R
from apps.employees import reminder_email as M
from apps.employees.models import ContractStep, Employee, ReminderEmail
from apps.organizations.tests import test_g38_1 as base
from apps.payroll import production_book
from apps.payroll import rekap_signatures as S

D = date
CONTRACTS = "/api/hr/contracts/"


class RuleTests(SimpleTestCase):
    def test_months_and_spans(self):
        self.assertEqual(R.add_months(D(2025, 1, 31), 1), D(2025, 2, 28))
        self.assertEqual(R.last_allowed_day(D(2025, 1, 16), R.PKWT_MAX_MONTHS), D(2030, 1, 15))
        self.assertEqual(R.span_text(D(2025, 1, 16), D(2027, 1, 15)), "2 tahun")
        self.assertEqual(R.span_text(D(2025, 1, 16), D(2026, 4, 15)), "1 tahun 3 bulan")
        self.assertEqual(R.span_text(D(2026, 12, 6), D(2026, 12, 25)), "20 hari")
        self.assertEqual(R.span_text(D(2025, 1, 16), D(2030, 2, 1)), "5 tahun 17 hari")

    def test_law_checks_only_warn(self):
        codes = lambda *a: [w["code"] for w in R.warnings(*a)]
        self.assertEqual(codes("pkwt", D(2025, 1, 16), D(2025, 4, 15), D(2027, 1, 15)), ["pkwt_probation"])   # Pasal 58
        self.assertEqual(codes("pkwtt", D(2026, 10, 9), D(2027, 1, 9), None), ["probation_long"])             # Pasal 60
        self.assertEqual(codes("pkwtt", D(2026, 10, 9), D(2027, 1, 8), None), [])                             # 3 bulan
        self.assertEqual(codes("pkwt", D(2025, 1, 16), None, D(2030, 1, 15)), [])                             # 5 tahun
        self.assertEqual(codes("pkwt", D(2025, 1, 16), None, D(2030, 1, 16)), ["pkwt_over_5y"])               # PP 35
        self.assertEqual(codes("pkwt", D(2025, 1, 16), None, None), ["pkwt_no_end"])

    def test_history_follows_the_current_date(self):
        steps = [{"kind": "extend", "start": D(2026, 1, 16), "end": D(2027, 1, 15)}]
        t = R.terms(D(2025, 1, 16), steps, D(2027, 2, 28), "pkwt")         # date corrected on Karyawan afterwards
        self.assertEqual([(x["no"], x["start"], x["end"]) for x in t],
                         [(1, "2025-01-16", "2026-01-15"), (2, "2026-01-16", "2027-02-28")])
        t = R.terms(D(2025, 1, 16), steps + [{"kind": "permanent", "start": D(2027, 1, 16)}], None, "pkwtt")
        self.assertEqual(len(t), 2)
        self.assertEqual(R.terms(D(2025, 1, 16), [], None, "pkwtt"), [])

    def test_due_list_and_email_plan(self):
        rules = R.parse({"enabled": True})
        P = R.Person
        people = [P("a", "Andi", "pkwt", D(2025, 12, 21), D(2026, 12, 20)),            # past, nobody decided
                  P("r", "Rina", "pkwt", D(2025, 1, 16), D(2027, 1, 15)),              # 20 days
                  P("d", "Dewi", "pkwtt", D(2026, 10, 9), None, D(2027, 1, 9)),       # probation, 14 days
                  P("x", "Nanti", "pkwt", D(2025, 1, 1), D(2027, 3, 1)),              # too far
                  P("y", "Keluar", "pkwt", D(2025, 1, 1), D(2026, 12, 1), end_date=D(2026, 12, 1)),
                  P("z", "Lolos", "pkwtt", D(2026, 10, 1), None, D(2026, 12, 30), "passed")]
        rows = R.due_rows(people, D(2026, 12, 26), rules)
        self.assertEqual([(r["name"], r["kind"], r["days"], r["level"]) for r in rows],
                         [("Andi", "contract", -6, "late"), ("Dewi", "probation", 14, "soon"),
                          ("Rina", "contract", 20, "soon")])
        self.assertIn("sudah lewat", R.row_sentence(rows[0]))
        monday = datetime(2026, 12, 28, 7, 5)
        plan = R.email_plan(rules, monday, rows, set())
        self.assertEqual(plan["weekly"], "weekly:2026-W53")
        self.assertEqual(plan["mark"], ["weekly:2026-W53", "urgent:a:contract:2026-12-20"])   # rides in the summary
        self.assertEqual(R.email_plan(rules, monday + timedelta(days=1), rows, set(plan["mark"]))["mark"], [])
        self.assertEqual(R.email_plan(rules, datetime(2026, 12, 26, 6, 59), rows, set())["mark"], [])   # not before 07:00
        self.assertEqual([r["name"] for r in R.email_plan(rules, datetime(2026, 12, 26, 9), rows, set())["urgent"]],
                         ["Andi"])
        self.assertEqual(R.email_plan(R.Rules(), monday, rows, set())["mark"], [])                        # off

    def test_settings_are_checked(self):
        for bad, words in (({"at": "7"}, "07:00"), ({"contract_days": 0}, "antara 1 dan 120"),
                           ({"enabled": True, "to_admins": False}, "siapa yang menerima")):
            with self.assertRaises(R.RuleError) as e:
                R.parse(bad)
            self.assertIn(words, str(e.exception))
        self.assertEqual(R.safe({"at": "x"}), R.Rules())
        self.assertFalse(R.Rules().enabled)                                  # off until a company switches it on

    def test_signature_boxes(self):
        boxes = S.parse([{"title": "Dicatat oleh", "role": "Lapangan"}, {"title": " Diperiksa  oleh ", "name": "Joko"},
                         {"title": "", "name": "", "role": ""}])
        self.assertEqual(boxes, [{"title": "Dicatat oleh", "name": "", "role": "Lapangan"},
                                 {"title": "Diperiksa oleh", "name": "Joko", "role": ""}])
        with self.assertRaises(S.SignatureError):
            S.parse([{"name": "Joko"}])
        with self.assertRaises(S.SignatureError):
            S.parse([{"title": f"Kotak {i}"} for i in range(5)])
        payload = {"period": {"start": "2026-10-26", "end": "2026-11-25"}, "signatures": boxes,
                   "person": {"full_name": "Basri", "position": "Supir", "summary": [], "days": [], "entries": []}}
        ws = load_workbook(io.BytesIO(production_book.workbook(payload, money=False))).active
        text = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value)
        self.assertIn("Diperiksa oleh", text)
        self.assertIn("Joko", text)
        self.assertIn("(......................)", text)                    # no name: a line to write it by hand


class ContractTests(base.StaffHrTests):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.andi.employment_type, self.andi.contract_end_date = "pkwt", self.today + timedelta(days=20)
        self.andi.save()
        self.budi = Employee.objects.create(organization=self.org, employee_no="K20", full_name="Budi Kontrak",
                                            join_date=D(2025, 3, 1), base_rate=Decimal("3500000"), employment_type="pkwt",
                                            contract_end_date=self.today - timedelta(days=5), position="Operator")
        self.dewi = Employee.objects.create(organization=self.org, employee_no="K21", full_name="Dewi Baru",
                                            join_date=self.today - timedelta(days=80), base_rate=Decimal("4000000"),
                                            probation_end_date=self.today + timedelta(days=10))

    def decide(self, emp, action, expect=200, **data):
        r = self.client.post(f"{CONTRACTS}{emp.pk}/", {"action": action, **data}, format="json")
        self.assertEqual(r.status_code, expect, r.data)
        return r.data

    def due(self):
        return [(r["name"], r["kind"], r["level"]) for r in self.client.get(CONTRACTS).data["rows"]]

    def test_karyawan_keeps_the_contract_date(self):
        url = f"/api/hr/employees/{self.andi.pk}/"
        e = self.client.get(url).data["employee"]
        self.assertEqual((e["contract_end_date"], e["contract"]["term_no"]), ((self.today + timedelta(days=20)).isoformat(), 1))
        self.assertEqual([t["no"] for t in e["contract"]["terms"]], [1])
        r = self.client.patch(url, {"contract_end_date": "2024-01-01"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("tidak boleh sebelum tanggal masuk", str(r.data))
        e = self.client.patch(url, {"employment_type": "pkwtt"}, format="json").data["employee"]
        self.assertIsNone(e["contract_end_date"])                         # a contract date belongs to a PKWT only
        e = self.client.patch(url, {"employment_type": "pkwt"}, format="json").data["employee"]
        self.assertIn("pkwt_no_end", [w["code"] for w in e["contract"]["warnings"]])
        listed = self.client.get("/api/hr/employees/").data["employees"]
        self.assertIn("contract", listed[0])

    def test_the_list_and_every_decision(self):
        self.assertEqual(self.due(), [("Budi Kontrak", "contract", "late"), ("Dewi Baru", "probation", "soon"),
                                      ("Andi Kerja", "contract", "soon")])
        self.assertFalse(self.client.get(CONTRACTS).data["enabled"])     # the list is there; the card waits for «on»
        # extend: the new term starts the day after the current one, never inside it
        self.assertIn("kontrak baru mulai sesudahnya",
                      self.decide(self.andi, "extend", 400, start=self.today.isoformat(), end="2028-01-15")["message"])
        out = self.decide(self.andi, "extend", end=(self.today + timedelta(days=385)).isoformat(), note="PKWT/2027/014")
        self.assertIn("kontrak ke-2", out["message"])
        c = out["employee"]["contract"]
        self.assertEqual((c["term_no"], len(c["terms"]), c["steps"][-1]["note"], c["can_undo"]), (2, 2, "PKWT/2027/014", True))
        self.assertNotIn("Andi Kerja", [r[0] for r in self.due()])
        # undo: exactly back
        self.assertIn("Dibatalkan", self.decide(self.andi, "undo")["message"])
        self.andi.refresh_from_db()
        self.assertEqual(self.andi.contract_end_date, self.today + timedelta(days=20))
        self.assertEqual(ContractStep.objects.filter(employee=self.andi).count(), 0)
        self.assertIn("Belum ada langkah", self.decide(self.andi, "undo", 400)["message"])
        # permanent
        out = self.decide(self.andi, "permanent")
        self.assertEqual((out["employee"]["employment_type"], out["employee"]["contract_end_date"]), ("pkwtt", None))
        self.assertIn("bukan karyawan kontrak", self.decide(self.andi, "extend", 400, end="2028-01-01")["message"])
        # not extended: Tanggal keluar, then Hak akhir
        out = self.decide(self.budi, "end")
        self.assertEqual(out["employee"]["end_date"], (self.today - timedelta(days=5)).isoformat())
        self.assertEqual(out["next"]["final_pay"]["reason"], "contract_end")
        self.budi.refresh_from_db()
        self.assertEqual(self.budi.status, Employee.Status.ACTIVE)        # payroll keeps him up to that day
        self.assertEqual(self.due(), [("Dewi Baru", "probation", "soon")])
        self.assertIn("sudah punya tanggal keluar", self.decide(self.budi, "permanent", 400)["message"])
        actions = set(AuditEntry.objects.filter(action__startswith="employee.contract.").values_list("action", flat=True))
        self.assertEqual(actions, {"employee.contract.extend", "employee.contract.undo", "employee.contract.permanent",
                                   "employee.contract.ended"})

    def test_probation(self):
        self.assertIn("Isi hari terakhir", self.decide(self.dewi, "probation_fail", 400)["message"])
        self.decide(self.dewi, "probation_pass")
        self.assertNotIn("Dewi Baru", [r[0] for r in self.due()])
        self.assertIn("sudah diputuskan", self.decide(self.dewi, "probation_pass", 400)["message"])
        later = (self.today + timedelta(days=12)).isoformat()             # a new masa percobaan: decided again
        e = self.client.patch(f"/api/hr/employees/{self.dewi.pk}/", {"probation_end_date": later}, format="json").data
        self.assertEqual(e["employee"]["probation_result"], "")
        self.decide(self.dewi, "probation_fail", last_day=later)
        self.dewi.refresh_from_db()
        self.assertEqual((self.dewi.probation_result, self.dewi.end_date.isoformat()), ("failed", later))

    def test_staf_hr_sees_the_list_but_never_decides(self):
        self.staff()
        r = self.client.get(CONTRACTS)
        self.assertEqual((r.status_code, r.data["can_decide"]), (200, False))
        self.assertNotIn("3500000", r.content.decode())
        self.assertEqual(self.client.post(f"{CONTRACTS}{self.andi.pk}/", {"action": "permanent"}, format="json").status_code, 403)
        self.assertEqual(self.client.get(f"{CONTRACTS}settings/").status_code, 403)
        r = self.client.patch(f"/api/hr/employees/{self.andi.pk}/", {"contract_end_date": "2028-01-01"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("kontrak", r.data["message"])
        e = self.client.get(f"/api/hr/employees/{self.andi.pk}/").data["employee"]
        self.assertEqual(e["contract_end_date"], (self.today + timedelta(days=20)).isoformat())
        r = self.client.patch(f"/api/hr/employees/{self.andi.pk}/", {"employment_type": "pkwtt"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Jadikan tetap", str(r.data))

    def test_settings_and_emails(self):
        self.assertFalse(self.client.get(f"{CONTRACTS}settings/").data["rules"]["enabled"])
        r = self.client.put(f"{CONTRACTS}settings/", {"rules": {"enabled": True, "at": "7:00"}}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([x["name"] for x in r.data["recipients"]], ["Budi Pemilik"])
        self.assertEqual(r.data["rules"]["at"], "07:00")
        self.assertEqual(self.client.put(f"{CONTRACTS}settings/", {"rules": {"contract_days": 500}}, format="json").status_code, 400)
        self.assertTrue(AuditEntry.objects.filter(action="settings.contract_reminders").exists())
        self.assertTrue(self.client.get(CONTRACTS).data["enabled"])
        # Monday 28 Dec 2026, 07:05: the weekly summary (Budi's contract was 5 days ago, Andi's in 20 days)
        monday = timezone.make_aware(datetime(2026, 12, 28, 7, 5))
        Employee.objects.filter(pk=self.budi.pk).update(contract_end_date=D(2026, 12, 23))
        Employee.objects.filter(pk=self.andi.pk).update(contract_end_date=D(2027, 1, 17))
        Employee.objects.filter(pk=self.dewi.pk).update(probation_end_date=D(2027, 3, 1))
        mail.outbox.clear()
        out = M.run(self.org, monday)
        self.assertEqual(out["sent"], 1)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["pemilik@contoh.id"])
        self.assertIn("2 kontrak / masa percobaan", m.subject)
        self.assertIn("Budi Kontrak (Operator): kontrak habis 23 Des 2026", m.body)
        self.assertNotIn("Rp", m.body)
        self.assertNotIn("3500000", m.body)
        self.assertEqual(M.run(self.org, monday + timedelta(minutes=15))["sent"], 0)     # once
        self.assertEqual(len(mail.outbox), 1)
        # Sunday 10 Jan 2027: Andi reaches 7 days -> one short e-mail, once
        later = timezone.make_aware(datetime(2027, 1, 10, 8, 0))
        self.assertEqual(M.run(self.org, later)["keys"], [f"urgent:{self.andi.pk}:contract:2027-01-17"])
        self.assertIn("Andi Kerja", mail.outbox[-1].body)
        self.assertNotIn("Budi Kontrak", mail.outbox[-1].body)
        self.assertEqual(M.run(self.org, later)["sent"], 0)
        self.assertEqual(ReminderEmail.objects.filter(organization=self.org).count(), 3)
        call_command("send_reminders", "--dry-run", stdout=io.StringIO())                # the command runs

    def test_signatures_on_the_rekapan(self):
        url = "/api/hr/payroll/settings/"
        bad = self.client.patch(url, {"rekap_signatures": [{"name": "Joko"}]}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("isi judulnya", str(bad.data))
        r = self.client.patch(url, {"rekap_signatures": [{"title": "Diperiksa oleh", "name": "Joko", "role": "Pengawas"}]},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.client.get("/api/hr/production/person/").data["signatures"],
                         [{"title": "Diperiksa oleh", "name": "Joko", "role": "Pengawas"}])


# reuse StaffHrTests' setUp only: its own tests run in test_g38_1
for _name in dir(base.StaffHrTests):
    if _name.startswith("test_"):
        setattr(ContractTests, _name, None)
