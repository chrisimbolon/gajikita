// =============================================================================
// === frontend/lib/api/teamOvertime.ts ===
// Lembur from the phone (G25-1, 30 Nov 2026). Mirrors backend/apps/attendance/team_views.py.
// G25-1b (Anthony's call, 30 Nov evening): the atasan (SPV) posts a rencana lembur, his crew tap "Ikut lembur",
// he accepts (Lab / Pompa) or refuses each one and sends it to HR. Lembur nobody asked for he records from his
// manual log ("Catat dari log", up to 7 days after the work); that record counts as the worker's consent.
// =============================================================================
import api from "@/lib/api";
import type { AskPeriod } from "@/lib/askDeadline";

export type Consent = "yes" | "pending" | "no";
export type PayAs = "overtime" | "incentive";            // Lab (jam lembur) / Pompa (insentif, bukan jam lembur)
export type Approval = "approved" | "pending" | "rejected";   // G25-1b: the SPV's decision on a rencana

export interface PhoneOrderHead {
  id: string; number: number; start_date: string; end_date: string; work: string;
  site: { id: string; name: string } | null; planned_start: string | null; planned_end: string | null;
  issued_by: string; from_phone: boolean; note: string;
  kind: "order" | "plan"; sent_at: string | null;          // G25-1b
}
export interface MyOvertime {
  id: string; consent: Consent; consent_via: string; pay_as: PayAs; approval: Approval; approval_note: string;
  order: PhoneOrderHead; can_answer: boolean;
}
export interface PlanCard extends PhoneOrderHead {      // my atasan's open rencana
  my: MyOvertime | null; can_join: boolean; can_leave: boolean; join_note: string;
}
export interface TeamPerson {
  id: string; full_name: string; employee_no: string; consent: Consent; consent_via: string; pay_as: PayAs;
  approval: Approval; approval_note: string; dual: boolean; eligible: boolean;
}
export interface TeamOrder extends PhoneOrderHead {
  is_mine: boolean; can_change: boolean; can_edit: boolean; can_send: boolean; send_note: string; waiting: number;
  change_note: string; people: TeamPerson[];
}
export interface CrewMember {
  id: string; full_name: string; employee_no: string; overtime_eligible: boolean; overtime_or_incentive: boolean;
}
export interface Unmatched {
  employee: { id: string; full_name: string; employee_no: string };
  date: string; minutes: number; rest_day: boolean; in: string | null; out: string | null;
  asked: number | null;                                   // G25-1b: he asked on my rencana N, I haven't decided
}
/** G25-2: one day of my crew to verify (backend team_verify.verify_rows). Minutes are PAID minutes. */
export interface VerifyRow {
  employee: { id: string; full_name: string; employee_no: string };
  date: string; spl: number; work: string; pompa: boolean; day_id: string | null;
  in: string | null; out: string | null; finger: number; rest_day: boolean; flat_rest: boolean;
  choices: number[];                                      // highest first: the finger as paid, then down to 0
  state: "open" | "mine" | "hr" | "waiting" | "no_out" | "none" | "not_eligible" | "dl";
  paid: number | null; note: string; can_verify: boolean; why: string; rejected?: boolean; locked?: boolean;
}
export interface VerifyItem { day: string; minutes: number; note: string }
/** G25-3b: a tugas luar request: the worker asks, his atasan approves (backend team_dl). */
export interface DLRequest {
  id: string; employee: { id: string; full_name: string; employee_no: string }; start: string; end: string;
  task: string; status: "pending" | "approved" | "rejected" | "cancelled"; status_text: string;
  decided_by: string; decision_note: string;
  can_withdraw?: boolean; can_decide?: boolean; why?: string; can_cancel?: boolean;
}
export interface DLAskBody { start_date: string; end_date: string; task: string }
export interface OvertimeRules { overtime_mode: string; overtime_rounding: string; rest_day_rate: string | null }
export interface OvertimeHome {
  employee: { id: string; full_name: string };
  atasan: string | null;
  is_atasan: boolean;
  plans: PlanCard[];
  my_dl?: DLRequest[];                                                                   // G25-3b
  ask_open?: AskPeriod[];                                                                // G35-1: for tugas luar
  mine: MyOvertime[];
  team?: {
    crew: CrewMember[]; today: string; earliest: string; latest: string; max_days: number; susulan_days: number;
    verify?: VerifyRow[]; verify_days?: number;                                            // G25-2
    dl?: { waiting: DLRequest[]; recent: DLRequest[] };                                     // G25-3b
    orders: TeamOrder[]; unmatched: Unmatched[]; sites: { id: string; name: string }[]; rules: OvertimeRules;
  };
  message?: string;
}
export interface TermsBody {
  start_date: string; end_date: string; work: string; site: string | null;
  planned_start: string | null; planned_end: string | null; note: string;
}
export interface OrderBody extends TermsBody {
  people: { employee: string; pay_as: PayAs }[];
}
export interface Decision { employee: string; decision: "approved" | "rejected"; pay_as: PayAs; note: string }

