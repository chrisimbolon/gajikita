// =============================================================================
// === frontend/lib/api/leave.ts ===
// Cuti, sakit and izin (G7, 28 Oct 2026). Mirrors backend/apps/leave/views.py (the phone)
// and backend/apps/leave/hr_views.py (HR).
// =============================================================================
import api from "@/lib/api";

export type LeaveKind = "annual" | "sick" | "special" | "unpaid"
                      | "maternity" | "miscarry" | "long_rest";          // G14-2: recorded by HR only
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
/** G25-5b-1: HR's list also has "waiting_hr" (pending, the atasan said yes, HR checks the doctor's letter). */
export type LeaveTab = LeaveStatus | "waiting_hr" | "all";
export type LeaveHalf = "am" | "pm";           // G33-3: ½ hari pagi / siang
export type LeaveMc = "" | "ok" | "none";       // G25-5b-1: surat dokter belum dicatat / ada / tidak ada (= UL)

export interface Leave {
  id:                string;
  employee:          { id: string; employee_no: string; full_name: string };
  kind:              LeaveKind;
  kind_label:        string;
  special_reason:    string;
  label:             string;            // "Sakit", "Cuti khusus: menikah"...
  paid:              boolean;
  start_date:        string;
  end_date:          string;
  days:              number;            // working days of the worker's shift
  reason:            string;
  has_attachment:    boolean;
  sick_note_missing: boolean;
  status:            LeaveStatus;
  status_label:      string;
  source:            "phone" | "form";
  source_label:      string;
  approver:          string | null;     // the worker's mandor / atasan; null = HR
  requested_at:      string;
  decided_by:        string | null;
  decided_at:        string | null;
  decision_note:     string;
  calendar_days?:    boolean;           // G14-2: melahirkan / keguguran / istirahat panjang
  waiting_hr?:       boolean;           // G25-5b-1: the atasan said yes, HR checks the doctor's letter
  supervisor_ok_by?: string | null;
  supervisor_ok_at?: string | null;
  mc?:               LeaveMc;
  mc_label?:         string;
  notes?:            string[];          // G14-2: soft notes for HR (missing letter...)
  half?:             "" | LeaveHalf;    // G33-3: a ½ day asked on the phone (days = 0.5, one date)
}

export interface LeaveChoices {
  kinds:           { value: LeaveKind; label: string; paid: boolean }[];
  special_reasons: { value: string; label: string; days: number }[];
  maternity_extension_pay?: number;     // G14-2: % paid in months 5-6 (HR only)
  notice?: { days: number; kinds: LeaveKind[]; earliest: string | null; text: string };   // G25-4: phone only
  half_kinds?: LeaveKind[];             // G33-3: phone only: the kinds that can be asked for ½ day
  sick_needs_hr?: boolean;              // G25-5b-1: sick from the phone: atasan, then HR checks the letter
}

export interface AnnualBalance { year: number; entitled: number; used: number; left: number; from_date: string;
                                 collective?: number;     // G14-1: cuti bersama days counted in "used"
                                 long_rest_year?: boolean; long_rest?: LongRestBalance     // G14-2
                                 // G36-1: "jar" = the company has its own rule: "left" is what can be taken today
                                 mode?: "year" | "jar"; needs_opening?: boolean; over?: boolean;
                                 jars?: { year: number; left: number; until: string }[];
                                 booked?: number; debt?: number; next?: { date: string; days: number } | null;
                                 // G41c: «Mulai dari 0» saved for the coming rule: the old count is 0 from this day
                                 zeroed_on?: string | null; earned?: number }

/** G36-1: what a cuti tahunan would do. problem = why it can't be asked; null answer = the dates can't be used. */
export interface AnnualPreview { days: number; before: number | null; after: number | null; problem: string | null }

// G14-2: istirahat panjang, 30 calendar days at every 5 years (UU 27/2026 Pasal 118 ayat 2 c)
export interface LongRestBalance { on: boolean; from_date: string | null; next_date: string | null;
                                   days: number; taken: number; left: number }

export const CALENDAR_KINDS: LeaveKind[] = ["maternity", "miscarry", "long_rest"];

