// =============================================================================
// === frontend/lib/api/payroll.ts ===
// Payroll settings and pay runs (G8b part 1, 1 Nov 2026). Mirrors backend/apps/payroll/payrun_views.py.
// =============================================================================
import api from "@/lib/api";
import type { KasbonRulesJson } from "@/lib/api/kasbon";                                    // G29-3

// G12e: "until" "01:59" (empty = any later time, last row only); "start" "10:00" (empty = day off)
export interface NightRule { until: string; start: string }
/** G25-5a2: "X menit atau lebih" -> halves 1 = ½ hari, 2 = 1 hari; null = no rule for that row */
export interface LatePartRule { minutes: number; halves: 1 | 2 }
export interface LateRuleVersion { from: string | null; late: LatePartRule | null; early: LatePartRule | null }
// G26-1: tarif per satuan (backend piece_rates.py). code "" = new row (the server names it from the label).
export interface PieceRateRow {
  code: string; label: string; unit: string; rate: string;
  source?: "manual" | "produksi" | "hari_kerja" | "bagi_hasil"; operators?: string[]; eligible?: string[];    // G26-2: "Diisi lewat"
  // G43-1a: «Dicatat per hari» options (backend piece_rates.py); kept as they are when other fields are edited
  per_day?: { unit: string; full_from: string; short: "half" | "none" } | null;
  ask_tool?: boolean; own_rates?: Record<string, string>; from_codes?: string[];
  // G43-2a: «Bagi hasil kendaraan»: (ongkos - solar) x share%; G43-2b: Daftar gaji column ("" = automatic)
  share?: string; fuel_price?: string; routes?: PieceRoute[];
  column?: "" | "base" | "piece" | "meal" | "other_earning";
  // G48: «Periode» ("" = the payroll's own) and, for «Hari kerja», 2x above so many hours a day ("" = never)
  period?: "" | "calendar"; extra_over?: string;
}
export interface PieceRoute { code?: string; name: string; fare: string; liters: string; from: string }
export const DKCB_NIGHT_RULES: NightRule[] = [
  { until: "01:59", start: "10:00" }, { until: "04:00", start: "13:00" }, { until: "", start: "" },
];

export interface PayrollSettings {
  period_start_day:             number;
  pay_day:                      number;
  daily_divisor:                number;
  overtime_mode:                "pp35" | "flat";
  overtime_rounding:            "exact" | "nearest_half" | "down_half" | "half_down";
  flat_overtime_hour:           string;
  flat_rest_day:                string;
  meal_rule:                    "none" | "overtime_day" | "present_day" | "late_out";
  meal_allowance:               string;
  meal_late_after:              string;   // "19:00:00" (G12d)
  meal_midnight_extra:          boolean;  // G12e
  breakfast_allowance:          string;
  breakfast_before:             string;   // "07:00:00"
  overtime_min_minutes:         number;
  overtime_daily_cap_minutes:   number | null;   // G12g: null = no cap in Setujui massal
  night_ot_rules:               NightRule[];
  piece_rates:                  PieceRateRow[];  // G26-1
  late_fine_per_minute:         string;
  late_tolerance_minutes:       number;
  single_tap_half_day?:         boolean;  // G17-1
  ask_days_after?:              number;   // G35-1: lupa finger / tugas luar, days after the period
  ask_missing_out?:             boolean;  // G33-6: Saran SeeGaji asks about a missing pulang
  ask_missing_out_minutes?:     number;   // G33-6: ... a lone tap this long before the shift
  late_permit_fine?:            boolean;  // G25-5b-3: izin terlambat (disetujui atasan) tetap didenda per menit
  late_rules?:                  LateRuleVersion[];   // G25-5a2: one table with start dates (backend engine.py)
  kasbon_requests?:             Partial<KasbonRulesJson>;   // G29-3: pengajuan kasbon dari HP ({} = OFF)
  breakfast_needs_overtime?:    boolean;  // G13-4: breakfast only with an SPL (paid overtime that day)
  meal_needs_overtime?:         boolean;  // G23-1: 'pulang malam' meal only with that day's overtime approved
  bpjs_base_includes_allowance: boolean;
  jkk_rate:                     string;
  minimum_wage:                 string;
  jp_wage_cap?:                 string;   // G16-1: 0 = not entered
  jp_employee_by_company?:      boolean;  // G16-1
  pph21_late_reduces_bruto?:    boolean;  // G16-1
  pph21_company_jht_in_bruto?:  boolean;  // G16-1
  pph21_tax_month?:             MasaMode;                 // G16-2; G16-5a: "earliest" = the law (default, new companies)
  pph21_tax_month_since?:       string | null;            // G16-5a: periods ending on or after (1st of a month)
  pph21_tax_month_history?:     { mode: MasaMode; since: string | null }[];   // G16-5a: earlier rules (read-only)
  pph21_company_jp_in_bruto?:   boolean;                  // G16-5a (D78)
  overtime_source?:             "decision" | "spl";       // G17-E1: Persetujuan lembur
  separation_pay_months?:       string;   // G16-4: uang pisah in months of upah (Pasal 233)
  small_business?:              boolean;  // G16-4: usaha mikro / kecil (Pasal 250)
  pph21_enabled?:               boolean;  // G16-3: PPh 21 on the slip
  slip_place:                   string;
  slip_signer:                  string;
  phone_slips?:                 import("@/lib/api/phoneSlips").PhoneSlipRules;   // G42: Slip gaji di HP
  rekap_signatures?:            import("@/components/payroll/RekapSignatures").SignatureBox[];   // G43-3a: Cetak rekapan
  updated_at:                   string;
}

