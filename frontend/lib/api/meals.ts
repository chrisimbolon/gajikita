// =============================================================================
// === frontend/lib/api/meals.ts ===
// Uang makan per day (G46b, 29 Des 2026). Mirrors backend/apps/attendance/meal_views.py: the company rule, or HR's own
// answer. For Staf HR the server leaves every rupiah out: net_before / net_after are then missing.
// =============================================================================
import api from "@/lib/api";

export type MealMode = "rule" | "none" | "set";
export interface MealChoice {
  mode: "none" | "set"; count: number; paid_by: string; paid_by_label: string; note: string; by: string; at: string | null;
}
export interface MealPerson {
  employee: string; employee_no: string; name: string; out: string | null; present: boolean;
  ruled: number;                           // what the company rule gives
  count: number;                           // what counts: HR's answer, else the rule
  waiting: boolean;                        // the rule waits for the lembur decision
  choice: MealChoice | null; own: boolean;
  blocked: string;                         // why nobody can answer here, or ""
}
export interface MealDay {
  date: string; person: MealPerson; team: MealPerson[];
  modes: { key: MealMode; label: string }[]; payers: { key: string; label: string }[]; max: number;
}
export interface MealAnswer { mode: MealMode; count: number | null; paid_by: string; note: string }
export interface MealSlip {
  run: string; meals_before: number; meals_after: number; net_before?: string; net_after?: string;
  fixed_total: boolean;                    // the month's total was typed in the payroll: it wins over the days
}
export interface MealSaved {
  changed: number; message: string; people: { employee: string; name: string; before: number; after: number; slip: MealSlip | null }[];
}

export const mealsApi = {
  async day(employee: string, date: string): Promise<MealDay> {
    return (await api.get("/api/hr/attendance/meals/", { params: { employee, date } })).data;
  },
  /** All or nothing. dry_run: the same answer, nothing saved. The draft slips are recalculated by the server. */
  async save(date: string, employees: string[], answer: MealAnswer, dry_run = false): Promise<MealSaved> {
    return (await api.post("/api/hr/attendance/meals/", { date, employees, ...answer, dry_run }, { timeout: 120000 })).data;
  },
};
