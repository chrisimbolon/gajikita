// =============================================================================
// G28-2 (8 Des 2026) — "Apa yang terjadi hari ini?": the client for /api/hr/attendance/day-resolve/ (G28-1).
// GET = the day as it stands; POST with dry_run = the rupiah before / after without saving; POST = save.
// =============================================================================
import api from "@/lib/api";

export type Choice = "rule" | "times" | "forgive" | "away" | "leave" | "wrong_tap";
export type LeaveKind = "annual" | "unpaid" | "sick";
export type LeaveLength = "full" | "half";
export type Mc = "" | "ok" | "none";

export interface DayEffect {
  status_label: string; chips: string[]; money: { label: string; amount: string; group: string }[];
  rupiah: string; overtime_paid: number; overtime_open: number; meals: number; annual_left: number;
}

export interface ResolveDay {
  employee: { id: string; full_name: string; employee_no: string; overtime_eligible: boolean };
  date: string; day_id: string | null; working: boolean; locked: boolean; has_taps: boolean;
  facts: {
    shift: { name: string; start: string; end: string } | null; status_label: string;
    in: string | null; out: string | null; hr_in: string | null; hr_out: string | null;
    late_minutes: number; early_minutes: number; overtime_proposed: number; overtime_suggested: number;
    overtime_cap: number | null; rest_day: boolean; reason: string;
  };
  current: { choice: Choice | "" | "period" | "pending"; leave_kind: LeaveKind | ""; leave_length: LeaveLength | ""; mc: Mc };
  blocked: string | null;
  choices: { key: Choice; label: string; ok: boolean; why: string | null }[];
  leave_kinds: { key: LeaveKind; label: string }[];
}

export interface ResolveBody {
  employee: string; date: string; choice: Choice; reason: string;
  clock_in?: string | null; clock_out?: string | null; overtime?: number | null;
  leave_kind?: LeaveKind | ""; leave_length?: LeaveLength; mc?: Mc; dry_run?: boolean;
}

export interface ResolveAnswer {
  saved: boolean; before: DayEffect; after: DayEffect; delta: string; consequences: string[]; day: ResolveDay;
}

export const dayResolveApi = {
  async get(employee: string, date: string): Promise<ResolveDay & { effect: DayEffect }> {
    const { data } = await api.get("/api/hr/attendance/day-resolve/", { params: { employee, date } });
    return data;
  },
  async send(body: ResolveBody): Promise<ResolveAnswer> {
    const { data } = await api.post("/api/hr/attendance/day-resolve/", body);
    return data;
  },
};

/** "-12500" -> "−Rp 12.500", "40000" -> "+Rp 40.000", "0" -> "Rp 0". */
export function signedRupiah(value: string | number): string {
  const n = Math.round(Number(value) || 0);
  const abs = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(Math.abs(n));
  return n < 0 ? `−Rp ${abs}` : n > 0 ? `+Rp ${abs}` : "Rp 0";
}
