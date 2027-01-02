// =============================================================================
// === frontend/lib/api/attendance.ts ===
// HR's attendance screens (G3, 28 Oct 2026). Mirrors backend/apps/attendance/hr_views.py.
// =============================================================================
import api from "@/lib/api";

export type DayStatus =
  | "not_yet" | "working" | "on_time" | "late" | "early_out" | "no_clock_out"
  | "absent" | "day_off" | "day_off_work" | "rejected" | "present" | "leave"
  | "exempt"                                                    // G12i: tidak wajib absen, counted as worked
  | "no_clock_in"                                               // G17-1: only a clock-out tap
  | "free"                                                      // G45-5c: paid per job, no shift, no tap: not absent
  | "no_data";                                                  // G55, a tag only: the machine file isn't in yet

// G12f.3: HR's own note for a day, from the imported recap ("UL" on yellow). Shown only, never counted.
export interface HrNote { code: string; color: string; text: string }

export interface DayRow {
  employee:                  { id: string; employee_no: string; full_name: string; overtime_eligible?: boolean };   // G12h
  date:                      string;
  day_id:                    string | null;
  status:                    DayStatus;
  status_label:              string;
  leave?:                    string;       // the approved leave that day, e.g. "Sakit" (G7)
  tags:                      DayStatus[];
  first_in:                  string | null;
  last_out:                  string | null;
  late_minutes:              number;
  early_minutes:             number;
  worked_minutes:            number;
  overtime_proposed_minutes: number;
  overtime_approved_minutes: number | null;
  site_minutes:              Record<string, number>;
  review_reasons:            string[];
  note?:                     string;       // G12e: "Lembur malam sampai 00:30: masuk jam 10:00"
  needs_review:              boolean;
  decision:                  "" | "approved" | "rejected";
  is_locked:                 boolean;
  hr_fixed:                  boolean;
  decided_by_label?:         string;          // G45-3b: "HR", "Staf HR" or "atasan"
  hr_note?:                  HrNote | null;   // G12f.3
}

export interface Counter { key: DayStatus | "needs_review"; label: string; count: number }

export interface TapView {
  id:          string;
  kind:        "in" | "switch" | "out";
  kind_label:  string;
  source:      string;
  source_code?: "app" | "kiosk" | "fingerprint" | "hr_edit";   // G9b
  occurred_at: string;
  time:        string;
  received_at: string;
  site:        string | null;
  latitude:    number | null;
  longitude:   number | null;
  accuracy_m:  number | null;
  distance_m:  number | null;
  flags:       string[];
  flag_labels: string[];
  has_selfie:  boolean;
}

export interface AuditView {
  id: string; at: string; actor: string; action: string; summary: string; note: string;
  role: string; role_label: string; role_name: string;                                          // G45-3b: at that moment
}

export interface DayDetail extends DayRow {
  read_only?:    boolean;                       // G38-1: Staf HR only looks (no overtime pay, no history, no buttons)
  shift:         { name: string; start: string; end: string } | null;
  events:        TapView[];
  decision_note: string;
  waive_late:    boolean;
  decided_by:    string | null;
  decided_at:    string | null;
  audit:         AuditView[];
  overtime_pay:  DayOvertimePay | null;
}

// Overtime in rupiah for one day (PP 35/2021, G4a); an estimate until HR approves the minutes.
export type DayOvertimePay =
  | { minutes: number; not_paid: string }
  | { minutes: number; rest_day: boolean; hourly_rate: string; amount: string; warnings: string[]; estimate: boolean;
      lines: { minutes: number; multiplier: string; amount: string }[];
      // G11c: "flat" = the company's own rates (Pengaturan payroll), with the PP 35 amount beside it
      mode?: "pp35" | "flat"; rounded_minutes?: number; rate?: string; pp35_amount?: string | null; gap?: string };

