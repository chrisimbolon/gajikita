// =============================================================================
// === frontend/lib/api/forgot.ts ===
// Lupa finger from the phone (G25-5b-2, 5 Des 2026). Mirrors backend/apps/attendance/forgot_tap.py.
// The worker asks for ONE missing tap (masuk or pulang, the time, a reason); his atasan approves; approved = a tap
// "Lupa finger (disetujui atasan)" at that time, so the day is complete.
// =============================================================================
import api from "@/lib/api";
import type { AskPeriod } from "@/lib/askDeadline";

export type ForgotKind = "in" | "out";
export type ForgotStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface ForgotRow {
  id: string;
  employee: { id: string; full_name: string; employee_no: string };
  date: string; kind: ForgotKind; kind_label: string; time: string; reason: string;
  status: ForgotStatus; status_text: string; decided_by: string; decision_note: string;
  can_withdraw?: boolean; can_decide?: boolean; why?: string; can_cancel?: boolean; atasan?: string;
  next_day?: boolean; tap_day?: string;                    // G27-5: a pulang on the next morning ("Jum 6 Nov")
}

/** G27-5: what an asked tap would be, from the server's own rules, before the worker sends it. */
export interface ForgotCheck {
  date: string; first_in: string | null; last_out: string | null; last_out_day: string;
  next_day: boolean; tap_day: string; problem: string | null;
  no_data?: boolean;                                       // G36-6: that day's machine file isn't in yet: wait
  no_tap?: boolean;                                        // G36-6: the file is in, and there is no tap at all
}

export interface ForgotHome {
  employee: { id: string; full_name: string; employee_no: string };
  atasan: string | null; is_atasan: boolean; today: string;
  shift?: { start: string; end: string } | null;          // G25-5b-3: the time field starts at the shift's masuk / pulang
  ask_open?: AskPeriod[];                                  // G35-1: the periods still open for asking
  mine: ForgotRow[];
  team: { waiting: ForgotRow[]; recent: ForgotRow[] };
  to_decide: number;
  message?: string;
}

export interface ForgotAsk { date: string; kind: ForgotKind; time: string; reason: string }

export const forgotApi = {
  async home(): Promise<ForgotHome> {
    const { data } = await api.get("/api/worker/forgot/");
    return data;
  },
  async brief(): Promise<number> {
    const { data } = await api.get("/api/worker/forgot/", { params: { brief: 1 } });
    return data.to_decide ?? 0;
  },
  async ask(body: ForgotAsk): Promise<ForgotHome> {
    const { data } = await api.post("/api/worker/forgot/", body);
    return data;
  },
  async check(date: string, kind: ForgotKind, time?: string): Promise<ForgotCheck> {                   // G27-5
    const { data } = await api.get("/api/worker/forgot/check/", { params: { date, kind, ...(time ? { time } : {}) } });
    return data;
  },
  async withdraw(id: string): Promise<ForgotHome> {
    const { data } = await api.post(`/api/worker/forgot/${id}/withdraw/`);
    return data;
  },
  async decide(id: string, decision: "approved" | "rejected", note = ""): Promise<ForgotHome> {
    const { data } = await api.post(`/api/worker/forgot/${id}/decide/`, { decision, note });
    return data;
  },
  async cancel(id: string): Promise<ForgotHome> {
    const { data } = await api.post(`/api/worker/forgot/${id}/cancel/`);
    return data;
  },
};