function iso(y: number, m: number, d: number): string {
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

function addMonthsISO(start: string, n: number): string {
  const [y, m, d] = start.split("-").map(Number);
  const total = m - 1 + n;
  const yy = y + Math.floor(total / 12), mm = (total % 12) + 1;
  const last = new Date(Date.UTC(yy, mm, 0)).getUTCDate();
  return iso(yy, mm, Math.min(d, last));
}

function addDaysISO(start: string, n: number): string {
  const [y, m, d] = start.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return iso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
}

/** G14-2: the end date HR sees first (mirrors rules.default_end): 3 months, 1,5 months, 30 days. */
export function defaultEnd(kind: LeaveKind, start: string): string {
  if (kind === "maternity") return addDaysISO(addMonthsISO(start, 3), -1);
  if (kind === "miscarry") return addDaysISO(addMonthsISO(start, 1), 14);
  if (kind === "long_rest") return addDaysISO(start, 29);
  return start;
}

// G14-1: the company's leave rules (defaults = UU No. 27/2026). Mirrors backend/apps/leave/hr_views.py.
export interface LeaveSettings {
  collective_leave_reduces_annual: boolean;
  paternity_extra_days:            number;
  menstrual_leave:                 boolean;
  maternity_extension_pay:         number;    // G14-2: % in months 5-6 (law 75)
  long_rest:                       boolean;   // G14-2
  long_leave_keeps_attendance_bonus: boolean; // G14-2
  notice_days:                     number;    // G25-4: 3/2/1 = H-3/H-2/H-1, 0 = Hari H, -30 = boleh sesudahnya
  sick_needs_hr:                   boolean;   // G25-5b-1: sakit dari HP: atasan, lalu HR memeriksa surat dokter
}
export const leaveSettingsApi = {
  async get(): Promise<LeaveSettings> {
    const { data } = await api.get("/api/hr/leave/settings/");
    return data.settings;
  },
  async save(body: Partial<LeaveSettings>): Promise<LeaveSettings> {
    const { data } = await api.patch("/api/hr/leave/settings/", body);
    return data.settings;
  },
};

export interface MyLeave extends LeaveChoices {
  employee:    { id: string; full_name: string };
  approver:    string | null;
  annual:      AnnualBalance;
  annual_coming?: string;               // G36-1: the company's rule that has not started yet, in one sentence
  requests:    Leave[];
  is_approver: boolean;
  to_approve:  Leave[];
  crew_recent: Leave[];
}

export interface LeaveInput {
  kind:           LeaveKind;
  special_reason: string;
  start_date:     string;
  end_date:       string;
  reason:         string;
  attachment:     { blob: Blob; name: string } | null;
  half?:          "" | LeaveHalf;       // G33-3: ½ day on start_date
}

export interface HrLeaveList extends LeaveChoices {
  status:   LeaveTab;
  counts:   Record<LeaveStatus, number> & { waiting_hr?: number };     // G25-5b-1
  requests: Leave[];
}

// G34-2: waiting requests with what HR needs to decide on a phone. Mirrors backend/apps/leave/waiting.py.
export interface WaitingLeave extends Leave {
  info: {
    balance: { year: number; left: number; over: boolean } | null;      // cuti tahunan only; left = if HR says yes
    others:  { total: number; rows: { name: string; label: string; waiting: boolean }[] };
  };
}
export interface WaitingLeaveList { total: number; sick_needs_hr: boolean; requests: WaitingLeave[] }

export const LEAVE_STATUS_STYLE: Record<LeaveStatus, { bg: string; fg: string }> = {
  pending:   { bg: "var(--hazard-light)", fg: "var(--hazard-dark)" },
  approved:  { bg: "var(--workshop-lt)", fg: "var(--workshop)" },
  rejected:  { bg: "var(--danger-light)", fg: "var(--danger)" },
  cancelled: { bg: "var(--paper-2)", fg: "var(--steel)" },
};

function toForm(body: LeaveInput, extra: Record<string, string> = {}): FormData {
  const form = new FormData();
  form.append("kind", body.kind);
  form.append("special_reason", body.kind === "special" ? body.special_reason : "");
  form.append("start_date", body.start_date);
  form.append("end_date", body.end_date);
  form.append("reason", body.reason);
  if (body.half) form.append("half", body.half);
  if (body.attachment) form.append("attachment", body.attachment.blob, body.attachment.name);
  for (const [k, v] of Object.entries(extra)) form.append(k, v);
  return form;
}

/** 2 -> "2", 0.5 -> "½" (G33-3). */
export function daysText(l: Leave): string {
  return l.half ? "½" : String(l.days);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

/** "2 Nov 2026", "2–7 Nov 2026" or "30 Okt – 2 Nov 2026" (plain date strings, no timezone involved). */
export function periodText(start: string, end: string): string {
  const [y1, m1, d1] = start.split("-").map(Number);
  const [y2, m2, d2] = end.split("-").map(Number);
  if (start === end) return `${d1} ${MONTHS[m1 - 1]} ${y1}`;
  if (y1 === y2 && m1 === m2) return `${d1}–${d2} ${MONTHS[m1 - 1]} ${y1}`;
  if (y1 === y2) return `${d1} ${MONTHS[m1 - 1]} – ${d2} ${MONTHS[m2 - 1]} ${y2}`;
  return `${d1} ${MONTHS[m1 - 1]} ${y1} – ${d2} ${MONTHS[m2 - 1]} ${y2}`;
}

/** A phone photo of a doctor's letter, made smaller (still readable) before upload. PDFs go as they are. */
export async function shrinkPhoto(file: File): Promise<{ blob: Blob; name: string }> {
  if (!file.type.startsWith("image/")) return { blob: file, name: file.name };
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error("Foto tidak bisa dibaca."));
      i.src = url;
    });
    const scale = Math.min(1, 1600 / Math.max(img.width, img.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.width * scale);
    canvas.height = Math.round(img.height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return { blob: file, name: file.name };
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.8));
    return blob ? { blob, name: "surat.jpg" } : { blob: file, name: file.name };
  } finally {
    URL.revokeObjectURL(url);
  }
}