export const STATUS_STYLE: Record<DayStatus, { bg: string; fg: string }> = {
  on_time:      { bg: "var(--workshop-lt)", fg: "var(--workshop)" },
  present:      { bg: "var(--workshop-lt)", fg: "var(--workshop)" },
  working:      { bg: "var(--workshop-lt)", fg: "var(--workshop)" },
  late:         { bg: "var(--hazard-light)", fg: "var(--hazard-dark)" },
  early_out:    { bg: "var(--hazard-light)", fg: "var(--hazard-dark)" },
  day_off_work: { bg: "var(--hazard-light)", fg: "var(--hazard-dark)" },
  no_clock_out: { bg: "var(--danger-light)", fg: "#A3261C" },
  no_clock_in:  { bg: "var(--danger-light)", fg: "#A3261C" },      // G17-1
  absent:       { bg: "var(--danger-light)", fg: "#A3261C" },
  rejected:     { bg: "var(--danger-light)", fg: "var(--danger)" },
  not_yet:      { bg: "var(--paper-2)", fg: "var(--steel)" },
  day_off:      { bg: "var(--paper-2)", fg: "var(--steel)" },      // grey, never red: a day off is not a problem
  leave:        { bg: "var(--midnight-soft)", fg: "var(--midnight)" },  // approved cuti / sakit / izin (G7)
  free:         { bg: "var(--paper-2)", fg: "var(--steel)" },      // G45-5c
  no_data:      { bg: "var(--paper-2)", fg: "var(--steel)" },      // G55
  exempt:       { bg: "#E7F1FB", fg: "var(--midnight)" },           // G12i: tidak wajib absen (DL)
};

// Rekap Absensi (G10): everyone x every day of a pay period. Mirrors backend/apps/attendance/rekap.py.
export interface RekapCell {
  d: string; c: string; s: DayStatus | "outside"; l: string; fi: string | null; lo: string | null;
  day: string | null; rv: boolean; ot: number; otp: number; late: number; early: number;
  n?: string;   // G12e note
  hn?: HrNote | null;   // G12f.3: HR's note from the recap
}
export interface RekapSummary {
  present: number; absent: number; late_times: number; late_minutes: number; early_times: number; early_minutes: number;
  no_clock_out: number; leave: Record<string, number>; unpaid_leave: number; paid_leave: number;
  overtime_minutes: number; overtime_pending_minutes: number; meal_days: number; review: number; problem: boolean;
}
export interface RekapRow {
  employee: { id: string; employee_no: string; full_name: string; position: string; shift: string };
  cells: RekapCell[]; summary: RekapSummary;
}
export interface RekapData {
  month: string; label: string; start: string; end: string; prev: string; next: string;
  days: { d: string; day: number; dow: string; sunday: boolean; holiday?: string }[]; legend: { code: string; label: string }[];
  total: number; page: number; pages: number; rows: RekapRow[];
}
// Tinjau massal per periode (G11). Mirrors backend/apps/attendance/review_bulk.py.
export interface ReviewPeriodRow extends DayRow { kinds: string[]; over_legal: boolean }
export interface ReviewPeriodData {
  month: string; label: string; start: string; end: string; prev: string; next: string; kind: string;
  state?: "" | "decided"; pending_all?: number; decided_all?: number;          // G17-6
  all: number; total: number; page: number; pages: number;
  kinds: { key: string; label: string; count: number }[];
  over_legal: number; legal_day_minutes: number; cap_minutes: number | null;   // G12g
  has_note?: "" | "1" | "0"; with_note?: number;                             // G12f.3
  rows: ReviewPeriodRow[];
}
export interface BulkTrimmed { name: string; date: string; proposed: number; approved: number }
export interface BulkSkipped { name: string; date: string; message: string }
export interface BulkDecideResult {
  decided: number; skipped: number; overtime_minutes: number;
  batch?: string | null; skipped_list?: BulkSkipped[];                        // G17-6: Urungkan
  cap_minutes: number | null; trimmed_count: number; trimmed: BulkTrimmed[]; over_legal_days: number;   // G12g
  own_skipped?: number; own_message?: string;      // G38-2: a Staf HR's own days are left for HR
}
export interface BulkDecideBody {
  action: "approve" | "reject" | "away" | "pay_overtime" | "no_overtime" | "reset" | "forgive" | "confirm";   // G17-3, G17-6, G17-7, G28-3
  note: string; waive_late: boolean;
  overtime_max_minutes?: number | null;           // left out = the limit in Pengaturan payroll
  overtime?: Record<string, number>;              // G17-6: pay_overtime, minutes per day as typed
  state?: "" | "decided";
  ids?: string[]; month?: string; kind?: string; q?: string;
  has_note?: "" | "1" | "0";                                                  // G12f.3: same filter as the list
}