// G16-5a: masa pajak (PMK 168/2023 Pasal 19: whichever comes first, payment or the end of the period)
export type MasaMode = "earliest" | "paid" | "period_end";
export const MASA_LABELS: Record<MasaMode, string> = {
  earliest: "Yang lebih dulu: dibayar atau periode selesai (sesuai aturan)",
  period_end: "Bulan periode berakhir",
  paid: "Bulan dibayar",
};
export interface MasaWarning { kind: "double" | "gap" | "midyear"; masa: string; text: string }
export interface MasaMove { run: string; before: string; after: string }
export class MasaConfirmNeeded extends Error {
  warnings: MasaWarning[];
  moves: MasaMove[];
  constructor(warnings: MasaWarning[], moves: MasaMove[]) {
    super("Perubahan masa pajak perlu dikonfirmasi.");
    this.name = "MasaConfirmNeeded";
    this.warnings = warnings;
    this.moves = moves;
  }
}

/** G36-3: days that count as absent or ½ day only because the machine file isn't in yet (attendance/coverage.py). */
export interface MachineGap { until: string; first: string; last: string; until_text: string; days_text: string; people: number }

export interface RunSummary {
  id:            string;
  name:          string;
  status:        "draft" | "locked";
  status_label:  string;
  period_start:  string;
  period_end:    string;
  pay_date:      string | null;
  calculated_at: string | null;
  locked_at:     string | null;
  locked_by:     string | null;
  people:        number;
  gross:         string;
  deductions:    string;
  net:           string;
  employer_cost: string;
  warnings:      number;
  notes?:        number;                  // G18-0: soft wage notes (not warnings)
  negative?:     number;                  // G17-0: people whose net pay is below zero (blocks locking)
  typed_items?:  number;                  // G13 part 2: lost when the run is deleted
  masa?:         string;                  // G16-5a: masa pajak PPh 21 ("Oktober 2026")
  masa_frozen?:  boolean;                 // G16-5a: frozen when the payroll was locked
  masa_rule?:    string;
  corrections?:  number;
  waiting_requests?: { total: number; text: string } | null;   // G35-1: no atasan answered yet (draft runs)
  machine_gap?: MachineGap | null;                             // G36-3 (draft runs)
  calendar?: CalendarPeople | null;                            // G48 (draft runs)
}

/** G48: people paid by calendar month (a tarif with that period) and up to where their work is recorded */
export interface CalendarPeople {
  start: string; until: string; over: boolean; labels: string[]; people: { name: string; last: string | null }[];
}

export interface RegisterColumn { code: string; label: string; side: "earnings" | "deductions" }

export interface RegisterRow {
  id:            string;
  employee:      { id: string; employee_no: string; full_name: string };
  amounts:       Record<string, string>;
  gross:         string;
  deductions:    string;
  net:           string;
  warning_count: number;
  note_count?:   number;                  // G18-0
  corrected:     boolean;
  present_days:  number;
  absent_days:   number;
  review_days:   number;
  exempt_days?:  number;                  // G12i: days counted as worked without tapping
  exempt_reason?: string;
  negative?:     boolean;                 // G17-0: net pay below zero
}

export interface RunDetail { run: RunSummary; columns: RegisterColumn[]; rows: RegisterRow[] }

