// =============================================================================
// === frontend/lib/api/latePermit.ts ===
// Izin terlambat from the phone (G25-5b-3, 5 Des 2026). Mirrors backend/apps/attendance/late_permit.py.
// The worker asks for a date (today or later) with "datang paling lambat jam" and a reason; his atasan approves.
// Approved and he came by then: the late table (UL ½ / 1 hari) does not cut that day; the per-minute fine follows
// Pengaturan payroll ("Izin terlambat tetap didenda per menit").
// =============================================================================
import api from "@/lib/api";

export type PermitStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface PermitRow {
  id: string;
  employee: { id: string; full_name: string; employee_no: string };
  date: string; until: string; reason: string;
  status: PermitStatus; status_text: string; decided_by: string; decision_note: string;
  can_withdraw?: boolean; can_decide?: boolean; why?: string; can_cancel?: boolean; atasan?: string;
}

export interface PermitHome {
  employee: { id: string; full_name: string; employee_no: string };
  atasan: string | null; is_atasan: boolean; today: string;
  shift: { name: string; start: string; end: string } | null;
  mine: PermitRow[];
  team: { waiting: PermitRow[]; recent: PermitRow[] };
  to_decide: number;
  message?: string;
}

export interface PermitAsk { date: string; until: string; reason: string }

export const latePermitApi = {
  async home(): Promise<PermitHome> {
    const { data } = await api.get("/api/worker/late-permit/");
    return data;
  },
  async brief(): Promise<number> {
    const { data } = await api.get("/api/worker/late-permit/", { params: { brief: 1 } });
    return data.to_decide ?? 0;
  },
  async ask(body: PermitAsk): Promise<PermitHome> {
    const { data } = await api.post("/api/worker/late-permit/", body);
    return data;
  },
  async withdraw(id: string): Promise<PermitHome> {
    const { data } = await api.post(`/api/worker/late-permit/${id}/withdraw/`);
    return data;
  },
  async decide(id: string, decision: "approved" | "rejected", note = ""): Promise<PermitHome> {
    const { data } = await api.post(`/api/worker/late-permit/${id}/decide/`, { decision, note });
    return data;
  },
  async cancel(id: string): Promise<PermitHome> {
    const { data } = await api.post(`/api/worker/late-permit/${id}/cancel/`);
    return data;
  },
};
