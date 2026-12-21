// =============================================================================
// === frontend/lib/api/kasbon.ts ===
// Pengajuan kasbon dari HP (G29-1/2, 9 Des 2026). Mirrors backend/apps/payroll/kasbon.py and kasbon_rules.py.
// The worker asks; (his atasan,) HR decides; HR hands the money over ("Dicairkan") and only then the payroll
// deducts it. The worker only ever sees his own kasbon, never his pay.
// =============================================================================
import api from "@/lib/api";

export type KasbonKind = "kasbon" | "cicilan";
export type KasbonStatus = "atasan" | "hr" | "approved" | "paid" | "rejected" | "cancelled";

export interface KasbonRow {
  id: string;
  kind: KasbonKind; kind_text: string;
  amount: string; months: number; installment: string | null;
  approved_amount: string | null; final_amount: string; above_limit: boolean;   // G29-4: finance's amount; over the limit
  reason: string; status: KasbonStatus; status_text: string; asked_on: string;
  atasan_by: string; atasan_note: string; decided_by: string; decision_note: string;
  paid_on: string | null; via: string; deduct_month: string | null;
  can_withdraw?: boolean;
  employee?: { id: string; full_name: string; employee_no: string };      // the atasan's list
}

export interface KasbonHome {
  success: boolean;
  employee: { id: string; full_name: string; employee_no: string };
  enabled: boolean;
  rules: { approver: "hr" | "atasan_hr"; installment: boolean; max_months: number; cutoff_day: number | null;
           atasan: string | null; above_limit?: "special" | "block"; ask_until_day?: number | null };   // G29-4, G37-K
  /** G37-K: the last day of this period he may ask ("10 Des"); closed = it has passed, open again `reopens_text`. */
  ask?: { until: string | null; until_text: string | null; closed: boolean; reopens: string | null;
          reopens_text: string | null; next_until_text: string | null };
  month: string;                 // the pay month a kasbon handed over today is deducted from
  limit: string | null;          // the most kasbon in that month (null = no limit)
  left: string | null;           // what he may still ask for
  mine: KasbonRow[];
  team: KasbonRow[];             // (atasan) his crew's requests waiting for him
  to_decide: number;
  message?: string;
}

export interface KasbonBrief { enabled: boolean; to_decide: number; latest: KasbonRow | null }

export interface KasbonAsk { kind: KasbonKind; amount: string; months?: number; reason: string }

export const WAITING: KasbonStatus[] = ["atasan", "hr"];

// ── G29-3: HR's side (Payroll → Pinjaman → Pengajuan dari HP) and the settings ──
/** PayrollSettings.kasbon_requests, as backend kasbon_rules.Rules.as_json(). {} = never saved = OFF. */
export interface KasbonRulesJson {
  enabled: boolean;
  approver: "hr" | "atasan_hr";
  limit: { kind: "rp" | "pct"; value: string } | null;
  cutoff_day: number | null;
  installment: boolean;
  max_months: number;
  above_limit: "special" | "block";      // G29-4: over the limit = may ask (special approval) / cannot ask
  ask_until_day: number | null;          // G37-K: the phone takes requests until this day of each period (null = any day)
}
export const KASBON_DEFAULTS: KasbonRulesJson = {
  enabled: false, approver: "hr", limit: null, cutoff_day: null, installment: false, max_months: 12, above_limit: "special",
  ask_until_day: null,
};
export const kasbonRules = (v: Partial<KasbonRulesJson> | null | undefined): KasbonRulesJson => ({ ...KASBON_DEFAULTS, ...(v ?? {}) });

export interface HrKasbonRow extends KasbonRow {
  employee: { id: string; full_name: string; employee_no: string };
  atasan: string | null;                  // his atasan (whether or not the atasan had to decide)
  can_approve: boolean; can_reject: boolean; can_pay: boolean;
  estimate?: { run: string; locked: boolean; net: string; kasbon: string } | null;   // HR only: his draft pay now
  limit?: string | null; used?: string; over_limit?: boolean;
}
export interface HrKasbonList {
  success: boolean; rules: KasbonRulesJson; month: string; today: string;
  rows: HrKasbonRow[]; counts: { atasan: number; hr: number; approved: number }; to_handle: number;
  message?: string;
}
export type PayVia = "tunai" | "transfer";

