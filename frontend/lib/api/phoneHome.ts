// =============================================================================
// === frontend/lib/api/phoneHome.ts ===
// HR's home screen on a phone in one call (G34-1, 17 Des 2026). Mirrors backend/apps/attendance/phone_home.py.
// =============================================================================
import api from "@/lib/api";

export interface PhoneHomeData {
  user_name: string;
  date: string;
  waiting: {
    leave:    { count: number; urgent: number };       // urgent = starts tomorrow at the latest
    kasbon:   { decide: number; pay: number };         // pay = approved, the money not handed over yet
    overtime: { count: number };                       // days of this pay period with lembur to decide
  };
  with_atasan: { forgot: number; late_permit: number; duty: number };
  payroll: {
    name: string; label: string; start: string; end: string;
    day_no: number; days: number; days_left: number;
    to_review: number;
    machine_until: string | null; machine_behind: number | null;      // the last day the finger machine data has
    earlier_draft: string | null;                                     // "Payroll November 2026", not locked yet
  };
  off_today: { total: number; rows: { name: string; label: string }[] };
  soon: { kind: "probation" | "leaving" | "contract"; name: string; date: string }[];   // G43-3a: contract
}

export const phoneHomeApi = {
  async get(): Promise<PhoneHomeData> {
    const { data } = await api.get("/api/hr/phone-home/");
    return data;
  },
};