const HOME = "/api/worker/overtime/";

export const teamOvertimeApi = {
  async home(): Promise<OvertimeHome> {
    const { data } = await api.get(HOME);
    return data;
  },
  async brief(): Promise<{ is_atasan: boolean; to_answer: number; to_join?: number; to_decide?: number; to_verify?: number; to_dl?: number }> {
    const { data } = await api.get(HOME, { params: { brief: "1" } });
    return data;
  },
  async answer(rowId: string, answer: "yes" | "no", reason = ""): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}answer/${rowId}/`, { answer, reason });
    return data;
  },
  // "Catat dari log"
  async create(body: OrderBody): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}orders/`, body);
    return data;
  },
  async update(id: string, body: OrderBody): Promise<OvertimeHome> {
    const { data } = await api.patch(`${HOME}orders/${id}/`, body);
    return data;
  },
  async cancel(id: string, note: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}orders/${id}/cancel/`, { note });
    return data;
  },
  // G25-1b: the rencana lembur
  async createPlan(body: TermsBody): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}plans/`, body);
    return data;
  },
  async updatePlan(id: string, body: TermsBody): Promise<OvertimeHome> {
    const { data } = await api.patch(`${HOME}plans/${id}/`, body);
    return data;
  },
  async join(id: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}plans/${id}/join/`, {});
    return data;
  },
  async leave(id: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}plans/${id}/leave/`, {});
    return data;
  },
  async decide(id: string, decisions: Decision[]): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}plans/${id}/decide/`, { decisions });
    return data;
  },
  async send(id: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}plans/${id}/send/`, {});
    return data;
  },
  // G25-2: the SPV verifies the hours (all or nothing)
  async verify(days: VerifyItem[]): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}verify/`, { days });
    return data;
  },
  // G25-3b: tugas luar (DL): the worker asks, his atasan decides
  async askDL(body: DLAskBody): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}dl/`, body);
    return data;
  },
  async withdrawDL(id: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}dl/${id}/withdraw/`, {});
    return data;
  },
  async decideDL(id: string, decision: "approved" | "rejected", note: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}dl/${id}/decide/`, { decision, note });
    return data;
  },
  async cancelDL(id: string): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}dl/${id}/cancel/`, {});
    return data;
  },
};

export const CONSENT_TEXT: Record<Consent, { text: string; color: string }> = {
  yes: { text: "Setuju", color: "#2E7D4F" },
  pending: { text: "Belum menjawab", color: "#9A6700" },
  no: { text: "Tidak setuju", color: "var(--danger)" },
};

export const APPROVAL_TEXT: Record<Approval, { text: string; color: string }> = {
  approved: { text: "Disetujui atasan", color: "#2E7D4F" },
  pending: { text: "Menunggu atasan", color: "#9A6700" },
  rejected: { text: "Ditolak atasan", color: "var(--danger)" },
};
