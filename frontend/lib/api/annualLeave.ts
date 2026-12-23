// =============================================================================
// === frontend/lib/api/annualLeave.ts ===
// G36-1 (19 Des 2026): Pengaturan cuti → Jatah cuti tahunan and the saldo awal.
// Mirrors backend/apps/leave/annual_views.py.
// G41 (23 Des 2026): the day can arrive on the payroll period's first day ("period"), nothing carried ("zero"), and a
// new worker can start with 1 day a month after 12 months ("monthly").
// =============================================================================
import api from "@/lib/api";

export interface AnnualRule {
  start:        string;                  // the 1st of a month
  monthly:      boolean;                 // 1 day a month; false = 12 days on 1 January
  credit:       "end" | "start" | "period";   // monthly: end / start of the month, or the payroll period's first day
  carry_months: number;                  // 0 = gone on 31 December, 6 = 30 June of the next year
  opening?:     "carry" | "zero";        // G41: the cuti from before the rule: filled in by HR, or everyone from 0
  newcomer?:    "lump" | "monthly";      // G41: after 12 months 12 days at once, or 1 day a month from then
}
export interface SavedRule extends AnnualRule {
  started:    boolean;
  period_day: number;                    // G41: the payroll day kept with the rule ("period"), 0 otherwise
  begins:     string;                    // G41: the first day it counts (26 Dec 2026 for periode Januari 2027)
  zero_from?: string | null;             // G41c: «Mulai dari 0» saved on this day: the old count is 0 from then
}
export interface OpeningPerson {
  employee:      { id: string; employee_no: string; full_name: string };
  needs:         boolean;                // he already had cuti when the rule starts
  eligible_from: string;                 // 12 months after he joined
  days:          Record<string, number | null>;     // per year; null = not filled in
  left:          number | null;          // today, once the rule runs
}
export interface AnnualPage {
  today:   string;
  rules:   SavedRule[];
  period_day: number;                    // G41: Pengaturan payroll's period start day today
  starts:  string[];
  years:   { year: number; until: string }[];
  as_of:   string | null;
  people:  OpeningPerson[];
  missing: number;
}

export const annualLeaveApi = {
  async get(): Promise<AnnualPage> {
    const { data } = await api.get("/api/hr/leave/annual/");
    return data;
  },
  async saveRule(rule: AnnualRule): Promise<AnnualPage> {
    const { data } = await api.post("/api/hr/leave/annual/rule/", rule);
    return data;
  },
  async cancelRule(): Promise<AnnualPage> {
    const { data } = await api.post("/api/hr/leave/annual/rule/cancel/");
    return data;
  },
  async saveOpening(rows: { employee: string; days: Record<string, number | null> }[]): Promise<AnnualPage & { changed: number }> {
    const { data } = await api.post("/api/hr/leave/annual/opening/", { rows });
    return data;
  },
  // G41c: Cuti & Izin → «Sisa cuti»
  async balances(): Promise<BalancesPage> {
    const { data } = await api.get("/api/hr/leave/annual/balances/", { timeout: 120000 });
    return data;
  },
  async ledger(employeeId: string): Promise<Ledger> {
    const { data } = await api.get(`/api/hr/leave/annual/balances/${employeeId}/`);
    return data;
  },
  async download(today: string): Promise<void> {
    const { data } = await api.get("/api/hr/leave/annual/balances/", { params: { download: "xlsx" }, responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = `Sisa_cuti_SeeGaji_${today}.xlsx`;
    link.click();
    URL.revokeObjectURL(link.href);
  },
};

// G41c (23 Des 2026): mirrors backend/apps/leave/annual_list.py
export interface Jar { year: number; left: number; until: string }
export interface ShortBalance { left: number; jars: Jar[]; next: { date: string; days: number } | null;
                                needs_opening: boolean; not_yet: boolean }
export interface BalanceRow extends ShortBalance {
  employee: { id: string; employee_no: string; full_name: string; join_date: string | null };
  mode: "year" | "jar"; year: number; used: number; booked: number; from_date: string;
  zeroed_on: string | null; long_rest_year: boolean;
  coming?: ShortBalance;                 // what he has on the first day of a rule that has not started yet
}
export interface BalancesPage { today: string; rows: BalanceRow[]; coming: { date: string; zero: boolean } | null }
export interface LedgerLine { date: string | null; days: number | null; text: string;
                              kind: "info" | "add" | "use" | "lost" | "total"; later: boolean }
export interface Ledger extends ShortBalance {
  today: string; employee: BalanceRow["employee"]; from_date: string; zeroed_on: string | null;
  coming: (ShortBalance & { date: string }) | null; lines: LedgerLine[];
}

const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
                "November", "Desember"];

/** "2027-06-30" -> "30 Juni 2027" (plain date strings, no timezone involved). */
export function longDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** The last day of a year's cuti (mirrors annual.last_day): 31 December + carry months. */
export function lastDay(year: number, carry: number): string {
  const y = carry === 0 ? year : year + 1, m = carry === 0 ? 12 : carry;
  const d = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

const SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const pad = (n: number) => String(n).padStart(2, "0");
const daysIn = (y: number, m: number) => (m === 2 ? (y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0) ? 29 : 28)
  : [4, 6, 9, 11].includes(m) ? 30 : 31);

/** G41 (mirrors annual.begin): the first day of the payroll period of pay month `start` ("2027-01-01", 26) -> "2026-12-26". */
export function periodBegins(start: string, day: number): string {
  const [y, m] = start.split("-").map(Number);
  if (day <= 1) return `${y}-${pad(m)}-01`;
  const py = m === 1 ? y - 1 : y, pm = m === 1 ? 12 : m - 1;
  return `${py}-${pad(pm)}-${pad(Math.min(day, daysIn(py, pm)))}`;
}

/** G41: "Periode Januari 2027 (26 Des 2026 – 25 Jan 2027)". */
export function periodLabel(start: string, day: number): string {
  const [y, m] = start.split("-").map(Number);
  if (day <= 1) return `Periode ${MONTHS[m - 1]} ${y}`;
  const [by, bm, bd] = periodBegins(start, day).split("-").map(Number);
  const end = Math.min(day - 1, daysIn(y, m));
  return `Periode ${MONTHS[m - 1]} ${y} (${bd} ${SHORT[bm - 1]} ${by} – ${end} ${SHORT[m - 1]} ${y})`;
}

/** The choices for "Sisa cuti berlaku sampai". */
export const CARRY_CHOICES: [number, string][] = Array.from({ length: 13 }, (_, n) => {
  if (n === 0) return [0, "31 Desember tahun itu juga"];
  const [, m, d] = lastDay(2026, n).split("-").map(Number);
  return [n, `${m === 2 ? "akhir" : d} ${MONTHS[m - 1]} tahun berikutnya (${n} bulan)`];
});
