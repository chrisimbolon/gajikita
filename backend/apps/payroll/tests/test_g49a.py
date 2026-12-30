"""
G49a (30 Des 2026) — the slip explains itself: every line of a locked slip with its dates, times and calculation.
Made-up company and people. "Today" is 29 Des 2026, payroll Desember = 26 Nov - 25 Des (26 Nov 2026 is a Thursday).
"""
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from rest_framework.test import APITestCase

from apps.attendance.models import AttendanceDay, ClockEvent, CompanyEvent, MealDecision
from apps.authentication.models import CustomUser
from apps.employees.models import Employee
from apps.leave.models import LeaveRequest
from apps.organizations.models import Organization, OrganizationMembership
from apps.payroll import slip_explain as X
from apps.payroll.models import (EmployeeLoan, FuelFill, PayrollSettings, PayRun, PayRunItem, PayRunLine, ProductionDayFix,
                                 ProductionEntry, SlipExplanation)
from apps.sites.models import Shift

WIB = ZoneInfo("Asia/Jakarta")
RUNS, MINE = "/api/hr/payroll/runs/", "/api/worker/slips/"
START, END = date(2026, 11, 26), date(2026, 12, 25)
D = Decimal


class Base(APITestCase):
    settings = {}

    def setUp(self):
        p = mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 29, 10, tzinfo=WIB))
        p.start()
        self.addCleanup(p.stop)
        self.org = Organization.objects.create(name="PT Contoh Slip")
        self.hr = CustomUser.objects.create_user(email="hr@slip.id", password="pass12345!", full_name="HR Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="hr")
        self.cfg = PayrollSettings.objects.create(organization=self.org, **{
            "overtime_mode": "flat", "overtime_rounding": "half_down", "flat_overtime_hour": D("12500"), "flat_rest_day": D("150000"),
            "meal_rule": "late_out", "meal_allowance": D("15000"), "meal_midnight_extra": True, "meal_needs_overtime": True,
            "late_fine_per_minute": D("500"), "single_tap_half_day": True, "phone_slips": {"enabled": True}, **self.settings})
        self.shift = Shift.objects.create(organization=self.org, name="Pagi", start_time=time(8), end_time=time(17), working_days="123456")
        self.doni = self.person("C01", "Doni Contoh", attendance_bonus=D("100000"))
        self.user = CustomUser.objects.create_user(email="doni@slip.id", password="pass12345!", full_name="Doni")
        self.doni.user = self.user
        self.doni.save(update_fields=["user"])

    def person(self, no, name, **k):
        return Employee.objects.create(organization=self.org, employee_no=no, full_name=name, **{
            "join_date": date(2025, 1, 6), "default_shift": self.shift, "base_rate": D("3000000"), **k})

    def day(self, emp, d, start=(7, 55), out=(17, 2), approve=None, **k):
        """start / out = (hour, minute[, second]); hours past 24 are the next day; None = no tap."""
        day = AttendanceDay.objects.create(organization=self.org, employee=emp, date=d, **k)
        for kind, at in (("in", start), ("out", out)):
            if at:
                when = datetime(d.year, d.month, d.day, tzinfo=WIB) + timedelta(hours=at[0], minutes=at[1], seconds=(at + (0,))[2])
                ClockEvent.objects.create(organization=self.org, employee=emp, day=day, kind=kind, source="fingerprint",
                                          occurred_at=when, received_at=when)
        if approve is not None:
            AttendanceDay.objects.filter(pk=day.pk).update(decision="approved", overtime_approved_minutes=approve,
                                                           decision_note="catatan rahasia HR")
        return day

    def month(self, emp, special):
        """Every working day 07.55 - 17.02, except the dates in `special` ({date: kwargs, or None = nothing})."""
        for n in range(30):
            d = START + timedelta(days=n)
            if d in special:
                if special[d] is not None:
                    self.day(emp, d, **special[d])
            elif d.isoweekday() != 7:
                self.day(emp, d)

    def make(self):
        self.client.force_authenticate(self.hr)
        r = self.client.post(RUNS, {"month": "2026-12"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return PayRun.objects.get(organization=self.org)

    def lock(self, run, action="lock", **k):
        self.client.force_authenticate(self.hr)
        r = self.client.post(f"{RUNS}{run.pk}/lock/", {"action": action, **k}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def phone(self, run):
        self.client.force_authenticate(self.user)
        r = self.client.get(f"{MINE}{run.pk}/")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def of(self, data, code):
        return next(p for k in ("earnings", "deductions", "missing") for p in data[k] if p["code"] == code)

    def saved(self, emp):
        return X.read(PayRunLine.objects.get(employee=emp))

    def texts(self, p, key="rows"):
        return [(r["day"], r.get("value"), r["text"]) if key == "rows" else (r["day"], r["text"]) for r in p[key]]


class SlipTests(Base):
    """The slip of the drawing, 30 Des."""
    def setUp(self):
        super().setUp()
        self.dec = lambda n: date(2026, 12, n)
        self.month(self.doni, {
            self.dec(2): {"start": (8, 12, 40)}, self.dec(9): {"start": (8, 32)},
            self.dec(3): {"out": (21, 0, 30), "approve": 240}, self.dec(8): {"out": (18, 40), "approve": 100},
            self.dec(10): {"out": (25, 0), "approve": 480}, self.dec(11): {"out": (20, 0), "approve": 180},
            self.dec(15): {"out": (18, 10)}, self.dec(12): {"out": None}, self.dec(18): None})
        MealDecision.objects.create(organization=self.org, employee=self.doni, date=self.dec(11), count=0, paid_by="supervisor",
                                    note="nasi kotak rahasia")

    def test_every_line_says_where_it_comes_from(self):
        run = self.make()
        self.lock(run)
        data = self.phone(run)
        e, slip = data["explain"], data["slip"]
        for key in ("earnings", "deductions"):                                 # one part per slip line, in the same order
            self.assertEqual([(p["label"], p["amount"]) for p in e[key]], [(x["label"], x["amount"]) for x in slip[key]])
            self.assertEqual({p["state"] for p in e[key]}, {"ok"})
        ot = self.of(e, "overtime")
        self.assertEqual((ot["hint"], ot["calc"], ot["amount"]), ("16,5 jam di 4 tanggal", "16,5 jam × Rp 12.500", "206250"))
        self.assertEqual(self.texts(ot), [("Kam, 3 Des", "4 jam", "17.00 – 21.00"), ("Sel, 8 Des", "1,5 jam", "17.00 – 18.40"),
                                          ("Kam, 10 Des", "8 jam", "17.00 – 01.00"), ("Jum, 11 Des", "3 jam", "17.00 – 20.00")])
        self.assertEqual([r["amount"] for r in ot["rows"]], ["50000", "18750", "100000", "37500"])
        self.assertEqual(self.texts(ot, "off"), [("Sel, 15 Des", "Absen pulang 18.10, tidak ada persetujuan lembur")])
        m = self.of(e, "meal")
        self.assertEqual((m["hint"], m["calc"]), ("3 kali di 2 tanggal", "3 kali × Rp 15.000"))
        self.assertEqual(self.texts(m), [("Kam, 3 Des", "1×", "Pulang 21.00"), ("Kam, 10 Des", "2×", "Pulang 01.00, lewat tengah malam")])
        self.assertEqual(self.texts(m, "off"), [
            ("Sel, 8 Des", "Pulang 18.40, belum sampai 19.00"),
            ("Jum, 11 Des", "Pulang 20.00. Makan sudah ditanggung supervisor (kas kecil)"),
            ("Sab, 12 Des", "Tidak ada absen pulang, jadi jam pulangnya tidak diketahui"),
            ("Sel, 15 Des", "Pulang 18.10, belum sampai 19.00")])
        self.assertEqual(m["rule"], "Pulang 19.00 atau lebih malam dan lemburnya disetujui = 1 kali makan. Pulang 00.00 atau lebih = "
                                    "tambah 1 kali.")
        late = self.of(e, "late")
        self.assertEqual((late["hint"], late["calc"]), ("44 menit di 2 tanggal", "44 menit × Rp 500"))
        self.assertEqual(self.texts(late), [("Rab, 2 Des", "12 menit", "Masuk 08.12, mulai kerja 08.00"),
                                            ("Rab, 9 Des", "32 menit", "Masuk 08.32, mulai kerja 08.00")])
        cut = self.of(e, "unpaid_leave")
        self.assertEqual((cut["hint"], cut["calc"]), ("1½ hari", "1½ hari × Rp 100.000"))
        self.assertEqual(self.texts(cut), [("Sab, 12 Des", "½ hari", "Masuk 07.55, tidak ada absen pulang"),
                                           ("Jum, 18 Des", "1 hari", "Tidak ada absen dan tidak ada izin tercatat")])
        self.assertEqual(self.of(e, "jht_employee")["calc"], "2% × Rp 3.000.000")
        self.assertEqual([p["code"] for p in e["missing"]], ["attendance_bonus"])
        self.assertIn("terlambat / pulang cepat 44 menit", e["missing"][0]["rule"])

    def test_hrs_own_words_never_reach_the_phone(self):
        run = self.make()
        PayRunItem.objects.create(organization=self.org, line=run.lines.get(), kind="deduction", code="lain", label="Potongan lain",
                                  amount=D("10000"), note="rahasia juga")
        PayRunLine.objects.update(note="catatan rahasia baris")
        self.lock(run)
        text = str(self.phone(run))
        self.assertNotIn("rahasia", text)
        self.assertNotIn("HR Contoh", text)
        self.assertEqual(self.of(self.phone(run)["explain"], "lain")["state"], "by_hand")

    def test_a_total_typed_by_hr_has_no_dates(self):
        run = self.make()
        PayRunLine.objects.update(override={"meal_days": 5, "late_minutes": 0, "overtime_hours": "10", "unpaid_days": "1"})
        self.lock(run)
        e = self.phone(run)["explain"]
        for code in ("meal", "overtime", "unpaid_leave"):
            p = self.of(e, code)
            self.assertEqual((p["state"], p["hint"], p["rows"], p["off"], p["rule"]), ("by_hand", "diisi HR", [], [], X.BY_HAND_RULE))
        self.assertNotIn("late", [p["code"] for p in e["deductions"]])

    def test_it_lives_and_dies_with_the_lock(self):
        run = self.make()
        self.assertFalse(SlipExplanation.objects.exists())                                       # a draft has none
        self.lock(run)
        was = self.phone(run)["explain"]
        PayrollSettings.objects.update(meal_allowance=D("99999"), late_fine_per_minute=D("1"), meal_late_after=time(23))
        self.assertEqual(self.phone(run)["explain"], was)                                        # frozen with the slip
        self.lock(run, "reopen", note="tes")
        self.assertFalse(SlipExplanation.objects.exists())
        self.lock(run)
        self.assertEqual(self.of(self.phone(run)["explain"], "meal")["hint"], "2 kali di 1 tanggal")

    def test_an_older_or_different_slip_says_nothing(self):
        run = self.make()
        self.lock(run)
        SlipExplanation.objects.all().delete()                                                   # locked before G49a
        data = self.phone(run)
        self.assertIsNone(data["explain"])
        self.assertEqual(data["slip"]["employee"]["full_name"], "Doni Contoh")
        self.lock(run, "reopen", note="tes")
        self.lock(run)
        line = PayRunLine.objects.get()
        line.result["earnings"][0]["amount"] = "1"
        line.save()
        self.assertIsNone(self.phone(run)["explain"])

    def test_a_problem_never_stops_the_lock(self):
        run = self.make()
        with mock.patch.object(X, "build", side_effect=ValueError("x")), \
                self.assertLogs("apps.payroll.slip_explain", "ERROR"):
            self.lock(run)
        run.refresh_from_db()
        self.assertTrue(run.is_locked)
        self.assertIsNone(self.phone(run)["explain"])
        self.lock(run, "reopen", note="tes")
        with mock.patch.dict(X.PARTS, meal=mock.Mock(side_effect=ValueError("x"))), self.assertLogs("apps.payroll.slip_explain", "ERROR"):
            self.lock(run)
        e = self.phone(run)["explain"]                                                           # only that line
        self.assertEqual((self.of(e, "meal")["state"], self.of(e, "overtime")["state"]), ("total", "ok"))
        self.lock(run, "reopen", note="tes")
        with mock.patch.object(X, "forget", side_effect=[ValueError("x")]), self.assertLogs("apps.payroll.slip_explain", "ERROR"):
            self.lock(run)                                                                       # the whole explanation
        self.assertIsNone(self.phone(run)["explain"])

    def test_the_numbers_of_the_payroll_do_not_move(self):
        run = self.make()
        before = [(l.auto, l.result, l.net) for l in run.lines.all()]
        self.lock(run)
        self.assertEqual([(l.auto, l.result, l.net) for l in run.lines.all()], before)

    def test_only_the_worker_himself(self):
        other = self.person("C02", "Eko Contoh")
        user = CustomUser.objects.create_user(email="eko@slip.id", password="pass12345!", full_name="Eko")
        other.user = user
        other.save(update_fields=["user"])
        run = self.make()
        self.lock(run)
        self.client.force_authenticate(user)
        data = self.client.get(f"{MINE}{run.pk}/").data
        self.assertEqual(data["slip"]["employee"]["full_name"], "Eko Contoh")
        self.assertEqual(self.of(data["explain"], "unpaid_leave")["hint"], "26 hari")
        self.client.force_authenticate(self.hr)
        self.assertNotIn("explain", self.client.get(f"{RUNS}{run.pk}/slips/").data)


class OtherLinesTests(Base):
    def test_the_times_of_lembur_are_only_what_the_taps_prove(self):
        at = lambda d, h, m: datetime(2026, 12, d, h, m, tzinfo=WIB)
        t = {"working": True, "first_in": at(3, 8, 0), "last_out": at(3, 21, 3), "overtime": 243, "overtime_proposed": 243}
        self.assertEqual(X.overtime_when(t), "17.00 – 21.03")
        self.assertEqual(X.overtime_when({**t, "overtime": 120}), "Pulang 21.03, disetujui 2 jam")
        off = {**t, "working": False, "overtime": 60, "overtime_proposed": 783}
        self.assertEqual(X.overtime_when(off), "Masuk 08.00, pulang 21.03, hari libur, disetujui 1 jam")
        self.assertEqual((X.overtime_when(off, True), X.overtime_when({**off, "overtime": 783})), ("08.00 – 21.03, hari libur",) * 2)
        self.assertEqual(X.overtime_when({**t, "last_out": None}), "Lembur yang disetujui")

    def test_joined_in_the_period_loans_and_items(self):
        new = self.person("C03", "Baru Contoh", join_date=date(2026, 11, 28))
        loan = EmployeeLoan.objects.create(organization=self.org, employee=new, amount=D("900000"), installment=D("300000"),
                                           start_month=date(2026, 12, 1), note="motor")
        EmployeeLoan.objects.create(organization=self.org, employee=new, amount=D("250000"), installment=D("250000"),
                                    start_month=date(2026, 12, 1))
        for n in range(28):
            if (date(2026, 11, 28) + timedelta(days=n)).isoweekday() != 7:
                self.day(new, date(2026, 11, 28) + timedelta(days=n))
        run = self.make()
        line = run.lines.get(employee=new)
        for k in ({"kind": "earning", "code": "muat", "label": "Muat", "amount": D("120000"), "quantity": D("4"), "unit": "rit",
                   "rate": D("30000")},
                  {"kind": "earning", "code": "insentif", "label": "Insentif", "amount": D("35000"), "recurring": True}):
            PayRunItem.objects.create(organization=self.org, line=line, **k)
        self.lock(run)
        e = self.saved(new)
        cut = self.of(e, "unpaid_leave")
        self.assertEqual(self.texts(cut)[0], ("26 Nov – 27 Nov", "2 hari", "Belum bekerja (mulai 28 Nov)"))
        self.assertEqual(sum(D(r["amount"]) for r in cut["rows"]), D(cut["amount"]))
        a, b = [p for p in e["deductions"] if p["code"] == "pinjaman"]
        self.assertEqual((a["hint"], a["rule"]), ("cicilan", "Cicilan per bulan Rp 300.000. Sisa sesudah potongan ini Rp 600.000."))
        self.assertEqual((b["hint"], b["rule"]), ("dipotong sekali", "Kasbon dipotong dari gaji bulan ini. Sesudah potongan ini lunas."))
        self.assertEqual((self.of(e, "muat")["calc"], self.of(e, "insentif")["hint"]), ("4 rit × Rp 30.000", "tetap tiap bulan"))
        self.assertEqual(loan.status, "active")

    def test_a_daily_worker_and_a_day_off(self):
        ade = self.person("C04", "Ade Contoh", pay_type="daily", base_rate=D("120000"))
        CompanyEvent.objects.create(organization=self.org, start=date(2026, 12, 25), end=date(2026, 12, 25), kind="libur", reason="Natal")
        for n in (1, 2):
            self.day(ade, date(2026, 12, n))
        self.day(ade, date(2026, 12, 25), start=(8, 0), out=(15, 0), approve=420)
        run = self.make()
        self.lock(run)
        e = self.saved(ade)
        base = self.of(e, "base")
        self.assertEqual((base["calc"], len(base["rows"]), base["rows"][0]["text"]), ("3 hari × Rp 120.000", 3, "Masuk 07.55, pulang 17.02"))
        rest = self.of(e, "overtime_rest_day")
        self.assertEqual((rest["calc"], self.texts(rest)), ("1 hari × Rp 150.000", [("Jum, 25 Des", "1 hari", "08.00 – 15.00, hari libur")]))

    def test_production_lines(self):
        ops = self.person("C05", "Supir Contoh", pay_type="piece", base_rate=D("0"), default_shift=None)
        me = str(ops.pk)
        PayrollSettings.objects.update(piece_rates=[
            {"label": "Hari truk", "unit": "hari", "rate": "150000", "source": "produksi", "eligible": [me], "ask_tool": True,
             "per_day": {"unit": "trip", "full_from": "2", "short": "half"}},
            {"label": "Jam proyek", "unit": "jam", "rate": "35000", "source": "produksi", "eligible": [me], "period": "calendar",
             "own_rates": {me: "30000"}},
            {"label": "Makan proyek", "unit": "hari", "rate": "25000", "source": "hari_kerja", "eligible": [me],
             "from_codes": ["jam_proyek"], "extra_over": "18"},
            {"label": "Bagi hasil", "unit": "trip", "source": "bagi_hasil", "eligible": [me], "share": "25", "fuel_price": "10000",
             "routes": [{"name": "Kijang", "fare": "400000", "liters": "10"}]}])
        rates = PayrollSettings.objects.get().piece_rates
        from apps.payroll import piece_rates as P
        codes = {r.label: r for r in P.parse_rates(rates)}
        add = lambda label, d, q, **k: ProductionEntry.objects.create(
            organization=self.org, employee=ops, code=codes[label].code, date=d, quantity=D(q), unit=codes[label].entry_unit, **k)
        add("Hari truk", date(2026, 12, 1), "2", tool="BP 1", ref="11", note="catatan rahasia")
        add("Hari truk", date(2026, 12, 2), "1", tool="BP 1")
        add("Hari truk", date(2026, 12, 3), "1", tool="BP 2")
        ProductionDayFix.objects.create(organization=self.org, employee=ops, code=codes["Hari truk"].code, date=date(2026, 12, 3),
                                        value=D("0"), reason="rahasia")
        add("Jam proyek", date(2026, 11, 30), "9")                                                # November's
        add("Jam proyek", date(2026, 12, 4), "20")
        add("Jam proyek", date(2026, 12, 28), "7.5")
        route = codes["Bagi hasil"].routes[0].code
        add("Bagi hasil", date(2026, 12, 7), "3", route=route)
        FuelFill.objects.create(organization=self.org, employee=ops, code=codes["Bagi hasil"].code, date=date(2026, 12, 7),
                                liters=D("20"), price=D("10000"))
        run = self.make()
        self.lock(run)
        e = self.saved(ops)
        self.assertEqual({p["state"] for p in e["earnings"]}, {"ok"})
        truk, jam, makan, bagi = (self.of(e, codes[n].code) for n in ("Hari truk", "Jam proyek", "Makan proyek", "Bagi hasil"))
        self.assertEqual((truk["calc"], self.texts(truk), self.texts(truk, "off")), (
            "1,5 hari × Rp 150.000", [("Sel, 1 Des", "1 hari", "2 trip · BP 1 · No. 11"), ("Rab, 2 Des", "0,5 hari", "1 trip · BP 1")],
            [("Kam, 3 Des", "1 trip · BP 2 (ditentukan HR): tidak dihitung")]))
        self.assertEqual((jam["calc"], [r["day"] for r in jam["rows"]]), ("27,5 jam × Rp 30.000", ["Jum, 4 Des", "Sen, 28 Des"]))
        self.assertIn("1 Des – 31 Des", jam["rule"])
        self.assertEqual(self.texts(makan), [("Jum, 4 Des", "2 hari", "Jam proyek 20 jam"), ("Sen, 28 Des", "1 hari", "Jam proyek 7,5 jam")])
        self.assertEqual((bagi["calc"], bagi["amount"], bagi["rows"][0]["text"]),
                         ("25% × Rp 1.000.000", "250000", "Kijang 3×"))
        self.assertNotIn("rahasia", str(e))
        for hidden in ("1.200.000", "1200000", "200.000", "200000"):                              # G49b: ongkos and solar
            self.assertNotIn(hidden, str(bagi))

    def test_tax_in_one_sentence(self):
        PayrollSettings.objects.update(pph21_enabled=True)
        boss = self.person("C06", "Mahal Contoh", base_rate=D("90000000"), join_date=date(2026, 11, 26))
        self.month(boss, {})
        self.month(self.doni, {})
        run = self.make()
        self.lock(run)
        p = self.of(self.saved(boss), "pph21")
        self.assertEqual((p["state"], p["hint"]), ("ok", "hitungan setahun"))
        self.assertIn("PPh 21 setahun 2026", p["rule"])


class RandomMonths(Base):
    """Random months under random rules: every line is explained, and its dates add up to the rupiah on the slip."""
    ROUNDS = 6

    def test_the_dates_always_add_up(self):
        for seed in range(self.ROUNDS):
            with self.subTest(seed=seed):
                self.one(random.Random(seed))

    def one(self, r):
        PayRun.objects.all().delete()
        AttendanceDay.objects.all().delete()
        LeaveRequest.objects.all().delete()
        MealDecision.objects.all().delete()
        CompanyEvent.objects.all().delete()
        Employee.objects.exclude(pk=self.doni.pk).delete()
        PayrollSettings.objects.update(
            overtime_mode=r.choice(["flat", "flat", "pp35"]), overtime_rounding=r.choice(["exact", "nearest_half", "down_half", "half_down"]),
            meal_rule=r.choice(["none", "overtime_day", "present_day", "late_out", "late_out"]), meal_midnight_extra=r.random() < .6,
            meal_needs_overtime=r.random() < .5, breakfast_allowance=r.choice([D("0"), D("10000")]),
            breakfast_needs_overtime=r.random() < .5, late_fine_per_minute=r.choice([D("500"), D("333.33"), D("0")]),
            late_tolerance_minutes=r.choice([0, 0, 10]), single_tap_half_day=r.random() < .7, daily_divisor=r.choice([25, 26, 30]),
            overtime_source=r.choice(["decision", "spl"]), flat_overtime_hour=r.choice([D("12500"), D("17341.04")]),
            late_rules=r.choice([[], [{"from": None, "late": {"minutes": 60, "halves": r.choice([1, 2])}, "early": {"minutes": 61, "halves": 1}}]]))
        if r.random() < .5:
            CompanyEvent.objects.create(organization=self.org, start=date(2026, 12, 25), end=date(2026, 12, 25), kind="libur", reason="Natal")
        people = [self.doni] + [self.person(f"R{n}", f"Orang {n}", pay_type=r.choice(["monthly", "monthly", "daily"]),
                                            base_rate=D(r.choice(["3250000", "2777777", "150000"])),
                                            fixed_allowance=D(r.choice(["0", "250000"])), attendance_bonus=D(r.choice(["0", "100000"])),
                                            meal_rule=r.choice(["", "", "present_day", "late_out"]), overtime_eligible=r.random() < .8,
                                            join_date=r.choice([date(2025, 1, 6), date(2026, 12, 3)]),
                                            end_date=r.choice([None, None, date(2026, 12, 15)])) for n in range(4)]
        for e in people:
            for n in range(30):
                d, x = START + timedelta(days=n), r.random()
                if d < e.join_date or (e.end_date and d > e.end_date) or (d.isoweekday() == 7 and x < .8) or x < .06:
                    continue
                if x < .12:
                    LeaveRequest.objects.create(organization=self.org, employee=e, kind=r.choice(["annual", "unpaid", "sick"]),
                                                start_date=d, end_date=d, days=1, status="approved", source="hr")
                    if r.random() < .7:
                        continue
                start = r.choice([(7, 55)] * 6 + [(6, 40), (8, 4), (8, 27, 31), (9, 45), None])
                out = r.choice([(17, 3)] * 5 + [(16, 20, 15), (14, 5), (18, 40), (19, 0), (21, 47, 9), (24, 0), (25, 13), None])
                if not start and not out:
                    continue
                k = {"waive_late": True} if r.random() < .1 else {}
                day = self.day(e, d, start, out, r.choice([None, None, 60, 127, 240]) if out and out[0] > 17 else None, **k)
                if r.random() < .04:
                    AttendanceDay.objects.filter(pk=day.pk).update(decision="rejected")
                if r.random() < .05:
                    AttendanceDay.objects.filter(pk=day.pk).update(half_day_leave=r.choice(["unpaid", "paid"]))
                if r.random() < .08:
                    n2 = r.choice([0, 1, 2])
                    MealDecision.objects.create(organization=self.org, employee=e, date=d, count=n2, note="x",
                                                paid_by="" if n2 else r.choice(["supervisor", "customer", "other"]))
        run = self.make()
        PayRunLine.objects.filter(net__lt=0).update(override={"unpaid_days": "0", "late_minutes": "0"})
        self.lock(run)
        lines = list(run.lines.select_related("employee"))
        self.assertEqual(SlipExplanation.objects.count(), len(lines))
        for line in lines:
            e = X.read(line)
            self.assertIsNotNone(e)
            for p in e["earnings"] + e["deductions"]:
                self.assertEqual(p["state"], "ok", (line.employee.full_name, line.employee.pay_type, p, line.auto))
                money = [D(x["amount"]) for x in p["rows"] if x["amount"] is not None]
                if money:
                    self.assertEqual(sum(money), D(p["amount"]), p)
                    self.assertGreater(min(money), 0, p)
                dates = {x["date"] for x in p["rows"]}
                self.assertFalse(dates & {x["date"] for x in p["off"]} if p["code"] in ("meal", "overtime") else set(), p)
