// =============================================================================
// === frontend/lib/api/contracts.ts ===
// G43-3b (26 Des 2026): kontrak & masa percobaan. Mirrors backend/apps/employees/contract_views.py (G43-3a).
// SeeGaji reminds, HR decides: every decision is a POST by HR; a staff role only reads the list.
// =============================================================================
import api from "@/lib/api";
import type { Employee } from "@/lib/api/hr";

export interface ContractRow {
  id: string; name: string; position: string; employee_no: string; employment_type: string; join_date: string | null;
  kind: "contract" | "probation"; date: string; days: number; level: "late" | "soon";
  term_no?: number; total?: string;
}
export interface ContractsDue {
  today: string; enabled: boolean; contract_days: number; probation_days: number; can_decide: boolean; rows: ContractRow[];
}
export interface ContractTerm { no: number; start: string; end: string | null; text: string }
export interface ContractStepView { id: string; kind: string; label: string; start: string | null; end: string | null;
                                    note: string; by: string; at: string }
export interface ContractInfo {
  term_no: number | null; terms: ContractTerm[]; total: string;
  warnings: { code: string; text: string }[]; steps: ContractStepView[]; can_undo: boolean;
}
export type ContractAction = "extend" | "permanent" | "end" | "probation_pass" | "probation_fail" | "undo";
export interface DecideResult {
  message: string; warnings: { code: string; text: string }[]; employee: Employee;
  next: { final_pay: { employee: string; reason: string; last_day: string } } | null;
}
export interface ReminderRules {
  enabled: boolean; contract_days: number; probation_days: number; weekly: boolean; weekday: number; at: string;
  urgent: boolean; urgent_days: number; to_admins: boolean; to_staff: boolean;
}
export interface ReminderSettings {
  rules: ReminderRules; days: string[]; recipients: { name: string; email: string }[]; email_ready: boolean;
}

export const contractsApi = {
  async due(): Promise<ContractsDue> {
    const { data } = await api.get("/api/hr/contracts/");
    return data;
  },
  async decide(employeeId: string, action: ContractAction,
               body: { start?: string; end?: string; last_day?: string; note?: string } = {}): Promise<DecideResult> {
    const { data } = await api.post(`/api/hr/contracts/${employeeId}/`, { action, ...body });
    return data;
  },
  async settings(): Promise<ReminderSettings> {
    const { data } = await api.get("/api/hr/contracts/settings/");
    return data;
  },
  async saveSettings(rules: ReminderRules): Promise<ReminderSettings> {
    const { data } = await api.put("/api/hr/contracts/settings/", { rules });
    return data;
  },
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
/** "2027-01-15" -> "15 Jan 2027" */
export function dayText(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : "";
}
/** -6 -> "6 hari lalu", 0 -> "hari ini", 20 -> "20 hari lagi" (= contract_rules.when_text) */
export function whenText(days: number): string {
  if (days < 0) return `${-days} hari lalu`;
  return days === 0 ? "hari ini" : days === 1 ? "besok" : `${days} hari lagi`;
}
/** The same day n months later, minus one day: a contract of n months from `start` ("2027-01-16", 12 -> "2028-01-15"). */
export function endAfterMonths(start: string, months: number): string {
  const [y, m, d] = start.split("-").map(Number);
  const target = new Date(Date.UTC(y, m - 1 + months, 1));
  const last = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  const day = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth(), Math.min(d, last)));
  day.setUTCDate(day.getUTCDate() - 1);
  return day.toISOString().slice(0, 10);   // a calendar date computed in UTC on purpose (no "today" involved)
}
/** The day after an ISO date. */
export function nextDay(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10);
}
