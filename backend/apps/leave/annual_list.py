# =============================================================================
# === backend/apps/leave/annual_list.py ===
# =============================================================================
"""
G41c (23 Des 2026) — Cuti & Izin → «Sisa cuti»: everyone's cuti tahunan on one page, and for one worker where the
number comes from (Anthony: "Joko has 12 days, but I can't see where it comes from").

  rows(org, today)            one row a worker: what is left today, and (a rule still coming) what he has on its
                              first day
  ledger(employee, today)     the lines behind the number: + days given, − days taken, − days gone, = left today
  workbook(org, today)        the same rows as an Excel file (Unduh Excel); no NIK, NPWP, bank or rupiah

Nothing is stored: every number comes from services.annual_balance / annual_book, the same count the phone, the
form and the slip use, so the page can never show another number than the rest of SeeGaji.
"""
from datetime import date as Date, timedelta
from io import BytesIO

from django.db.models import Q

from apps.attendance.models import AttendanceDay
from apps.employees.models import Employee

from . import annual, rules
from .annual_book import company_rules, num, open_books
from .models import HalfDayRequest, LeaveRequest
from .services import (ACTIVE, annual_balance, annual_used, collective_dates, leave_dates, tidy_days, took_long_rest,
                       zeroed_on)

MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def short(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def people(org, on):
    """Everyone active on that day (not who left before it)."""
    return (Employee.objects.filter(organization=org, status=Employee.Status.ACTIVE)
            .filter(Q(end_date__isnull=True) | Q(end_date__gte=on))
            .select_related("default_shift", "organization").order_by("full_name"))


def who(e):
    return {"id": str(e.pk), "employee_no": e.employee_no, "full_name": e.full_name,
            "join_date": e.join_date.isoformat() if e.join_date else None}


def coming_of(company, today):
    """The first rule when it has not started yet (its first day is still ahead), else None."""
    return company[0] if company and annual.begin(company[0]) > today else None


def _not_yet(b, today):
    earned = b.get("earned", b["entitled"])
    return Date.fromisoformat(b["from_date"]) > today and not earned and not b.get("jars")


def _short_balance(b, today):
    return {"left": tidy_days(b["left"]), "jars": b.get("jars", []), "next": b.get("next"),
            "needs_opening": b["needs_opening"], "not_yet": _not_yet(b, today)}


def rows(org, today):
    company = company_rules(org)
    coming = coming_of(company, today)
    staff = list(people(org, today))
    now = open_books(org, staff, today)                                  # {} while no rule is in force today
    starts = annual.begin(coming) if coming else None
    later = open_books(org, staff, starts) if coming else {}
    out = []
    for e in staff:
        b = now[e.pk].balance(today) if e.pk in now else annual_balance(e, today)
        row = {"employee": who(e), "mode": b["mode"], "year": b["year"], "used": tidy_days(b["used"]),
               "booked": tidy_days(b.get("booked", 0)), "from_date": b["from_date"],
               "zeroed_on": b.get("zeroed_on"), "long_rest_year": b["long_rest_year"], **_short_balance(b, today)}
        if e.pk in later:
            row["coming"] = _short_balance(later[e.pk].balance(starts), starts)
        out.append(row)
    return {"success": True, "today": today.isoformat(), "rows": out,
            "coming": ({"date": starts.isoformat(), "zero": coming.zero_before} if coming else None)}


# ── the lines behind one number ─────────────────────────────────────────────────────────────────────────────

def _line(day, days, text, kind, today):
    return {"date": day.isoformat() if day else None, "days": None if days is None else tidy_days(days),
            "text": text, "kind": kind, "later": bool(day and day > today)}


def _period(a, b):
    return short(a) if a == b else f"{short(a)} – {short(b)}"


def _old_lines(e, today, until):
    """The old count of today's year (12 days a year), up to `until` (the first day of the rule, or never)."""
    year, out = today.year, []
    if took_long_rest(e, year):
        return [_line(Date(year, 1, 1), None, f"Tahun {year} ada istirahat panjang: tidak ada cuti tahunan "
                      "(Pasal 118 ayat 4).", "info", today)], 0
    earned = rules.annual_entitlement(e.join_date, today)
    if earned:
        one = rules.one_year_after(e.join_date)
        start = one if one.year == year else Date(year, 1, 1)
        out.append(_line(start, earned, f"Cuti {year}: 12 hari setiap 1 Januari (aturan lama)" if start.month == 1
                         and start.day == 1 else f"Cuti {year}: sudah 12 bulan bekerja", "add", today))
    listed = 0
    for l in LeaveRequest.objects.filter(employee=e, kind=rules.ANNUAL, status__in=ACTIVE,
                                         start_date__year=year).order_by("start_date"):
        if until is not None and l.start_date >= until:
            continue
        days = l.days
        if until is not None and l.end_date >= until:                    # the days from the rule on go to the jars
            days = len([d for d in leave_dates(e, l.start_date, l.end_date)[:l.days] if d < until])
        wait = " · menunggu persetujuan" if l.status == LeaveRequest.Status.PENDING else ""
        out.append(_line(l.start_date, -days, f"Cuti tahunan {_period(l.start_date, l.end_date)}{wait}", "use", today))
        listed += days
    halves = AttendanceDay.objects.filter(employee=e, date__year=year, half_day_leave="paid")
    waiting = HalfDayRequest.objects.filter(employee=e, date__year=year, kind=HalfDayRequest.Kind.PAID,
                                            status=HalfDayRequest.Status.PENDING)
    for d in halves.order_by("date").values_list("date", flat=True):
        if until is None or d < until:
            out.append(_line(d, -0.5, "½ hari cuti", "use", today))
            listed += 0.5
    for d in waiting.order_by("date").values_list("date", flat=True):
        if until is None or d < until:
            out.append(_line(d, -0.5, "½ hari cuti · menunggu persetujuan", "use", today))
            listed += 0.5
    for d in collective_dates(e, year):
        if until is None or d < until:
            out.append(_line(d, -1, "Cuti bersama (memotong cuti tahunan)", "use", today))
            listed += 1
    rest = tidy_days(annual_used(e, year) - listed)
    if rest:                                                             # never let the lines and the total differ
        out.append(_line(today, -rest, "Lainnya", "use", today))
    return out, earned


def _book_lines(book, today, upto, zero):
    """The jars: days given, days taken, days gone, from the rule's first day to `upto` (+ the next day coming)."""
    first = annual.begin(book.rules[0])
    lots = book.lots(max(today, upto))
    out = []
    if zero:
        out.append(_line(first - timedelta(days=1), None, f"Sebelum {short(first)}: sisa lama tidak dibawa "
                         "(mulai dari 0 untuk semua)", "info", today))
    shown = [l for l in lots if l.day <= upto]
    nxt = next((l for l in lots if l.day > upto), None)
    for l in shown + ([nxt] if nxt else []):
        what = f"Saldo awal cuti {l.jar}" if l.day < first else f"Cuti {l.jar}"
        out.append(_line(l.day, l.days, f"{what} · berlaku s/d {short(l.until)}", "add", today))
    ids = {str(x) for x in LeaveRequest.objects.filter(employee=book.employee).values_list("pk", flat=True)}
    groups = []
    for d, n, ref in book.entries:
        key = str(ref) if ref is not None else None
        if key in ids and groups and groups[-1][0] == key:
            groups[-1][2] += n
            groups[-1][3] = d
            continue
        groups.append([key, d, n, d])
    for key, a, n, b in groups:
        if key in ids:
            text = f"Cuti tahunan {_period(a, b)}"
        elif key == "collective":
            text = "Cuti bersama (memotong cuti tahunan)"
        elif key is None:
            text = "½ hari cuti"
        else:
            text = "½ hari cuti · menunggu persetujuan"
        out.append(_line(a, -n, text, "use", today))
    uses = book.uses()
    for until in sorted({l.until for l in shown if l.until < today}):
        c = annual.count(lots, uses, on=until)
        gone = sum(left for l, left in zip(lots, c.left) if l.until == until and l.day <= until)
        if gone:
            jars = sorted({l.jar for l in lots if l.until == until})
            out.append(_line(until, -gone, f"Hangus: cuti {', '.join(map(str, jars))} berlaku s/d {short(until)}",
                             "lost", today))
    return out


ORDER = {"info": 0, "add": 1, "use": 2, "lost": 3, "total": 4}


def ledger(e, today):
    company = company_rules(e.organization)
    starts = annual.begin(company[0]) if company else None
    zero = bool(company) and company[0].zero_before
    b = annual_balance(e, today)
    lines = []
    if starts is None or today < starts:                                 # the old count runs today
        old, earned = _old_lines(e, today, starts)
        lines += old
        z = zeroed_on(e, today) if earned else None                     # G41c-2: nothing to drop for a new worker
        if z:
            gone = tidy_days(max(0, earned - annual_used(e, today.year)))
            lines.append(_line(z, -gone if gone else None, f"Sisa {today.year} tidak dibawa: aturan baru «Mulai dari "
                               f"0» (berlaku sejak {short(z)})", "lost", today))
        if starts is not None:
            book = open_books(e.organization, [e], starts).get(e.pk)
            if book is not None:
                later = _book_lines(book, today, starts, False)
                if zero and not z and earned:
                    later.insert(0, _line(starts - timedelta(days=1), None, f"Sisa {today.year} tidak dibawa: aturan "
                                          "baru «Mulai dari 0»", "lost", today))
                lines += [x for x in later if x["kind"] != "use" or x["later"]]
    else:
        book = open_books(e.organization, [e], today).get(e.pk)
        lines += _book_lines(book, today, today, zero)
    booked = tidy_days(b.get("booked", 0))
    total = (f"Sisa hari ini (sudah dikurangi {num(booked)} hari yang dipesan)" if booked
             else "Sisa hari ini")
    lines.append(_line(today, b["left"], total, "total", today))
    lines.sort(key=lambda x: (x["later"], x["date"] or "", ORDER[x["kind"]]))
    head = annual_balance(e, starts) if starts is not None and today < starts else None
    return {"success": True, "today": today.isoformat(), "employee": who(e), "left": tidy_days(b["left"]),
            "from_date": b["from_date"], "zeroed_on": b.get("zeroed_on"), "needs_opening": b["needs_opening"],
            "jars": b.get("jars", []), "next": b.get("next"), "not_yet": _not_yet(b, today),
            "coming": ({"date": starts.isoformat(), **_short_balance(head, starts)} if head else None),
            "lines": lines}


# ── Unduh Excel ──────────────────────────────────────────────────────────────────────────────────────────────

def _jars_text(r):
    if r["needs_opening"]:
        return "Saldo awal belum diisi"
    if r["not_yet"]:
        return "Belum 12 bulan"
    return "; ".join(f"cuti {j['year']}: {num(j['left'])} hari s/d {short(Date.fromisoformat(j['until']))}"
                     for j in r["jars"]) or ""


def workbook(org, today):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    data = rows(org, today)
    wb = Workbook()
    ws = wb.active
    ws.title = "Sisa cuti"
    coming = data["coming"]
    ws.append([f"Sisa cuti tahunan per {short(today)}", "", "", "", "", "", "", "", ""])
    ws.append([])
    head = ["No. karyawan", "Nama", "Mulai bekerja", "Sisa hari ini", "Rincian", "Dipakai tahun ini", "Dipesan",
              *([f"Sisa pada {short(Date.fromisoformat(coming['date']))}"] if coming else []), "Hari berikutnya",
              "Catatan"]
    ws.append(head)
    for c in ws[3]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="013D5A")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws["A1"].font = Font(bold=True, size=13)
    for r in data["rows"]:
        e = r["employee"]
        nxt = r["coming"]["next"] if coming and r.get("coming") else r["next"]
        note = []
        if r["not_yet"]:
            note.append(f"Cuti tahunan mulai {short(Date.fromisoformat(r['from_date']))}")
        if r["long_rest_year"]:
            note.append("Tahun ini istirahat panjang")
        ws.append([e["employee_no"], e["full_name"],
                   Date.fromisoformat(e["join_date"]) if e["join_date"] else None, r["left"],
                   _jars_text(r) if r["mode"] == "jar" else ("Belum 12 bulan" if r["not_yet"]
                   else f"Sisa {r['year']}: 0 sejak {short(Date.fromisoformat(r['zeroed_on']))} (aturan baru)"
                   if r["zeroed_on"] else f"cuti {r['year']}"),
                   r["used"], r["booked"],
                   *([r["coming"]["left"] if r.get("coming") else None] if coming else []),
                   f"+{num(nxt['days'])} pada {short(Date.fromisoformat(nxt['date']))}" if nxt else "",
                   "; ".join(note)])
        ws.cell(ws.max_row, 3).number_format = "DD-MM-YYYY"
    for col, w in zip("ABCDEFGHIJ", (14, 28, 14, 13, 38, 16, 10, 18, 22, 40)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "C4"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
