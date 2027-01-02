# =============================================================================
# === backend/apps/attendance/holidays.py ===
# =============================================================================
"""
G45-5a (29 Des 2026) — what a company does with the official holidays (public_holidays.py).

A holiday is LIBUR or MASUK. Libur = a «Kejadian: Libur» on that date; there is no second kind of day off, so payroll,
leave, the recap and the slip need nothing new. HolidayDecision only remembers the answer:
  libur   decision.event = the Kejadian (one made here, or one HR had entered by hand, which is used as it is)
  masuk   decision.works = True, no Kejadian
  none    not decided yet. A national holiday without an answer is what missing() warns about.
What the payroll really does always wins on the screen: a Kejadian covering the date shows as Libur whatever was
answered, and deleting the Kejadian deletes the answer, so the reminder comes back.

Locked payrolls never change (the rule of Kejadian). Draft payrolls holding a changed date are recalculated.
"""
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record_audit
from apps.employees.models import Employee
from apps.sites.models import Site

from . import public_holidays as P
from .coverage import unreached                                                            # G55
from .day_status import Status
from .event_views import _recount, event_json
from .exemption_views import _d, _locked
from .exemptions import locked_hit
from .models import CompanyEvent, HolidayDecision

LIBUR, MASUK = "libur", "masuk"
WORDS = {LIBUR: "Libur", MASUK: "Masuk", None: "(belum dipilih)"}
DAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]


class HolidayError(ValueError):
    """problems: [{"key", "message"}]: what HR reads per holiday. Nothing was saved."""

    def __init__(self, problems):
        super().__init__(problems[0]["message"])
        self.problems = problems


def _libur_events(org, start, end):
    return list(CompanyEvent.objects.filter(organization=org, kind=CompanyEvent.Kind.HOLIDAY, start__lte=end, end__gte=start)
                .prefetch_related("sites", "employees").select_related("created_by").order_by("-everyone", "created_at"))


class Book:
    """One company's answers for a range of dates."""

    def __init__(self, org, start, end):
        self.org = org
        self.decisions = {x.key: x for x in HolidayDecision.objects.filter(
            organization=org, key__gte=start.isoformat(), key__lte=end.isoformat())
            .select_related("event").prefetch_related("event__sites", "event__employees")}
        self.events = _libur_events(org, start, end)
        self.locked = _locked(org)

    def event_of(self, h):
        """The Kejadian that makes this holiday a day off: the one on its date, else the one chosen for it (HR may have
        moved that to another date)."""
        x = self.decisions.get(h.key)
        if x is not None and x.event_id and x.event.start <= h.date <= x.event.end:
            return x.event
        return next((e for e in self.events if e.start <= h.date <= e.end), None) or (x.event if x is not None else None)

    def choice(self, h):
        if self.event_of(h) is not None:
            return LIBUR
        return MASUK if h.key in self.decisions else None

    def is_locked(self, day):
        return locked_hit([(day, day)], self.locked)

    def row(self, h):
        event, hit = self.event_of(h), self.is_locked(h.date)
        return {"key": h.key, "date": h.date.isoformat(), "day": DAYS[h.date.weekday()], "name": h.name, "kind": h.kind,
                "kind_label": P.KIND_LABELS[h.kind], "choice": self.choice(h),
                "suggested": LIBUR if h.kind == P.NATIONAL else MASUK,
                "event": event_json(event) if event is not None else None,
                "moved": bool(event is not None and not event.start <= h.date <= event.end),
                "locked": hit[2] if hit else ""}


def year_payload(org, year):
    from datetime import date
    first, last = date(year, 1, 1), date(year, 12, 31)
    book = Book(org, first, last)
    rows = [book.row(h) for h in P.of_year(year)]
    used = {r["event"]["id"] for r in rows if r["event"]}
    return {"year": year, "years": list(P.YEARS), "source": P.source(year), "rows": rows,
            "own": [event_json(e) for e in sorted(book.events, key=lambda e: e.start) if str(e.pk) not in used]}


