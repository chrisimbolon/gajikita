"""
G53 (1 Jan 2027) — people WITHOUT a shift: an evening tap followed by a tap the next morning is one working day
("join", the default and what SeeGaji always did) or two days ("split"), as the company chose.
Everything else must stay exactly as it was: OLD below is the pairing of 31 Des 2026, kept here to compare with.
"""
import random
from datetime import date, datetime, time, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.attendance.fingerprint import DOUBLE_TAP, MAX_SESSION, Session, _drop_short_outs, make_sessions, overnight_sessions
from apps.attendance.models import AttendanceDay, AttendanceSettings, ClockEvent
from apps.authentication.models import CustomUser
from apps.core.models import AuditEntry
from apps.employees.models import Employee
from apps.organizations.models import Organization, OrganizationMembership
from apps.sites.models import Shift

IMPORT, SETTINGS = "/api/hr/attendance/fingerprint/import/", "/api/hr/attendance/settings/"


def dt(s):
    return datetime.fromisoformat(s)


def old(punch_times):
    taps, sessions = [], []
    for t in sorted(set(punch_times)):
        if not (taps and t - taps[-1] <= DOUBLE_TAP):
            taps.append(t)
    for t in taps:
        s = sessions[-1] if sessions else None
        if s is not None and t - s.clock_in <= MAX_SESSION:
            if s.clock_out is not None:
                s.ignored.append(s.clock_out)
            s.clock_out = t
            s.taps += 1
        else:
            sessions.append(Session(work_date=t.date(), clock_in=t))
    return _drop_short_outs(sessions)


def month(rng):
    """A random month of taps: day work, night work, overtime past midnight, forgotten, double and stray taps."""
    out, d = [], datetime(2026, 11, 1)
    for i in range(30):
        day, kind = d + timedelta(days=i), rng.random()
        m = lambda a, b: day + timedelta(minutes=rng.randint(a * 60, b * 60))
        if kind < .15:
            continue
        pair = [m(18, 20), m(29, 32)] if kind < .3 else [m(6, 9), m(23, 28)] if kind < .4 else [m(5, 12), m(14, 21)]
        pair = [t for t in pair if rng.random() > .12]
        if pair and rng.random() < .1:
            pair.append(pair[0] + timedelta(minutes=rng.randint(1, 90)))
        out += pair
    return out


# day work 07:00 - 15:00; the morning tap of 23 Nov was forgotten
FORGOT = [dt(f"2026-11-{x}") for x in ("21 06:10", "21 15:01", "23 15:00", "24 06:21", "24 15:02", "25 05:42", "25 15:00",
                                       "26 05:21", "26 15:03")]


class PairingTests(SimpleTestCase):
    def test_join_is_exactly_the_old_rule(self):
        rng = random.Random(53)
        for n in range(1500):
            taps = month(rng)
            self.assertEqual(make_sessions(taps), old(taps), n)

    def test_with_a_shift_the_setting_does_nothing(self):
        rng = random.Random(54)
        for n in range(1500):
            taps, start = month(rng), rng.choice([time(7), time(8), time(12), time(19)])
            self.assertEqual(make_sessions(taps, start, "123456", split_overnight=True), make_sessions(taps, start, "123456"), n)

    def test_one_forgotten_morning_tap_no_longer_moves_the_days_after_it(self):
        joined, split = make_sessions(FORGOT), make_sessions(FORGOT, split_overnight=True)
        self.assertEqual([s.work_date.day for s in joined], [21, 23, 24, 25, 26])
        self.assertEqual(joined[1].clock_out, dt("2026-11-24 06:21"))                       # wrong, and now shown
        self.assertEqual([s.work_date for s in overnight_sessions(joined)], [date(2026, 11, d) for d in (23, 24, 25)])
        self.assertEqual([(s.work_date.day, f"{s.clock_in:%H:%M}", s.clock_out and f"{s.clock_out:%H:%M}") for s in split],
                         [(21, "06:10", "15:01"), (23, "15:00", None), (24, "06:21", "15:02"), (25, "05:42", "15:00"),
                          (26, "05:21", "15:03")])
        self.assertEqual(len(overnight_sessions(split)), 1)

    def test_a_working_day_that_disappeared_comes_back(self):
        taps = FORGOT[:-1]                                                                   # 26 Nov: only 05:21
        self.assertEqual([s.work_date.day for s in make_sessions(taps)], [21, 23, 24, 25])
        self.assertEqual([s.work_date.day for s in make_sessions(taps, split_overnight=True)], [21, 23, 24, 25, 26])

    def test_overtime_past_midnight_stays_one_day(self):
        taps = [dt("2026-11-03 10:00"), dt("2026-11-04 01:30"), dt("2026-11-04 10:00"), dt("2026-11-05 01:59")]
        self.assertEqual(make_sessions(taps, split_overnight=True), make_sessions(taps))
        self.assertEqual(overnight_sessions(make_sessions(taps)), [])

    def test_split_keeps_every_date_and_never_joins_evening_to_morning(self):
        rng = random.Random(55)
        for n in range(1500):
            taps = month(rng)
            sessions = make_sessions(taps, split_overnight=True)
            kept = {t for s in sessions for t in (s.clock_in, s.clock_out, *s.ignored) if t}
            for d in {t.date() for t in kept if t.time() >= time(5)}:
                self.assertIn(d, {s.work_date for s in sessions}, n)
            for s in sessions:
                self.assertFalse(s.clock_out and s.clock_out.date() > s.work_date and s.clock_out.time() >= time(5), n)


class ImportTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="PT Contoh")
        self.hr = CustomUser.objects.create_user(email="hr@contoh.id", password="Pass-12345!", full_name="Hr Contoh")
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role="owner")
        self.client.force_authenticate(self.hr)
        self.shift = Shift.objects.create(organization=self.org, name="Pagi", start_time="07:00", end_time="15:00", working_days="123456")
        person = lambda no, name, shift=None: Employee.objects.create(
            organization=self.org, employee_no=f"C-{no}", full_name=name, join_date=date(2025, 1, 6), fingerprint_id=str(no), default_shift=shift)
        self.free, self.fixed = person(7, "Eko"), person(8, "Sari", self.shift)

    def send(self, commit="0", taps=FORGOT):
        text = "ID;Nama;Waktu\n" + "".join(f"{no};{name};{t:%d/%m/%Y %H:%M}\n" for no, name in ((7, "Eko"), (8, "Sari")) for t in taps)
        r = self.client.post(IMPORT, {"file": SimpleUploadedFile("nov.csv", text.encode()), "commit": commit}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def choose(self, value):
        return self.client.patch(SETTINGS, {"no_shift_overnight": value}, format="json")

    def events(self, emp):
        return list(ClockEvent.objects.filter(employee=emp).order_by("occurred_at").values_list("day__date", "kind", "occurred_at"))

    def test_nothing_chosen_means_join_and_the_preview_says_so(self):
        self.assertFalse(AttendanceSettings.objects.filter(organization=self.org).exists())
        data = self.send()
        self.assertEqual(data["overnight"], {"mode": "join", "total": 3, "people": [
            {"full_name": "Eko", "dates": ["2026-11-23", "2026-11-24", "2026-11-25"]}]})          # Sari has a shift
        self.assertEqual(self.client.get(SETTINGS).data["settings"]["no_shift_overnight"], "join")
        self.assertEqual(self.client.get(SETTINGS).data["settings"]["without_shift"], 1)

    def test_another_company_s_choice_never_reaches_this_one(self):
        other = Organization.objects.create(name="PT Lain")
        AttendanceSettings.objects.create(organization=other, no_shift_overnight="split")
        before = self.send()
        self.assertEqual((before["overnight"]["mode"], before["overnight"]["total"]), ("join", 3))
        self.choose("split")
        AttendanceSettings.objects.filter(organization=other).update(no_shift_overnight="join")
        self.assertEqual(self.send()["overnight"]["mode"], "split")

    def test_a_night_shift_is_known_so_nothing_is_asked(self):
        night = Shift.objects.create(organization=self.org, name="Malam", start_time="19:00", end_time="07:00", working_days="1234567")
        Employee.objects.update(default_shift=night)
        taps = [dt("2026-11-03 18:55"), dt("2026-11-04 07:02"), dt("2026-11-04 18:50"), dt("2026-11-05 07:05")]
        for value in ("join", "split"):
            self.choose(value)
            data = self.send(taps=taps)
            self.assertEqual((data["overnight"]["total"], data["totals"]["new_days"]), (0, 4), value)

    def test_split_changes_only_the_person_without_a_shift(self):
        self.send("1")
        sari, eko = self.events(self.fixed), self.events(self.free)
        ClockEvent.objects.all().delete()
        AttendanceDay.objects.all().delete()
        self.assertEqual(self.choose("split").status_code, 200)
        data = self.send("1")
        self.assertEqual(data["overnight"], {"mode": "split", "total": 1, "people": [{"full_name": "Eko", "dates": ["2026-11-23"]}]})
        self.assertEqual(self.events(self.fixed), sari)
        self.assertNotEqual(self.events(self.free), eko)
        self.assertEqual(sorted({d.day for d, _, _ in self.events(self.free)}), [21, 23, 24, 25, 26])
        self.assertEqual(self.send()["totals"]["new_days"], 0)

    def test_changing_the_setting_never_touches_saved_days_or_stores_a_tap_twice(self):
        self.send("1")
        before = (self.events(self.free), self.events(self.fixed))
        for value in ("split", "join", "split"):
            self.choose(value)
            self.assertEqual((self.events(self.free), self.events(self.fixed)), before)
            data = self.send("1")
            self.assertEqual((data["applied"], data["overnight"]["total"]), ({"events": 0, "days": 0}, 0), value)
        self.assertEqual((self.events(self.free), self.events(self.fixed)), before)

    def test_locked_days_stay_locked(self):
        for d in (23, 24, 25, 26):
            AttendanceDay.objects.create(organization=self.org, employee=self.free, date=date(2026, 11, d), is_locked=True)
        self.choose("split")
        self.assertEqual(self.send("1")["overnight"]["total"], 0)
        self.assertEqual({d.day for d, _, _ in self.events(self.free)}, {21})

    def test_the_setting_is_checked_audited_and_kept_apart(self):
        for bad in ("", None, "dua", True, ["split"], {"a": 1}):
            self.assertEqual(self.choose(bad).status_code, 400, bad)
        self.choose("split")
        self.choose("split")
        self.assertEqual(AuditEntry.objects.filter(organization=self.org, action="attendance.settings").count(), 1)
        r = self.client.patch(SETTINGS, {"phone_clock": False}, format="json").data["settings"]
        self.assertEqual((r["phone_clock"], r["no_shift_overnight"]), (False, "split"))
        other = Organization.objects.create(name="PT Lain")
        self.assertEqual(AttendanceSettings.for_org(other).no_shift_overnight, "join")
