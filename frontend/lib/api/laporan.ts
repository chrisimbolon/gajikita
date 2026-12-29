// =============================================================================
// === frontend/lib/api/laporan.ts ===
// Laporan (G27-1, 5 Des 2026). For a start: the Daftar gaji on the screen, the same rows as "Daftar gaji (Excel)"
// (backend/apps/payroll/daftar_gaji.py report(): one build, one column list, so screen and Excel never differ).
// G27-2: and "BPJS & PPh 21" (backend/apps/payroll/bpjs_pph21.py report(), the Excel is written from the same data).
// Money comes as strings ("4133750.00"); a column value is null when it doesn't apply.
// =============================================================================
import api from "@/lib/api";

export interface DgColumn { key: string; title: string; group: "A" | "B" | "total"; band: "A" | "B" | "closing" }   // band: G45-4a

export interface DgRow {
  no: number;
  employee: { id: string; employee_no: string; full_name: string; position: string };
  left: string | null;                     // "keluar 20/10/2026" when the person left in the period
  identity: Record<string, string>;        // G45-4a: data karyawan of the view, NIK / NPWP / account masked by the server
  values: Record<string, string | null>;
  check: string | null;                    // A - B + C differs from Penerimaan by this much (never silent)
}

export interface DgSection { key: "tetap" | "tidak_tetap"; title: string; short: string; rows: DgRow[]; subtotal: Record<string, string> }

export interface DaftarGaji {
  run: { id: string; name: string; organization: string; period_start: string; period_end: string;
         pay_date: string | null; is_locked: boolean };
  view: { id: string; name: string };      // G45-4a: "standard" or a saved view
  identity: { key: string; title: string; personal: boolean }[];
  hidden: { key: string; title: string; amount: string; people: number }[];   // not shown, but holds money
  columns: DgColumn[];
  sections: DgSection[];
  total: Record<string, string>;
  note: string;
}

// ── G45-4a: the saved column views (backend/apps/payroll/report_views.py) ──
export const STANDARD_VIEW = "standard";
export interface ViewColumn { key: string; title?: string }
export interface ReportView { id: string; name: string; columns: ViewColumn[] }
export interface ReportCatalog {
  run: string;                             // the payroll whose items are offered
  views: ReportView[];
  groups: { key: "identity" | "A" | "B" | "closing"; title: string;
            columns: { key: string; title: string; personal: boolean; always: boolean; parent: string | null }[] }[];
  templates: { standard: ViewColumn[]; full: ViewColumn[] };
}

export type BpGroup = "wage" | "tk_pay" | "tk_company" | "tk_total" | "pph" | "pph_total";
export interface BpColumn { key: string; title: string; group: BpGroup }

export interface BpRow {
  no: number;
  employee: { id: string; employee_no: string; full_name: string; position: string };
  ptkp: string;
  ter: string;                             // TER category A / B / C ("?" when the PTKP status is unknown)
  pph21_how: "" | "gross-up" | "ditanggung";
  bpjs_tk: boolean;                        // false: the slip says "Belum terdaftar BPJS Ketenagakerjaan"
  values: Record<string, string | null>;   // bpjs_wage is null on slips calculated before G27-2
}

export interface BpjsPph21 {
  run: DaftarGaji["run"];
  masa: string;                            // "November 2026"
  masa_frozen: boolean;
  pph21_enabled: boolean;
  groups: Record<BpGroup, string | null>;  // null: a single column, its own title is the header
  columns: BpColumn[];
  rows: BpRow[];
  total: Record<string, string>;
  summary: { tk_from_pay: string; tk_company: string; tk_total: string; pph_total: string };
  not_enrolled: number;
  missing_wage: number;
  note: string;
}

function save(data: Blob, filename: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

export const laporanApi = {
  async daftarGaji(runId: string, view: string = STANDARD_VIEW): Promise<DaftarGaji> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/daftar-gaji/data/`, { params: { view }, timeout: 120000 });
    return data;
  },
  async daftarGajiExcel(runId: string, view: string, filename: string): Promise<void> {        // G45-4b
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/daftar-gaji/`, { params: { view }, responseType: "blob", timeout: 120000 });
    save(data as Blob, filename);
  },
  async views(run: string): Promise<ReportCatalog> {
    return { ...(await api.get("/api/hr/payroll/report-views/", { params: { run } })).data, run };
  },
  async saveView(body: { id?: string; name: string; columns: ViewColumn[] }, run: string): Promise<ReportCatalog & { saved: string; message: string }> {
    return { ...(await api.post("/api/hr/payroll/report-views/", body, { params: { run } })).data, run };
  },
  async deleteView(id: string, run: string): Promise<ReportCatalog> {
    return { ...(await api.delete(`/api/hr/payroll/report-views/${id}/`, { params: { run } })).data, run };
  },
  async bpjsPph21(runId: string): Promise<BpjsPph21> {                                         // G27-2
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/bpjs-pph21/data/`, { timeout: 120000 });
    return data;
  },
  async bpjsPph21Excel(runId: string, filename: string): Promise<void> {                       // G27-2
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/bpjs-pph21/`, { responseType: "blob", timeout: 120000 });
    save(data as Blob, filename);
  },
};
