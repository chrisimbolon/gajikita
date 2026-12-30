// =============================================================================
// === frontend/lib/api/productionBulk.ts ===
// G45-2b (28 Des 2026): «Isi sekaligus». Mirrors backend/apps/payroll/production_bulk.py. Every key with "amount",
// "rate" or "net" in its name is not sent to a staff role.
// =============================================================================
import api from "@/lib/api";
import type { ProdPerson } from "@/lib/api/production";

export type BulkType = "entry" | "fuel" | "item";
export type BulkChoice = "replace" | "add";

export interface BulkJenis {
  code: string; label: string; unit: string; entry_unit: string; ask_tool: boolean; shared: boolean; counted: boolean;
  rule: string; eligible: string[]; per_day: { full_from: string; short: "half" | "none" } | null;
  rate?: string; own_rates?: Record<string, string>; fuel_rate?: string;
  routes: { code: string; name: string; from: string; fare_amount?: string }[];
  start?: string; end?: string; calendar?: boolean; extra_over?: string;                      // G48
}
export interface BulkPeriod {
  month: string; label: string; start: string; end: string; locked: boolean; run: { id: string; name: string } | null;
}
export interface BulkOptions {
  period: BulkPeriod; jenis: BulkJenis[]; tools: string[]; people: ProdPerson[]; item_people: ProdPerson[];
  components: { code: string; label: string; kind: "earning" | "deduction" }[]; max_rows: number;
}
/** one row of the table on screen, as it is sent */
export interface BulkBody {
  type: BulkType; employee: string; code: string; date: string; route: string; tool: string; quantity: string;
  price: string; note: string; day: string; reason: string;
}
export interface BulkRow {
  id: string; sheet: string; row: number; type: BulkType; status: "new" | "same" | "changed" | "error";
  message: string | null; warnings: string[]; will_save: boolean; choice: BulkChoice | null; choices: BulkChoice[];
  was: string; was_amount?: string | null; date: string | null; employee: ProdPerson | null; employee_no: string;
  name: string; code: string; label: string; route: string; route_name: string; tool: string; quantity: string;
  item_amount?: string | null; price_rate?: string | null; unit: string; note: string; day: string; reason: string;
  counted: string; worth_amount?: string | null;
}
export interface BulkPersonSum {
  employee: ProdPerson; rows: number; will_save: number; before_amount?: string; after_amount?: string;
  before_net?: string | null; after_net?: string | null; amount_warnings?: string[];
}
export interface BulkUpload {
  id: string; source: "table" | "excel"; file: string; by: string; at: string; start: string; end: string; rows: number;
  names: string[]; undone: boolean; can_undo: boolean; why_not: string | null;
}
export interface BulkResult {
  checksum: string; saved: boolean; message?: string; upload?: BulkUpload; file: string; period: BulkPeriod;
  rows: BulkRow[]; people: BulkPersonSum[];
  counts: { rows: number; new: number; same: number; changed: number; error: number; undecided: number; will_save: number };
  total_before_amount?: string; total_after_amount?: string;
}
export type BulkChoices = Record<string, BulkChoice>;
export type BulkSource = { file: File } | { rows: BulkBody[] };

const URL_ = "/api/hr/production/bulk/";
const SLOW = 300000;

function send(month: string, src: BulkSource, extra: Record<string, unknown>, blob = false) {
  const cfg = blob ? { timeout: SLOW, responseType: "blob" as const } : { timeout: SLOW };
  if ("rows" in src) return api.post(URL_, { month, rows: src.rows, ...extra }, cfg);
  const f = new FormData();
  f.append("file", src.file, src.file.name);
  f.append("month", month);
  for (const [k, v] of Object.entries(extra)) f.append(k, typeof v === "string" ? v : JSON.stringify(v));
  return api.post(URL_, f, cfg);
}

function saveAs(data: unknown, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data as Blob);
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}

export const bulkApi = {
  async options(month: string): Promise<BulkOptions> {
    return (await api.get(URL_, { params: { month } })).data;
  },
  async preview(month: string, src: BulkSource, choices: BulkChoices): Promise<BulkResult> {
    return (await send(month, src, { choices })).data;
  },
  /** only what was previewed: the server refuses another checksum (refused) */
  async save(month: string, src: BulkSource, choices: BulkChoices, checksum: string): Promise<BulkResult> {
    return (await send(month, src, { choices, checksum, commit: true })).data;
  },
  async errorsFile(month: string, src: BulkSource): Promise<void> {
    saveAs((await send(month, src, { download: "errors" }, true)).data, `Baris_perlu_diperbaiki_${month}.xlsx`);
  },
  async template(month: string): Promise<void> {
    const { data } = await api.get(`${URL_}template/`, { params: { month }, responseType: "blob", timeout: SLOW });
    saveAs(data, `Karyawan_tidak_tetap_${month}.xlsx`);
  },
  async uploads(): Promise<BulkUpload[]> {
    return (await api.get(`${URL_}uploads/`)).data.uploads;
  },
  async undo(id: string): Promise<{ message: string }> {
    return (await api.post(`${URL_}uploads/${id}/undo/`, {})).data;
  },
};

/** The server refused the save (the preview is old, or nothing is left to save): the preview on screen no longer holds. */
export const refused = (err: unknown): boolean => (err as { response?: { status?: number } })?.response?.status === 400;
