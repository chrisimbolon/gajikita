// =============================================================================
// frontend/lib/api/spl.ts — SPL (Surat Perintah Lembur), G17-E1 (23 Nov 2026).
// HR records the paper SPL once for several people; the taps give the hours.
// =============================================================================
import api from "@/lib/api";

export interface SplPerson { id: string; full_name: string; employee_no: string; overtime_eligible: boolean;
                             overtime_or_incentive?: boolean }                                  // G25-1

export type SplDayState = "spl" | "decided" | "waiting" | "none" | "incentive";            // G25-1: incentive

export interface SplOrder {
  id: string; number: number; start_date: string; end_date: string; work: string;
  site: { id: string; name: string } | null;
  planned_start: string | null; planned_end: string | null; issued_by_name: string;
  source: string; source_label: string; note: string; status: "active" | "cancelled"; cancel_note: string;
  has_attachment: boolean; created_by: string; created_at: string;
  kind?: "order" | "plan"; plan_sent_at?: string | null;                                  // G25-1b: rencana lembur
  people: { employee: SplPerson; consent: "yes" | "pending" | "no";
            consent_via?: string; pay_as?: "overtime" | "incentive";                          // G25-1
            approval?: "approved" | "pending" | "rejected"; approval_note?: string;           // G25-1b
            days: { date: string; proposed: number; paid: number; state: SplDayState; over_plan: number;
                    rest_day?: boolean }[] }[];                                           // G24-4: rest_day
}

export interface SplUnmatched {
  day_id: string; employee: SplPerson; date: string; minutes: number; in: string | null; out: string | null;
  rest_day?: boolean;                                                                          // G24-4
}

// G17-E3: the SPL log of one pay period (minutes as payroll pays them)
export interface SplLogRow { name: string; orders: number; person_days: number; minutes: number; rest_days?: number }
export interface SplSummary {
  total_minutes: number; no_spl_minutes: number; over_limit: number;
  total_rest_days?: number; no_spl_rest_days?: number;                                         // G24-4
  by_issuer: SplLogRow[]; by_work: SplLogRow[];
  by_person: { employee: SplPerson; days: number; minutes: number; rest_days?: number; long_days: string[];
               heavy_weeks: { week: string; minutes: number }[] }[];
}

export interface SplPage {
  summary?: SplSummary;                 // G17-E3
  rules?: { overtime_mode: string; overtime_rounding: string; rest_day_rate: string | null };   // G24-4
  mode: "decision" | "spl";
  period: { year: number; month: number; start: string; end: string };
  orders: SplOrder[];
  unmatched: SplUnmatched[];
  people: SplPerson[];
  sites: { id: string; name: string }[];
  message?: string;
}

export interface SplInput {
  start_date: string; end_date: string; work: string; site: string | null;
  planned_start: string | null; planned_end: string | null; issued_by_name: string;
  employee_ids: string[]; consent: "yes" | "pending"; note: string;
  incentive_ids?: string[];                                                                  // G25-1: Pompa
  attachment?: File | null; remove_attachment?: boolean;
}

function toForm(body: SplInput): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(body)) {
    if (k === "employee_ids") (v as string[]).forEach((id) => f.append("employee_ids", id));
    else if (k === "incentive_ids") (v as string[]).forEach((id) => f.append("incentive_ids", id));   // G25-1
    else if (k === "attachment") { if (v) f.append("attachment", v as File); }
    else if (typeof v === "boolean") f.append(k, v ? "true" : "false");
    else f.append(k, v == null ? "" : String(v));
  }
  return f;
}

export const splApi = {
  async page(month?: string): Promise<SplPage> {
    const { data } = await api.get("/api/hr/attendance/spl/", { params: month ? { month } : {} });
    return data;
  },
  async create(body: SplInput, month?: string): Promise<SplPage> {
    const { data } = await api.post("/api/hr/attendance/spl/", toForm(body), { params: month ? { month } : {} });
    return data;
  },
  async update(id: string, body: SplInput, month?: string): Promise<SplPage> {
    const { data } = await api.patch(`/api/hr/attendance/spl/${id}/`, toForm(body), { params: month ? { month } : {} });
    return data;
  },
  async cancel(id: string, note: string, month?: string): Promise<SplPage> {
    const { data } = await api.post(`/api/hr/attendance/spl/${id}/cancel/`, { note }, { params: month ? { month } : {} });
    return data;
  },
  async photo(id: string): Promise<Blob> {
    const { data } = await api.get(`/api/hr/attendance/spl/${id}/attachment/`, { responseType: "blob" });
    return data;
  },
};
