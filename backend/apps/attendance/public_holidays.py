# =============================================================================
# === backend/apps/attendance/public_holidays.py ===
# =============================================================================
"""
G45-5a (29 Des 2026) — the official Indonesian holidays, so HR doesn't have to remember them. Pure: no Django.

DKCB, 25 Des 2026: nobody had entered Christmas under Kejadian, so everybody who stayed home was "Tidak hadir".

  NATIONAL ("nasional")   hari libur nasional: suggested as Libur
  COLLECTIVE ("bersama")  cuti bersama: the company chooses, suggested as Masuk
Nothing here changes anybody's day by itself: a company decides per holiday (holidays.py), and a day off is always a
«Kejadian: Libur» (company_events.py), the one place payroll, leave and the recap already read.

EVERY YEAR the SKB 3 Menteri comes out around September: add the year below, check it against the decree itself and
one more source, and run tests/test_g45_5a.py (it knows the counts the decree names). When the government moves a date
later, HR changes that Kejadian; correct the list here too.
"""
from dataclasses import dataclass
from datetime import date as Date

NATIONAL, COLLECTIVE = "nasional", "bersama"
KIND_LABELS = {NATIONAL: "Libur nasional", COLLECTIVE: "Cuti bersama"}


@dataclass(frozen=True)
class Holiday:
    date: Date
    name: str
    kind: str

    @property
    def key(self):
        """How a company's decision remembers this holiday: its official date."""
        return self.date.isoformat()


# year -> (source, national [(month, day, name)], collective [(month, day, name)])
_YEARS = {
    2026: ("SKB 3 Menteri, 19 September 2025", [
        (1, 1, "Tahun Baru 2026 Masehi"), (1, 16, "Isra Mikraj Nabi Muhammad SAW"), (2, 17, "Tahun Baru Imlek 2577 Kongzili"),
        (3, 19, "Hari Suci Nyepi (Tahun Baru Saka 1948)"), (3, 21, "Idulfitri 1447 H (hari pertama)"),
        (3, 22, "Idulfitri 1447 H (hari kedua)"), (4, 3, "Wafat Yesus Kristus"), (4, 5, "Kebangkitan Yesus Kristus (Paskah)"),
        (5, 1, "Hari Buruh Internasional"), (5, 14, "Kenaikan Yesus Kristus"), (5, 27, "Iduladha 1447 H"),
        (5, 31, "Hari Raya Waisak 2570 BE"), (6, 1, "Hari Lahir Pancasila"), (6, 16, "Tahun Baru Islam 1448 H"),
        (8, 17, "Proklamasi Kemerdekaan"), (8, 25, "Maulid Nabi Muhammad SAW"), (12, 25, "Hari Natal"),
    ], [
        (2, 16, "Cuti bersama Tahun Baru Imlek"), (3, 18, "Cuti bersama Nyepi"), (3, 20, "Cuti bersama Idulfitri"),
        (3, 23, "Cuti bersama Idulfitri"), (3, 24, "Cuti bersama Idulfitri"), (5, 15, "Cuti bersama Kenaikan Yesus Kristus"),
        (5, 28, "Cuti bersama Iduladha"), (12, 24, "Cuti bersama Natal"),
    ]),
    2027: ("SKB 3 Menteri, 15 September 2026", [
        (1, 1, "Tahun Baru 2027 Masehi"), (1, 5, "Isra Mikraj Nabi Muhammad SAW 1448 H"), (2, 6, "Tahun Baru Imlek 2578 Kongzili"),
        (3, 8, "Hari Suci Nyepi (Tahun Baru Saka 1949)"), (3, 10, "Idulfitri 1448 H (hari pertama)"),
        (3, 11, "Idulfitri 1448 H (hari kedua)"), (3, 26, "Wafat Yesus Kristus"), (3, 28, "Kebangkitan Yesus Kristus (Paskah)"),
        (5, 1, "Hari Buruh Internasional"), (5, 6, "Kenaikan Yesus Kristus"), (5, 17, "Iduladha 1448 H"),
        (5, 20, "Hari Raya Waisak 2571 BE"), (6, 1, "Hari Lahir Pancasila"), (6, 6, "Tahun Baru Islam 1449 H"),
        (8, 15, "Maulid Nabi Muhammad SAW"), (8, 17, "Proklamasi Kemerdekaan"), (12, 25, "Hari Natal"),
        (12, 26, "Isra Mikraj Nabi Muhammad SAW 1449 H"),
    ], [
        (2, 5, "Cuti bersama Tahun Baru Imlek"), (3, 9, "Cuti bersama Idulfitri"), (3, 12, "Cuti bersama Idulfitri"),
        (3, 15, "Cuti bersama Idulfitri"), (3, 25, "Cuti bersama Wafat Yesus Kristus"), (5, 18, "Cuti bersama Iduladha"),
        (5, 19, "Cuti bersama Waisak"), (12, 24, "Cuti bersama Natal"),
    ]),
}
YEARS = tuple(sorted(_YEARS))


def source(year):
    return _YEARS[year][0] if year in _YEARS else ""


def of_year(year):
    if year not in _YEARS:
        return []
    _, national, collective = _YEARS[year]
    return sorted([Holiday(Date(year, m, d), name, NATIONAL) for m, d, name in national]
                  + [Holiday(Date(year, m, d), name, COLLECTIVE) for m, d, name in collective], key=lambda h: h.date)


def between(start, end):
    return [h for y in range(start.year, end.year + 1) for h in of_year(y) if start <= h.date <= end]


def by_key(key):
    try:
        year = int(str(key)[:4])
    except ValueError:
        return None
    return next((h for h in of_year(year) if h.key == key), None)