export const workerLeaveApi = {
  async mine(): Promise<MyLeave> {
    const { data } = await api.get("/api/worker/leave/");
    return data;
  },
  async ask(body: LeaveInput): Promise<{ leave: Leave; message: string }> {
    const { data } = await api.post("/api/worker/leave/", toForm(body), { timeout: 30000 });
    return data;
  },
  async preview(start: string, end: string, half: boolean): Promise<AnnualPreview | null> {             // G36-1
    const { data } = await api.get("/api/worker/leave/preview/", { params: { start, end, half } });
    return data.preview;
  },
  async cancel(id: string): Promise<Leave> {
    const { data } = await api.post(`/api/worker/leave/${id}/cancel/`);
    return data.leave;
  },
  async decide(id: string, action: "approve" | "reject", note = ""): Promise<Leave> {
    const { data } = await api.post(`/api/worker/leave/${id}/decide/`, { action, note });
    return data.leave;
  },
};

/** G27-8: a ½ hari cuti tahunan ("paid") or ½ hari izin tanpa upah ("unpaid") HR recorded on a day. */
export type HalfKind = "paid" | "unpaid";
export interface HalfDayRow {
  id: string; employee: { id: string; full_name: string; employee_no: string };
  date: string; kind: HalfKind; label: string; reason: string; decided_by: string; locked: boolean;
  phone?: boolean;                       // G33-3: asked on the phone, approved by the atasan / HR
}

export const hrLeaveApi = {
  async halfDays(year?: number, q = ""): Promise<{ year: number; rows: HalfDayRow[] }> {                // G27-8
    const { data } = await api.get("/api/hr/leave/half-day/", { params: { ...(year ? { year } : {}), ...(q ? { q } : {}) } });
    return data;
  },
  async halfDay(body: { employee: string; date: string; kind: HalfKind; reason: string }): Promise<{ message: string }> {
    const { data } = await api.post("/api/hr/leave/half-day/", body);
    return data;
  },
  async cancelHalfDay(id: string): Promise<{ message: string }> {
    const { data } = await api.post(`/api/hr/leave/half-day/${id}/cancel/`);
    return data;
  },
  async list(status: LeaveTab, q = ""): Promise<HrLeaveList> {
    const { data } = await api.get("/api/hr/leave/", { params: q ? { status, q } : { status } });
    return data;
  },
  async waiting(): Promise<WaitingLeaveList> {                                                     // G34-2
    const { data } = await api.get("/api/hr/leave/waiting/");
    return data;
  },
  async record(employee: string, body: LeaveInput): Promise<Leave> {
    const { data } = await api.post("/api/hr/leave/", toForm(body, { employee }), { timeout: 30000 });
    return data.leave;
  },
  async decide(id: string, action: "approve" | "reject" | "cancel" | "mc", note = "", mc: LeaveMc = ""): Promise<Leave> {
    const { data } = await api.post(`/api/hr/leave/${id}/decide/`, { action, note, mc });     // G25-5b-1: mc
    return data.leave;
  },
  async preview(employee: string, start: string, end: string, half: boolean): Promise<AnnualPreview | null> {   // G36-1
    const { data } = await api.get("/api/hr/leave/preview/", { params: { employee, start, end, half } });
    return data.preview;
  },
  async balance(employeeId: string): Promise<AnnualBalance> {
    const { data } = await api.get(`/api/hr/leave/balance/${employeeId}/`);
    return data.annual;
  },
  /** The doctor's letter as a local object URL (the endpoint needs the login token). */
  async attachment(id: string): Promise<{ url: string; isPdf: boolean }> {
    const { data } = await api.get(`/api/hr/leave/${id}/attachment/`, { responseType: "blob" });
    const blob = data as Blob;
    return { url: URL.createObjectURL(blob), isPdf: blob.type === "application/pdf" };
  },
};