# ── the reminder ──

def missing(org, start, end, today=None):
    """National holidays in start..end nobody decided about, outside locked payrolls. -> [(Holiday, facts or None)]
    facts: {"absent": people marked Tidak hadir who are paid by the day or month, "worked": people who tapped,
    "no_data": people the machine file hasn't reached (G55): nobody knows yet, so they are not "absent"};
    None = the day hasn't been yet."""
    today = today or timezone.localdate()
    book = Book(org, start, end)
    open_ = [h for h in P.between(start, end) if h.kind == P.NATIONAL and book.choice(h) is None and not book.is_locked(h.date)]
    return [(h, day_facts(org, h.date) if h.date <= today else None) for h in open_]


def day_facts(org, day):
    from apps.payroll.payrun import _days_by_employee, employees_in_period
    from .review import evaluate, evaluate_missing, leaves_between, night_context
    people = list(employees_in_period(org, day, day))
    ids = [e.id for e in people]
    days, leaves, ctx = _days_by_employee(org, day, day, ids), leaves_between(org.id, day, day), night_context(org.id, ids, day, day)
    now, gone, worked = timezone.now(), set(), 0
    for emp in people:
        row, leave = days.get(emp.id, {}).get(day), leaves.get((emp.id, day), "")
        r = evaluate(row, now, leave=leave, ctx=ctx) if row else evaluate_missing(emp, day, now, leave=leave, ctx=ctx)
        worked += bool(r.first_in or r.last_out)
        if r.status == Status.ABSENT and emp.pay_type != Employee.PayType.PIECE:
            gone.add(emp.id)
    waiting = unreached(org, day, gone, timezone.localdate()) if gone else set()               # G55
    return {"absent": len(gone - waiting), "worked": worked, "no_data": len(waiting)}


def missing_payload(org, start, end):
    return [{"key": h.key, "date": h.date.isoformat(), "day": DAYS[h.date.weekday()], "name": h.name,
             **(facts or {"absent": None, "worked": None, "no_data": None})} for h, facts in missing(org, start, end)]


# ── deciding ──

def _who(org, w):
    """{"everyone", "site_ids", "employee_ids"} -> (everyone, sites, people) or a plain message."""
    if w is None or w.get("everyone", True):
        return True, [], []
    site_ids, people_ids = set(w.get("site_ids") or []), set(w.get("employee_ids") or [])
    sites = list(Site.objects.filter(organization=org, pk__in=site_ids))
    people = list(Employee.objects.filter(organization=org, pk__in=people_ids))
    if len(sites) != len(site_ids) or len(people) != len(people_ids):
        return "Ada lokasi atau karyawan yang tidak ditemukan di perusahaan ini."
    if not sites and not people:
        return "Pilih minimal satu lokasi atau satu karyawan, atau pilih Semua karyawan."
    return False, sites, people


def _same_who(event, everyone, sites, people):
    return event.everyone == everyone and (everyone or (
        {s.pk for s in event.sites.all()} == {s.pk for s in sites} and {e.pk for e in event.employees.all()} == {e.pk for e in people}))


def decide(org, actor, answers):
    """
    answers: {key: {"choice": "libur" | "masuk", "who": {...} or None}}. All or nothing (HolidayError).
    -> {"changed": n, "recalculated": [payroll names]}
    """
    from apps.organizations.models import Organization
    with transaction.atomic():
        Organization.objects.select_for_update().get(pk=org.pk)                    # two people saving at once: in turn
        found = [(k, P.by_key(k)) for k in sorted(answers)]
        unknown = [{"key": k, "message": f"{k}: tidak ada di daftar hari libur."} for k, h in found if h is None]
        if unknown:
            raise HolidayError(unknown)
        if not found:
            return {"changed": 0, "recalculated": []}
        book = Book(org, found[0][1].date, found[-1][1].date)
        problems, changes, touched = [], [], []
        for key, h in found:
            got = _one(org, actor, book, h, answers[key])
            if isinstance(got, str):
                problems.append({"key": key, "message": got})
                continue
            if got:
                changes.append(got[0])
                touched += got[1]
        if problems:
            raise HolidayError(problems)                                           # rolls everything back
        for start, end in touched:
            _recount(org, (start, end))                                            # a day off isn't a leave day
        if changes:
            record_audit(organization=org, actor=actor, action="attendance.holidays", target=org, changes=changes,
                         summary=f"Hari libur: {len(changes)} dipilih" if len(changes) > 1 else
                         f"Hari libur: {changes[0]['label']} {changes[0]['before']} -> {changes[0]['after']}")
        return {"changed": len(changes), "recalculated": _recalculate(org, touched)}


