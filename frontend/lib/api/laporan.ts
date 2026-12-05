// =============================================================================
// === frontend/lib/api/laporan.ts ===
// Laporan (G27-1, 5 Des 2026). For a start: the Daftar gaji on the screen, the same rows as "Daftar gaji (Excel)"
// (backend/apps/payroll/daftar_gaji.py report(): one build, one column list, so screen and Excel never differ).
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

export const laporanApi = {
  async daftarGaji(runId: string): Promise<DaftarGaji> {
    const { data } = await api.get(`/api/hr/payroll/runs/${runId}/daftar-gaji/data/`, { timeout: 120000 });
    return data;
  },
};