export const hrKasbonApi = {
  async list(show: "open" | "all"): Promise<HrKasbonList> {
    const { data } = await api.get("/api/hr/payroll/kasbon/", { params: { show } });
    return data;
  },
  /** The sidebar badge: requests waiting for HR (to decide or to hand over). */
  async brief(): Promise<{ enabled: boolean; to_handle: number }> {
    const { data } = await api.get("/api/hr/payroll/kasbon/", { params: { brief: 1 } });
    return { enabled: !!data.enabled, to_handle: data.to_handle ?? 0 };
  },
  /** G29-4: `amount` = the exact amount approved (empty = as asked, never more). */
  async decide(id: string, decision: "approved" | "rejected", note = "",
               pay?: { paid_on: string; via: PayVia }, amount?: string): Promise<HrKasbonList> {
    const { data } = await api.post(`/api/hr/payroll/kasbon/${id}/decide/`,
                                    { decision, note, ...(pay ? { pay } : {}), ...(amount ? { amount } : {}) });
    return data;
  },
  async pay(id: string, paid_on: string, via: PayVia): Promise<HrKasbonList> {
    const { data } = await api.post(`/api/hr/payroll/kasbon/${id}/pay/`, { paid_on, via });
    return data;
  },
};

/** Same as kasbon_rules.installment_for: per month rounded UP to Rp 1.000, the last month takes the rest. */
export function installmentFor(amount: number, months: number): number {
  if (!(amount > 0) || months <= 1) return amount;
  return Math.min(amount, Math.ceil(amount / months / 1000) * 1000);
}

// ── G37-K: "Unduh Excel" for finance (backend kasbon_export.py) ──
export interface KasbonExportPeriod { month: string; label: string; count: number }

export const kasbonExportApi = {
  /** The current period and the five before it, each with how many rows its file has. */
  async periods(): Promise<{ current: string; periods: KasbonExportPeriod[] }> {
    const { data } = await api.get("/api/hr/payroll/kasbon/export/periods/");
    return { current: data.current, periods: data.periods ?? [] };
  },
  /** Downloads Kasbon_Pinjaman_<Bulan>_<Tahun>.xlsx for the period ending in `month` ("YYYY-MM"). */
  async download(month: string, filename: string): Promise<void> {
    const { data } = await api.get("/api/hr/payroll/kasbon/export/", { params: { month }, responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = filename;
    link.click();
    URL.revokeObjectURL(link.href);
  },
};

export const kasbonApi = {
  async home(): Promise<KasbonHome> {
    const { data } = await api.get("/api/worker/kasbon/");
    return data;
  },
  async brief(): Promise<KasbonBrief> {
    const { data } = await api.get("/api/worker/kasbon/", { params: { brief: 1 } });
    return { enabled: !!data.enabled, to_decide: data.to_decide ?? 0, latest: data.latest ?? null };
  },
  async ask(body: KasbonAsk): Promise<KasbonHome> {
    const { data } = await api.post("/api/worker/kasbon/", body);
    return data;
  },
  async withdraw(id: string): Promise<KasbonHome> {
    const { data } = await api.post(`/api/worker/kasbon/${id}/withdraw/`);
    return data;
  },
  async decide(id: string, decision: "approved" | "rejected", note = ""): Promise<KasbonHome> {
    const { data } = await api.post(`/api/worker/kasbon/${id}/decide/`, { decision, note });
    return data;
  },
};

/** G29-4: "Rp 500.000" or, when finance approved less, "Rp 500.000 (diajukan Rp 1.000.000)". */
export function kasbonAmount(r: KasbonRow): string {
  const fmt = (v: string) => "Rp " + new Intl.NumberFormat("id-ID").format(Number(v));
  const final = r.final_amount ?? r.amount;
  return r.approved_amount !== null && r.approved_amount !== undefined && Number(r.approved_amount) !== Number(r.amount)
    ? `${fmt(final)} (diajukan ${fmt(r.amount)})` : fmt(r.amount);
}

/** One line for the Absen home card and the list: what happened, in his words. */
export function kasbonNews(r: KasbonRow): string {
  const note = r.decision_note || r.atasan_note;
  const less = r.approved_amount !== null && r.approved_amount !== undefined && Number(r.approved_amount) !== Number(r.amount);
  const fmt = (v: string) => "Rp " + new Intl.NumberFormat("id-ID").format(Number(v));
  switch (r.status) {
    case "paid": return (less ? `Dicairkan ${fmt(r.final_amount)}` : "Dicairkan") + (r.deduct_month ? `, dipotong dari gaji ${r.deduct_month}` : "");
    case "approved": return less ? `Disetujui ${fmt(r.final_amount)}, tunggu dicairkan HR` : "Disetujui, tunggu dicairkan HR";
    case "rejected": return note ? `Ditolak: ${note}` : "Ditolak";
    case "atasan": return "Menunggu persetujuan atasan";
    case "hr": return "Menunggu keputusan HR";
    default: return r.status_text;
  }
}

export const KASBON_COLOR: Record<KasbonStatus, string> = {
  atasan: "#9A6700", hr: "#9A6700", approved: "#2E7D4F", paid: "#2E7D4F", rejected: "var(--danger)", cancelled: "var(--steel)",
};