export interface SlipLine { code: string; label: string; amount: string; quantity: string | null; unit: string }

export interface PayItem {
  id:        string;
  kind:      "earning" | "deduction";
  code:      string;
  label:     string;
  amount:    string;
  quantity:  string | null;
  unit:      string;
  recurring: boolean;
  note:      string;
}

export interface LineNumbers {
  present_days:      number;
  absent_days:       number;
  unpaid_leave_days: number;
  paid_leave_days:   number;
  outside_days:      number;
  overtime:          { date: string; minutes: number; rest_day: boolean }[];
  late_minutes:      number;
  meal_days:         number;
  review_days:       number;
  unpaid_days:       number;
  leave:             Record<string, number>;
}

export interface LineDetail {
  id:              string;
  employee:        { id: string; employee_no: string; full_name: string; pay_type: string; pay_type_label: string;
                     base_rate: string; bpjs_tk_enrolled: boolean };
  auto:            LineNumbers;
  override:        Record<string, string>;
  note:            string;
  override_fields: Record<string, string>;
  items:           PayItem[];
  result:          { earnings: SlipLine[]; deductions: SlipLine[]; employer: SlipLine[]; warnings: string[];
                     notes?: string[] };                       // G18-0
  gross:           string;
  deductions:      string;
  net:             string;
  employer_cost:   string;
  loan_balance:    string | null;
}

export interface SlipBook {
  company: { name: string; address: string; phone: string; logo: string | null };   // G33-1: from Profil perusahaan
  run:     { id: string; name: string; status: string; draft: boolean; period: string; pay_date: string };
  place:   string;
  signer:  string;
  slips:   { line_id: string; employee: { employee_no: string; full_name: string; position: string };
             earnings: SlipLine[]; deductions: SlipLine[]; gross: string; deductions_total: string; net: string;
             loan_balance: string | null; leave_left: number | null;
             company_tax?: string }[];                                   // G23-2: PPh 21 paid by the company
}

export interface TransferList {
  run:      { id: string; name: string; pay_date: string | null };
  rows:     { employee_no: string; full_name: string; bank_name: string; account_no: string; account_name: string;
              amount: string; problem: string }[];
  total:    string;
  ready:    number;
  problems: number;
}

// G18-1: "Aturan perusahaan vs UU" (backend/apps/payroll/law_check.py)
export interface LawRow {
  key:       string;
  status:    "ok" | "differs" | "found" | "missing";
  title:     string;
  company:   string;
  law:       string;
  article:   string;
  link:      string;
  link_text: string;
  people:    string[];
  changed:   string;
}
export interface LawCheck { law: string; effective: string; as_of: string; rows: LawRow[] }

// G16-2: saldo awal PPh 21 (backend/apps/payroll/opening_views.py)
export interface OpeningCheck { kind: "overlap" | "gap" | "before_join" | "no_range"; level: "red" | "amber"; text: string;
                              short?: string }                                    // G16-5b.1: the row's short line
export interface OpeningRow {
  employee: { id: string; employee_no: string; full_name: string; status: string };
  months: number; bruto: string; pph: string; iuran: string; note: string; saved: boolean;
  masa_from: number | null; masa_to: number | null; masa_text: string;           // G16-5b
  seegaji_masa: string[]; checks: OpeningCheck[];
}
export interface OpeningList {
  year: number; tax_month: MasaMode; tax_month_label: string;
  runs: { name: string; masa: string; frozen?: boolean }[]; december_run: string | null;
  masa_warnings?: MasaWarning[];                                                  // G16-5a
  rows: OpeningRow[]; totals: { people: number; bruto: string; pph: string; overlap: number; amber: number };
}
export interface OpeningImport {
  year: number; saved: boolean; errors: number;
  rows: { line: number; employee_no: string; full_name: string; months: number; bruto: string; pph: string;
          iuran: string; errors: string[]; masa_text: string; checks: OpeningCheck[] }[];
  totals: { people: number; bruto: string; pph: string };
}

// G16-3: shown next to the "Hitung PPh 21 di slip" switch
export interface Pph21Readiness { year: number; missing_opening: number; ptkp_unchecked: number; december_run: string | null;
                                  opening_overlap?: number }                              // G16-5b

