// =============================================================================
// === frontend/lib/api/laporan.ts ===
// Laporan (G27-1, 5 Des 2026). For a start: the Daftar gaji on the screen, the same rows as "Daftar gaji (Excel)"
// (backend/apps/payroll/daftar_gaji.py report(): one build, one column list, so screen and Excel never differ).
// G27-2: and "BPJS & PPh 21" (backend/apps/payroll/bpjs_pph21.py report(), the Excel is written from the same data).
// Money comes as strings ("4133750.00"); a column value is null when it doesn't apply.
// =============================================================================
import api from "@/lib/api";

export interface DgColumn { key: string; title: string; group: "A" | "B" | "total" }

export interface DgRow {
  no: number;
  employee: { id: string; employee_no: string; full_name: string; position: string };
  left: string | null;                     // "keluar 20/10/2026" when the person left in the period
  values: Record<string, string | null>;
  check: string | null;                    // A - B + C differs from Penerimaan by this much (never silent)
}

export interface DgSection { key: "tetap" | "tidak_tetap"; title: string; short: string; rows: DgRow[]; subtotal: Record<string, string> }

export interface DaftarGaji {
  run: { id: string; name: string; organization: string; period_start: string; period_end: string;
         pay_date: string | null; is_locked: boolean };
  columns: DgColumn[];
  sections: DgSection[];
  total: Record<string, string>;
  note: string;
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
  async daftarGaji(runId: string): Promise<DaftarGaji> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/daftar-gaji/data/`, { timeout: 120000 });
    return data;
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
