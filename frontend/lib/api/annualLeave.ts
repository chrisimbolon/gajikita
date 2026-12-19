// =============================================================================
// === frontend/lib/api/annualLeave.ts ===
// G36-1 (19 Des 2026): Pengaturan cuti → Jatah cuti tahunan and the saldo awal.
// Mirrors backend/apps/leave/annual_views.py.
// =============================================================================
import api from "@/lib/api";

export interface AnnualRule {
  start:        string;                  // the 1st of a month
  monthly:      boolean;                 // 1 day a month; false = 12 days on 1 January
  credit:       "end" | "start";         // monthly: the day arrives at the end or at the start of the month
  carry_months: number;                  // 0 = gone on 31 December, 6 = 30 June of the next year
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
  rules:   (AnnualRule & { started: boolean })[];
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
};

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

/** The choices for "Sisa cuti berlaku sampai". */
export const CARRY_CHOICES: [number, string][] = Array.from({ length: 13 }, (_, n) => {
  if (n === 0) return [0, "31 Desember tahun itu juga"];
  const [, m, d] = lastDay(2026, n).split("-").map(Number);
  return [n, `${m === 2 ? "akhir" : d} ${MONTHS[m - 1]} tahun berikutnya (${n} bulan)`];
});
