// =============================================================================
// === frontend/lib/api/checklist.ts ===
// "Siap gajian?" — Perlu Tinjau as a guided checklist (G17-7, 16 Nov 2026).
// Mirrors backend/apps/attendance/checklist.py.
// =============================================================================
import api from "@/lib/api";
import type { ForgotRow } from "@/lib/api/forgot";
import type { DLRequest } from "@/lib/api/teamOvertime";                                     // G36-8                                          // G25-5b-2
import type { PermitRow } from "@/lib/api/latePermit";                                      // G25-5b-3

export interface CkEmployee { id: string; employee_no: string; full_name: string }
export interface CkNote { code: string; text: string }
interface CkDayBase { day_id: string; date: string; in: string | null; out: string | null; note: CkNote | null }
export interface CkOvertimeDay extends CkDayBase { proposed: number; suggested: number; rest_day: boolean;
  spl?: number | null }                                                    // G25-2: an accepted SPL covers it
export interface CkAtasanCut {                                                              // G25-2
  employee: CkEmployee; date: string; day_id: string; finger: number; paid: number; rest_day: boolean;
  note: string; atasan: string;
}
export interface CkAtasan { days: number; pompa_days: number; cuts: CkAtasanCut[] }
export interface CkDLPerson {                                                               // G25-3
  employee: CkEmployee; items: { id: string; date: string; reason: string; atasan: string }[];
}
export interface CkDL { days: number; people: CkDLPerson[] }
export interface CkMissingDay extends CkDayBase { kind: string; forgiven: boolean; cut: boolean; confirmed?: boolean }   // G28-3
export interface CkLateDay extends CkDayBase { late: number; early: number; charged: number; half: number; rupiah: number; forgiven: boolean;
  confirmed?: boolean;                                                                      // G28-3: dipotong sesuai aturan, dicek HR
  permit?: string; permit_ok?: boolean }                                                  // G25-5b-3: izin terlambat s/d HH:MM
export interface CkOvertimePerson { employee: CkEmployee; days: CkOvertimeDay[]; proposed: number; atasan?: string | null }
export interface CkMissingPerson { employee: CkEmployee; days: CkMissingDay[]; cut_days: number; rupiah: number }
export interface CkLatePerson { employee: CkEmployee; days: CkLateDay[]; minutes: number; rupiah: number; count: number; half_days: number }
export interface CkSuggestion { start: string; end: string; people: number; peak: number; names: string[]; absent: number; one_tap: number }
export interface CkNoTrack {                                                               // G17-7.1, G17-7.2
  employee: CkEmployee; kind: "notrack" | "left"; expected: number; tapped: number; complete: number; start: string;
  last_tap: string | null; missing_after: number;
}

export interface CkConflict {                                                              // G20-2
  date: string; day_id: string | null; kind: "taps_on_leave" | "meal_on_leave" | "overtime_on_leave" | "half_and_overtime";
  kind_label: string; text: string;
}
export interface CkConflictPerson { employee: CkEmployee; items: CkConflict[] }

export interface Checklist {
  month: string; label: string; start: string; end: string; prev: string; next: string;
  rules: { late_fine_per_minute: string; late_tolerance_minutes: number; fine_set: boolean; single_tap_half_day: boolean; overtime_cap_minutes: number | null;
    late_permit_fine?: boolean;                                                              // G25-5b-3
           late_rules_text: string;                                                       // G25-5a2
           overtime_mode?: string; overtime_rounding?: string; rest_day_rate?: string | null };   // G24-2
  no_track: CkNoTrack[];
  import: { days: number; people: number; employees: number; last_import: string | null; until: string; short: boolean };
  events: { existing: { id: string; start: string; end: string; kind: string; kind_label: string; reason: string }[]; suggestions: CkSuggestion[] };
  notes: { total: number; todo: number } | null;
  overtime: { open_days: number; people: CkOvertimePerson[]; proposed: number; decided_days: number;
              atasan?: CkAtasan; unverified_days?: number; no_spl_days?: number };            // G25-2
  dl?: CkDL;                                                                                 // G25-3
  leave_open?: { count: number; waiting_hr: number };                                        // G25-5b-1
  forgot?: { approved: number; waiting: number; rows: ForgotRow[] };                         // G25-5b-2: lupa finger
  late_permits?: { approved: number; waiting: number; rows: PermitRow[] };                   // G25-5b-3: izin terlambat
  duty?: { approved: number; waiting: number; approved_days: number; waiting_days: number;   // G36-8: tugas luar
           rows: (DLRequest & { atasan?: string; days: number })[] };
  missing: { days: number; cut_days: number; rupiah: number; people: CkMissingPerson[]; open?: number };      // G28-3: open
  late: { count: number; minutes: number; half_days: number; rupiah: number; people: CkLatePerson[]; open?: number };
  conflicts: { days: number; people: CkConflictPerson[] };                                  // G20-2
  saran: { count: number; people: CkSaranPerson[] };                                         // G21-3a
  run: { id: string; name: string; locked: boolean } | null;
}

/** G21-3a: Saran SeeGaji per person (s1-s3; leave with taps is "Tidak cocok"). */
export interface CkSaranPerson {
  employee: { id: string; employee_no: string; full_name: string }; count: number; first_date: string;
  items: { date: string; kind: string; strength: "kuat" | "lemah"; text: string }[];
}

export const checklistApi = {
  async get(month?: string): Promise<Checklist> {
    const { data } = await api.get("/api/hr/attendance/checklist/", { params: { month }, timeout: 180000 });
    return data;
  },
  async dismiss(start: string, end: string): Promise<void> {
    await api.post("/api/hr/attendance/checklist/dismiss/", { start, end });
  },
  async keepTracking(employee: string): Promise<void> {                                     // G17-7.1
    await api.post("/api/hr/attendance/checklist/dismiss/", { employee });
  },
  async conflictOk(employee: string, date: string, kind: string): Promise<void> {           // G20-2: "Sudah benar"
    await api.post("/api/hr/attendance/checklist/dismiss/", { conflict: { employee, date, kind } });
  },
};