export interface RekapParams { month?: string; q?: string; site?: string; shift?: string; problems?: string; page?: number }

export const attendanceApi = {
  async reviewPeriod(params: { month?: string; kind?: string; q?: string; page?: number; has_note?: string; state?: string }): Promise<ReviewPeriodData> {
    const { data } = await api.get("/api/hr/attendance/review/period/", { params, timeout: 120000 });
    return data;
  },
  async bulkDecide(body: BulkDecideBody): Promise<BulkDecideResult> {
    const { data } = await api.post("/api/hr/attendance/review/bulk/", body, { timeout: 300000 });
    return data;
  },
  async undoBulk(batch: string): Promise<{ undone: number; skipped: number; skipped_list?: BulkSkipped[] }> {   // G17-6
    const { data } = await api.post("/api/hr/attendance/review/undo/", { batch }, { timeout: 300000 });
    return data;
  },
  async rekap(params: RekapParams): Promise<RekapData> {
    const { data } = await api.get("/api/hr/attendance/rekap/", { params, timeout: 120000 });
    return data;
  },
  async exportRekap(params: RekapParams, filename: string): Promise<void> {
    const { data } = await api.get("/api/hr/attendance/rekap/export/", { params, responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = filename;
    link.click();
    URL.revokeObjectURL(link.href);
  },
  async daily(date: string): Promise<{ date: string; counters: Counter[]; rows: DayRow[] }> {
    const { data } = await api.get("/api/hr/attendance/daily/", { params: { date } });
    return data;
  },
  async review(days = 7): Promise<{ count: number; summary: { label: string; count: number }[]; rows: DayRow[] }> {
    const { data } = await api.get("/api/hr/attendance/review/", { params: { days } });
    return data;
  },
  async day(id: string): Promise<DayDetail> {
    const { data } = await api.get(`/api/hr/attendance/days/${id}/`);
    return data.day;
  },
  async decide(id: string, body: { action: "approve" | "reject" | "reset"; note?: string; waive_late?: boolean;
                                   overtime_minutes?: number | null }): Promise<DayDetail> {
    const { data } = await api.post(`/api/hr/attendance/days/${id}/decide/`, body);
    return data.day;
  },
  async fix(body: { employee: string; date: string; clock_in?: string | null; clock_out?: string | null;
                    reason: string }): Promise<DayDetail> {
    const { data } = await api.post("/api/hr/attendance/fix/", body);
    return data.day;
  },
  /** The selfie as a local object URL (the endpoint needs the login token, so a plain <img src> can't load it). */
  async selfieUrl(eventId: string): Promise<string> {
    const { data } = await api.get(`/api/hr/attendance/events/${eventId}/selfie/`, { responseType: "blob" });
    return URL.createObjectURL(data as Blob);
  },
};

export function minutesText(m: number): string {
  if (!m) return "0 mnt";
  const h = Math.floor(m / 60), r = m % 60;
  return h ? `${h} j ${r ? `${r} mnt` : ""}`.trim() : `${r} mnt`;
}
