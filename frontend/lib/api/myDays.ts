// =============================================================================
// === frontend/lib/api/myDays.ts ===
// "Hari saya" (G27-6, 6 Des 2026): the worker's own pay period on the /absen home. The same codes as HR's Rekap
// Absensi (backend attendance/my_days.py, from the payroll's own loop). Hours only, never rupiah.
// =============================================================================
import api from "@/lib/api";

export interface MyDayForgot { status: "pending" | "approved" | "rejected"; status_text: string; time: string; next_day: boolean }

export interface MyDay {
  date: string; dow: string; day: number;
  code: string;                 // H T PC TP TM A L LK DL C S ... ; "?" = no machine data yet; "" = today / later
  label: string;
  in: string | null; out: string | null; out_next_day: boolean;
  late_minutes: number;
  overtime: number;             // approved lembur, minutes as the payroll counts them
  overtime_waiting: number;     // lembur from the taps HR hasn't decided yet
  today: boolean; future: boolean; no_data: boolean;
  forgot: MyDayForgot | null;   // the lupa finger for this day's missing tap
  fix: "in" | "out" | null;     // "Ajukan lupa finger" is offered
  duty?: { status: "pending" | "approved" | "rejected"; status_text: string; task: string } | null;      // G36-2: tugas luar
  ask_duty?: boolean;           // "Ajukan tugas luar" is offered
}

export interface MyDays {
  period: { month: string; start: string; end: string; label: string; current: boolean; day_no: number | null; days: number;
            open: boolean; locked: boolean; prev: string | null; next: string | null };
  machine: { last_import: string | null; covered_until: string | null };
  atasan: string | null;
  can_fix: boolean;
  days: MyDay[];
  legend?: { code: string; label: string }[];      // G33-5: what each code means ("?" = no machine data yet)
  summary: { present: number; late: number; to_fix: number; waiting: number; overtime: number; overtime_waiting: number;
             annual_left: number | string | null };
}

export const myDaysApi = {
  async get(month?: string): Promise<MyDays> {
    const { data } = await api.get("/api/worker/my-days/", { params: month ? { month } : {} });
    return data;
  },
};
