// =============================================================================
// === frontend/lib/api/holidays.ts ===
// Hari libur (G45-5b, 29 Des 2026). Mirrors backend/apps/attendance/holiday_views.py.
// A holiday is "libur" (a Kejadian: Libur) or "masuk"; null = nobody has decided yet.
// =============================================================================
import api from "@/lib/api";
import { CompanyEvent } from "@/lib/api/events";

export type HolidayChoice = "libur" | "masuk";

export interface HolidayRow {
  key: string; date: string; day: string; name: string; kind: "nasional" | "bersama"; kind_label: string;
  choice: HolidayChoice | null; suggested: HolidayChoice; event: CompanyEvent | null;
  moved: boolean;                                          // its Kejadian was moved to another date
  locked: string;                                          // the locked payroll holding the date, or ""
}
export interface HolidayYear { year: number; years: number[]; source: string; rows: HolidayRow[]; own: CompanyEvent[] }

export interface HolidayWho { everyone: boolean; site_ids: string[]; employee_ids: string[] }
export type HolidayAnswers = Record<string, { choice: HolidayChoice; who?: HolidayWho }>;

export interface MissingHoliday {
  key: string; date: string; day: string; name: string;
  no_data?: number | null;                                    // G55: the machine file hasn't reached that day for them
  absent: number | null; worked: number | null;            // null = the day hasn't been yet
}

export const holidayApi = {
  async year(year?: number): Promise<HolidayYear> {
    return (await api.get("/api/hr/holidays/", { params: year ? { year } : {} })).data;
  },
  /** All or nothing; draft payrolls holding a changed date are recalculated, which takes a moment. */
  async save(answers: HolidayAnswers, year?: number): Promise<HolidayYear & { message: string; changed: number }> {
    return (await api.post("/api/hr/holidays/", { answers, ...(year ? { year } : {}) }, { timeout: 120000 })).data;
  },
  async missing(month?: string): Promise<MissingHoliday[]> {
    return (await api.get("/api/hr/holidays/missing/", { params: month ? { month } : {} })).data.missing;
  },
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
/** "2026-12-25" -> "25 Des 2026" */
export const holidayDate = (iso: string) => `${Number(iso.slice(8, 10))} ${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

/** The answer a row starts with: what was decided; for a day still to come, the usual one; for a day that has passed
 *  nothing, because HR has to say what really happened. */
export const startChoice = (r: HolidayRow, today: string): HolidayChoice | null =>
  r.choice ?? (r.locked || r.date < today ? null : r.suggested);
