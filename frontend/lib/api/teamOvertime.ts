// =============================================================================
// === frontend/lib/api/teamOvertime.ts ===
// Lembur from the phone (G25-1, 30 Nov 2026). Mirrors backend/apps/attendance/team_views.py.
// The atasan (SPV) orders lembur for his crew (up to 7 days after the work); each worker answers Setuju / Tidak.
// =============================================================================
import api from "@/lib/api";

export type Consent = "yes" | "pending" | "no";
export type PayAs = "overtime" | "incentive";            // Lab (jam lembur) / Pompa (insentif, bukan jam lembur)

export interface PhoneOrderHead {
  id: string; number: number; start_date: string; end_date: string; work: string;
  site: { id: string; name: string } | null; planned_start: string | null; planned_end: string | null;
  issued_by: string; from_phone: boolean; note: string;
}
export interface MyOvertime { id: string; consent: Consent; pay_as: PayAs; order: PhoneOrderHead; can_answer: boolean }
export interface TeamPerson { id: string; full_name: string; employee_no: string; consent: Consent; pay_as: PayAs }
export interface TeamOrder extends PhoneOrderHead { can_change: boolean; change_note: string; people: TeamPerson[] }
export interface CrewMember {
  id: string; full_name: string; employee_no: string; overtime_eligible: boolean; overtime_or_incentive: boolean;
}
export interface Unmatched {
  employee: { id: string; full_name: string; employee_no: string };
  date: string; minutes: number; rest_day: boolean; in: string | null; out: string | null;
}
export interface OvertimeRules { overtime_mode: string; overtime_rounding: string; rest_day_rate: string | null }
export interface OvertimeHome {
  employee: { id: string; full_name: string };
  atasan: string | null;
  is_atasan: boolean;
  mine: MyOvertime[];
  team?: {
    crew: CrewMember[]; earliest: string; latest: string; max_days: number;
    orders: TeamOrder[]; unmatched: Unmatched[]; sites: { id: string; name: string }[]; rules: OvertimeRules;
  };
  message?: string;
}
export interface OrderBody {
  start_date: string; end_date: string; work: string; site: string | null;
  planned_start: string | null; planned_end: string | null; note: string;
  people: { employee: string; pay_as: PayAs }[];
}

const HOME = "/api/worker/overtime/";

export const teamOvertimeApi = {
  async home(): Promise<OvertimeHome> {
    const { data } = await api.get(HOME);
    return data;
  },
  async brief(): Promise<{ is_atasan: boolean; to_answer: number }> {
    const { data } = await api.get(HOME, { params: { brief: "1" } });
    return data;
  },
  async answer(rowId: string, answer: "yes" | "no", reason = ""): Promise<OvertimeHome> {
    const { data } = await api.post(`${HOME}answer/${rowId}/`, { answer, reason });
    return data;
  },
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
};

export const CONSENT_TEXT: Record<Consent, { text: string; color: string }> = {
  yes: { text: "Setuju", color: "#2E7D4F" },
  pending: { text: "Belum menjawab", color: "#9A6700" },
  no: { text: "Tidak setuju", color: "var(--danger)" },
};
