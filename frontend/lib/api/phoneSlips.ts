// =============================================================================
// === frontend/lib/api/phoneSlips.ts ===
// G42 (24 Des 2026): Slip gaji di HP. Mirrors backend/apps/payroll/phone_slip_views.py.
// =============================================================================
import api from "@/lib/api";
import type { SlipBook } from "@/lib/api/payroll";

export interface PhoneSlipRules { enabled: boolean; when: "lock" | "pay_date"; time: string; since: string | null }
export const PHONE_SLIPS_OFF: PhoneSlipRules = { enabled: false, when: "lock", time: "08:00", since: null };

export interface PhoneSlipRow { run_id: string; name: string; period: string; pay_date: string; new: boolean }
/** G49: where one amount on the slip comes from (backend payroll/slip_explain.py). */
export interface SlipPart {
  code: string; label: string; amount: string; state: "ok" | "by_hand" | "total"; hint: string; calc: string; rule: string;
  rows: { date: string; day: string; value: string; amount: string | null; text: string }[];
  off: { date: string; day: string; text: string }[];
}
/** The same order as the slip's own lines; `missing` = not on the slip, and why. null = locked before G49. */
export interface SlipExplain { earnings: SlipPart[]; deductions: SlipPart[]; missing: SlipPart[] }
export interface PhoneSlip extends Omit<SlipBook, "slips"> { slip: SlipBook["slips"][number]; explain: SlipExplain | null }
export interface HrPhoneSlips {
  enabled: boolean; rules: string; listed: boolean; locked: boolean; opens_at: string | null; visible: boolean;
  people: number; with_login: number; opened: number;
}

export const phoneSlipsApi = {
  async list(): Promise<{ enabled: boolean; slips: PhoneSlipRow[]; latest: PhoneSlipRow | null }> {
    const { data } = await api.get("/api/worker/slips/");
    return { enabled: !!data.enabled, slips: data.slips ?? [], latest: data.latest ?? null };
  },
  async brief(): Promise<{ enabled: boolean; latest: PhoneSlipRow | null; count: number }> {
    const { data } = await api.get("/api/worker/slips/", { params: { brief: 1 } });
    return { enabled: !!data.enabled, latest: data.latest ?? null, count: data.count ?? 0 };
  },
  async one(runId: string): Promise<PhoneSlip> {
    const { data } = await api.get(`/api/worker/slips/${runId}/`);
    return { ...data, company: { ...data.company, logo: null }, explain: data.explain ?? null };
  },
  async hr(runId: string): Promise<HrPhoneSlips> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/phone-slips/`);
    return data;
  },
};
