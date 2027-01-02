// =============================================================================
// === frontend/lib/api/dashboard.ts ===
// The Ringkasan dashboard in one call (G6, 28 Oct 2026). Mirrors backend/apps/attendance/dashboard.py.
// =============================================================================
import api from "@/lib/api";
import type { DayRow } from "@/lib/api/attendance";

/** G55: one pay period as Ringkasan shows it. Mirrors backend/apps/attendance/period_summary.py. */
export interface PeriodCard {
  month: string; label: string; month_name: string; start: string; end: string; dates: string;
  days: number; day_no: number; over: boolean; has_data: boolean;
  run: { id: string; name: string; locked: boolean } | null;
}
export interface PeriodLine { key: string; count: number; people: number | null; note: string }
export interface PeriodDetail extends PeriodCard {
  state: "locked" | "empty" | "incomplete" | "decide" | "ready" | "running";
  until: string | null; until_text: string; filled: number; last_import: string | null;
  missing: { text: string; people: number | null; after: boolean } | null;   // after: a later file is already in
  decide: PeriodLine[]; rules: PeriodLine[];
}

export interface Summary {
  attendance?: {                                     // G55: where the taps come from; "phone" = today, as before
    mode: "phone" | "file" | "mixed" | "none"; phone_people: number;
    last_data: string | null; last_data_text: string; periods: PeriodCard[];
    old_drafts?: { id: string; name: string }[];      // G55-2: older payrolls nobody locked, newest first
  };
  user_name:        string;
  date:             string;
  employees_active: number;
  sites_active:     number;
  present:          number;
  counters:         Record<string, number>;
  review:           { count: number; summary: { label: string; count: number }[] };
  today:            DayRow[];
  today_total:      number;
  leave:            { pending: number; today: number };     // G7
  overtime: {
    month:   string;
    start?:  string;   // G17-10: the pay period
    end?:    string;
    amount?: string;        // G38-3: not sent to a Staf HR (minutes only)
    minutes: number;
    people:  number;
    sites:   { site: string; minutes: number; amount?: string; share: number }[];
  };
}

export const dashboardApi = {
  async summary(): Promise<Summary> {
    const { data } = await api.get("/api/hr/summary/");
    return data;
  },
  async period(month: string): Promise<PeriodDetail> {                                       // G55
    const { data } = await api.get("/api/hr/summary/period/", { params: { month }, timeout: 180000 });
    return data.period;
  },
};