def _one(org, actor, book, h, answer):
    """-> None (nothing to do), a message, or (change for the log, [changed ranges])."""
    title, choice = f"{h.name} ({_d(h.date)})", answer["choice"]
    was, event, x = book.choice(h), book.event_of(h), book.decisions.get(h.key)
    who = _who(org, answer.get("who")) if choice == LIBUR else None
    if isinstance(who, str):
        return f"{title}: {who}"
    save = lambda **f: HolidayDecision.objects.update_or_create(
        organization=org, key=h.key, defaults={"event": None, "works": False, "decided_by": actor, **f})
    line = lambda before, after: {"key": h.key, "label": title, "before": before, "after": after}
    paid = lambda day: (lambda hit: hit and f"{title}: {hit[2]} sudah dikunci dan dibayar seperti ini. Buka kunci payroll dulu.")(
        book.is_locked(day))
    by_hand = lambda: (f"{title} ada di Kejadian «{event.reason}» ({_d(event.start)} s/d {_d(event.end)}). "
                       f"Ubah di Absensi → Kejadian.")
    if choice == MASUK:
        if event is None:
            if x is None:
                save(works=True)
                return line(WORDS[was], WORDS[MASUK]), []
            return None
        if x is None or x.event_id != event.pk or event.start != event.end:
            return by_hand()                                                       # not made here, or longer than this day
        if paid(event.start):
            return paid(event.start)
        day = event.start
        event.delete()                                                             # takes the old answer with it
        save(works=True)
        return line(WORDS[was], WORDS[MASUK]), [(day, day)]
    everyone, sites, people = who
    if event is None:
        if paid(h.date):
            return paid(h.date)
        event = CompanyEvent.objects.create(organization=org, created_by=actor, start=h.date, end=h.date,
                                            kind=CompanyEvent.Kind.HOLIDAY, reason=h.name, everyone=everyone,
                                            collective_leave=h.kind == P.COLLECTIVE)
        event.sites.set(sites)
        event.employees.set(people)
        save(event=event)
        return line(WORDS[was], f"Libur · {event_json(event)['who']}"), [(h.date, h.date)]
    before, ranges = event_json(event)["who"], []
    if answer.get("who") is not None and not _same_who(event, everyone, sites, people):
        if event.start != event.end:
            return by_hand()
        if paid(event.start):
            return paid(event.start)
        event.everyone = everyone
        event.save(update_fields=["everyone", "updated_at"])
        event.sites.set(sites)
        event.employees.set(people)
        event = CompanyEvent.objects.prefetch_related("sites", "employees").get(pk=event.pk)
        ranges = [(event.start, event.end)]
    if x is None or x.event_id != event.pk:
        save(event=event)                                                          # a Kejadian HR had entered: remembered
    return (line(f"Libur · {before}", f"Libur · {event_json(event)['who']}"), ranges) if ranges else None


def _recalculate(org, ranges):
    from django.db.models import Q
    from apps.payroll.models import PayRun
    from apps.payroll.payrun import calculate_run
    if not ranges:
        return []
    cover = Q()
    for start, end in ranges:
        cover |= Q(period_start__lte=end, period_end__gte=start)
    names = []
    for run in PayRun.objects.filter(cover, organization=org).exclude(status=PayRun.Status.LOCKED).order_by("period_start"):
        calculate_run(run)
        names.append(run.name)
    return names