export const payrollApi = {
  async pph21Readiness(): Promise<Pph21Readiness> {                       // G16-3
    const { data } = await api.get("/api/hr/payroll/settings/");
    return data.pph21_readiness;
  },
  async openings(year: number): Promise<OpeningList> {                    // G16-2
    const { data } = await api.get("/api/hr/payroll/pph21-opening/", { params: { year } });
    return data;
  },
  async saveOpening(body: { employee_id: string; year: number; months: number; bruto: string; pph: string;
                            iuran: string; masa_from: number | null; masa_to: number | null }): Promise<OpeningList> {
    const { data } = await api.patch("/api/hr/payroll/pph21-opening/", body);
    return data;
  },
  async importOpenings(year: number, file: File, commit: boolean): Promise<OpeningImport> {
    const form = new FormData();
    form.append("year", String(year));
    form.append("commit", commit ? "1" : "0");
    form.append("file", file);
    const { data } = await api.post("/api/hr/payroll/pph21-opening/import/", form);
    return data;
  },
  async lawCheck(): Promise<LawCheck> {                                    // G18-1
    const { data } = await api.get("/api/hr/payroll/law-check/");
    return data;
  },
  async slips(runId: string, lineId?: string): Promise<SlipBook> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/slips/`, { params: lineId ? { line: lineId } : {} });
    return data;
  },
  async daftarGaji(runId: string, filename: string): Promise<void> {                          // G24-1
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/daftar-gaji/`, { responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = filename;
    link.click();
    URL.revokeObjectURL(link.href);
  },
  async transfers(runId: string): Promise<TransferList> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/transfers/`);
    return data;
  },
  async settings(): Promise<PayrollSettings> {
    const { data } = await api.get("/api/hr/payroll/settings/");
    return data.settings;
  },
  /** G16-5a: a masa change that moves or doubles a masa comes back as MasaConfirmNeeded; save again with confirm. */
  async saveSettings(body: Partial<PayrollSettings>, confirmMasa = false): Promise<PayrollSettings> {
    try {
      const { data } = await api.patch("/api/hr/payroll/settings/", confirmMasa ? { ...body, confirm_masa: true } : body);
      return data.settings;
    } catch (e) {
      const r = (e as { response?: { status?: number; data?: { needs_confirm?: boolean; warnings?: MasaWarning[];
                                                                    moves?: MasaMove[] } } }).response;
      if (r?.status === 409 && r.data?.needs_confirm) throw new MasaConfirmNeeded(r.data.warnings ?? [], r.data.moves ?? []);
      throw e;
    }
  },
  async runs(): Promise<RunSummary[]> {
    const { data } = await api.get("/api/hr/payroll/runs/");
    return data.runs;
  },
  async machineGap(month: string): Promise<MachineGap | null> {                                        // G36-3
    const { data } = await api.get("/api/hr/payroll/machine-gap/", { params: { month }, timeout: 60000 });
    return data.machine_gap;
  },
  async createRun(month: string): Promise<RunSummary> {
    const { data } = await api.post("/api/hr/payroll/runs/", { month }, { timeout: 120000 });
    return data.run;
  },
  async run(id: string): Promise<RunDetail> {
    const { data } = await api.get(`/api/hr/payroll/runs/${id}/`);
    return data;
  },
  async deleteRun(id: string, confirm = ""): Promise<void> {
    await api.delete(`/api/hr/payroll/runs/${id}/`, { params: confirm ? { confirm } : {} });
  },
  async recalculate(id: string): Promise<RunDetail> {
    const { data } = await api.post(`/api/hr/payroll/runs/${id}/recalculate/`, {}, { timeout: 120000 });
    return data;
  },
  async lock(id: string, action: "lock" | "reopen", note = ""): Promise<RunSummary> {
    const { data } = await api.post(`/api/hr/payroll/runs/${id}/lock/`, { action, note }, { timeout: 120000 });
    return data.run;
  },
  async line(runId: string, lineId: string): Promise<LineDetail> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/lines/${lineId}/`);
    return data.line;
  },
  /** G21-2: only this person's line read again from attendance (after HR fixed one of their days). */
  async recalcLine(runId: string, lineId: string): Promise<{ changed: boolean; net_before: string; line: LineDetail }> {
    const { data } = await api.post(`/api/hr/payroll/runs/${runId}/lines/${lineId}/recalculate/`, {}, { timeout: 60000 });
    return data;
  },
  async saveLine(runId: string, lineId: string, body: { override?: Record<string, string>; note?: string; loan_balance?: string | null }): Promise<LineDetail> {
    const { data } = await api.patch(`/api/hr/payroll/runs/${runId}/lines/${lineId}/`, body);
    return data.line;
  },
  async addItem(runId: string, lineId: string, body: Omit<PayItem, "id" | "code" | "quantity" | "unit"> &
                { quantity?: string | null; unit?: string }): Promise<LineDetail> {
    const { data } = await api.post(`/api/hr/payroll/runs/${runId}/lines/${lineId}/items/`, body);
    return data.line;
  },
  async deleteItem(runId: string, itemId: string): Promise<LineDetail> {
    const { data } = await api.delete(`/api/hr/payroll/runs/${runId}/items/${itemId}/`);
    return data.line;
  },
  async itemGrid(runId: string): Promise<ItemGrid> {                                    // G13
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/items/grid/`);
    return data;
  },
  async saveItemGrid(runId: string, body: ItemGridSave): Promise<ItemGrid> {
    const { data } = await api.post(`/api/hr/payroll/runs/${runId}/items/grid/`, body, { timeout: 120000 });
    return data;
  },
};

// G13 part 2: loans. Mirrors backend/apps/payroll/loan_views.py.
export interface Loan {
  id: string; employee: { id: string; employee_no: string; full_name: string };
  amount: string; installment: string; kasbon: boolean; start_month: string; start_label: string; note: string;
  state: "active" | "paid" | "cancelled"; state_label: string; paid: string; planned: string; remaining: string;
  this_month: { run: string; run_name: string; amount: string } | null;
  history: { run: string; amount: string; locked: boolean }[];
  plan: string;                    // G17-9: "Berikutnya 6× Rp 300.000 + 1× Rp 100.000, lunas Mei 2027"
  original_amount: string | null;  // G17-9: the full loan / what a kasbon asked for (reading only)
  from_book?: string | null;       // G40-1: "Dari buku Excel <file>"
}
export interface LoanRun { month: string; name: string; locked: boolean }
export interface LoanOpenRun { run: string; name: string; month: string }
export const loanApi = {
  async loans(show: "active" | "all"): Promise<{ loans: Loan[]; total_remaining: string; open_run: LoanOpenRun | null; runs: LoanRun[] }> {
    const { data } = await api.get("/api/hr/payroll/loans/", { params: { show } });
    return data;
  },
  async createLoan(body: { employee: string; amount: string; installment: string; start_month: string; note: string; original_amount?: string }): Promise<Loan> {
    const { data } = await api.post("/api/hr/payroll/loans/", body, { timeout: 120000 });
    return data.loan;
  },
  async updateLoan(id: string, body: { installment?: string; note?: string; original_amount?: string; amount?: string; start_month?: string;   // G17-11
                                       run?: string; this_month?: string; action?: "cancel" }): Promise<Loan> {
    const { data } = await api.patch(`/api/hr/payroll/loans/${id}/`, body, { timeout: 120000 });
    return data.loan;
  },
};

// G40-1: "Upload buku pinjaman". Mirrors backend/apps/payroll/loan_book.py + loan_book_views.py.
export type BookField = "employee_no" | "name" | "old" | "asked" | "approved" | "deducted" | "remaining" | "installment" | "note";
export type BookStatus = "baru" | "berubah" | "sama" | "lunas" | "kosong" | "cek" | "isi" | "nama" | "error" | "lewati";
export interface BookPerson { id: string; employee_no: string; full_name: string }
export interface BookRow {
  row: number;
  file: { name: string; employee_no: string; note: string } & Partial<Record<BookField, string | null>>;
  employee: BookPerson | null; match: "no" | "exact" | "mirip" | "chosen" | "ambiguous" | "none"; candidates: BookPerson[];
  status: BookStatus; text: string; warnings: string[]; needs: ("installment" | "installment_new")[];
  needs_optional?: "installment"[];
  book: { owed: string; running: string; new: string; deduct: string | null } | null;
  seegaji: { owed: string; deduct: string } | null;
  why: string[];                                   // G40-1b: the figures behind "Kenapa?"
  typed: { run: string; total: string; replaced?: boolean; conflict?: boolean } | null;
}
export interface BookChoice { employee?: string; installment?: string; installment_new?: string }
export interface BookOptions {
  sheet?: string; header_row?: number; columns?: Partial<Record<BookField, number>>; month?: string; paid?: boolean;
  rows?: Record<string, BookChoice>; remember?: boolean;
}
export interface BookUpload {
  id: string; file: string; sheet: string; kind: string; book_month: string | null; book_label: string | null; paid: boolean;
  start_label: string; at: string; by: string; created: number; updated: number; typed: number;
  undone: boolean; undone_at: string | null; can_undo: boolean; why_not: string | null;
}
export interface BookResult {
  success: boolean; file: string; checksum: string; saved: boolean; message?: string;
  sheets: string[]; sheet: string; header_row: number | null; head_rows: { row: number; text: string }[];
  headers: { index: number; letter: string; title: string }[];
  columns: Partial<Record<BookField, number>>; recognised: Partial<Record<BookField, number>>;
  fields: { key: BookField; label: string }[]; kind: "monthly" | "balance" | null; remembered: boolean;
  detected_month?: string | null; month?: string; month_label?: string; paid?: boolean; paid_suggested?: boolean;
  start_month?: string; start_label?: string; open_month?: string; locked_months?: string[];
  rows: BookRow[]; counts: Partial<Record<BookStatus, number>>; will_save?: number;
  totals: { owed_file: string; owed_seegaji: string; match: boolean;
            others: (BookPerson & { owed: string; loans: number })[];
            gap: { name: string; row: number; status: BookStatus; file: string; seegaji: string }[];
            deduct_file?: string; deduct_seegaji?: string; deduct_match?: boolean } | null;
  typed?: { run: string; people: number; total: string; replaced: number; conflict: number; names: string[] } | null;
  problem: string | null; upload?: BookUpload;
}
export const loanBookApi = {
  async run(file: File, options: BookOptions, commit = false, checksum?: string): Promise<BookResult> {
    const f = new FormData();
    f.append("file", file, file.name);
    f.append("commit", commit ? "1" : "0");
    f.append("options", JSON.stringify(options));
    if (checksum) f.append("checksum", checksum);
    const { data } = await api.post("/api/hr/payroll/loans/book/", f, { timeout: 300000 });
    return data;
  },
  async template(month?: string): Promise<void> {
    const { data } = await api.get("/api/hr/payroll/loans/book/template/", { params: month ? { month } : {}, responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = `Buku_pinjaman_SeeGaji${month ? `_${month}` : ""}.xlsx`;
    link.click();
    URL.revokeObjectURL(link.href);
  },
  async uploads(): Promise<BookUpload[]> {
    const { data } = await api.get("/api/hr/payroll/loans/book/uploads/");
    return data.uploads;
  },
  async undo(id: string): Promise<{ message: string; upload: BookUpload }> {
    const { data } = await api.post(`/api/hr/payroll/loans/book/uploads/${id}/undo/`, {}, { timeout: 120000 });
    return data;
  },
};

// G13 part 1: manual items for everyone in one table. Mirrors backend/apps/payroll/item_grid.py.
export interface GridColumn {
  code: string; label: string; kind: "earning" | "deduction"; standard: boolean; recurring: boolean; count: number;
  unit?: string | null; rate?: string | null;                     // G26-1: a quantity column (m3 x rate)
  source?: "manual" | "produksi" | "hari_kerja" | "bagi_hasil" | null;   // G26-2: "produksi" = read-only here
  made?: boolean;                                                 // G43-1a: worked out by payroll (read-only)
}
export interface ItemGridRow {
  line: string; employee: { id: string; employee_no: string; full_name: string };
  cells: Record<string, string>; multi: string[]; loan_balance: string | null; net: string;
  qty?: Record<string, string>; rate_used?: Record<string, string>;   // G26-1
}
export interface ItemGrid {
  run: { id: string; name: string; locked: boolean }; columns: GridColumn[]; rows: ItemGridRow[];
  changed?: number; recalculated?: number;
}
export interface ItemGridSave {
  cells: { line: string; code: string; amount?: string; quantity?: string }[];               // G26-1: quantity
  columns: { code: string; label?: string; kind?: string; recurring?: boolean }[];
  loan_balance: { line: string; value: string | null }[];
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

/** "26 Sep – 25 Okt 2026" from two YYYY-MM-DD strings (no timezone involved). */
export function periodLabel(start: string, end: string): string {
  const [y1, m1, d1] = start.split("-").map(Number);
  const [y2, m2, d2] = end.split("-").map(Number);
  return y1 === y2 ? `${d1} ${MONTHS[m1 - 1]} – ${d2} ${MONTHS[m2 - 1]} ${y2}`
                   : `${d1} ${MONTHS[m1 - 1]} ${y1} – ${d2} ${MONTHS[m2 - 1]} ${y2}`;
}

export function dayLabel(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}
