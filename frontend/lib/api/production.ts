// =============================================================================
// === frontend/lib/api/production.ts ===
// Produksi (G26-2, 3 Des 2026): kubikasi / bongkar semen entered every day by the operator (an employee, on the
// phone), paid by itself. Mirrors backend/apps/payroll/production.py.
// =============================================================================
import api from "@/lib/api";

export interface ProdPerson { id: string; full_name: string; employee_no: string }
export interface ProdEntry {
  id: string; code: string; date: string; employee: ProdPerson; quantity: string; unit: string; ref: string;
  note: string; source: "phone" | "hr"; entered_by: string; entered_at: string; can_delete: boolean;
}
/** the operator's phone: what he fills in (no rupiah) */
export interface OperatorJenis { code: string; label: string; unit: string; people: ProdPerson[]; entries: ProdEntry[] }
export interface OperatorHome {
  employee: ProdPerson; today: string; earliest: string; jenis: OperatorJenis[]; message?: string;
}
export interface EntryBody { code: string; date: string; employee: string; quantity: string; ref: string; note: string }
/** G26-3 "Isi per hari": each person's total for that date ("" or "0" = nothing that day) */
export interface DayBody { code: string; date: string; rows: { employee: string; quantity: string }[] }

/** HR: one period */
export interface HrJenis {
  // G38-3: rate / amount / total_amount are not sent to a Staf HR
  code: string; label: string; unit: string; rate?: string; operators: string[]; eligible: ProdPerson[];
  people: { employee: ProdPerson; eligible: boolean; quantity: string; amount?: string; entries: number }[];
  total_quantity: string; total_amount?: string; entries: ProdEntry[];
}
export interface HrProduction {
  period: { start: string; end: string; locked: boolean; run: { id: string; name: string } | null };
  jenis: HrJenis[];
}

export const productionApi = {
  async brief(): Promise<number> {
    const { data } = await api.get("/api/worker/production/", { params: { brief: 1 } });
    return Number(data.jenis) || 0;
  },
  async home(): Promise<OperatorHome> {
    const { data } = await api.get("/api/worker/production/");
    return data;
  },
  async add(body: EntryBody): Promise<OperatorHome> {
    const { data } = await api.post("/api/worker/production/", body);
    return data;
  },
  async saveDay(body: DayBody): Promise<OperatorHome> {                                    // G26-3
    const { data } = await api.post("/api/worker/production/day/", body);
    return data;
  },
  async remove(id: string): Promise<OperatorHome> {
    const { data } = await api.post(`/api/worker/production/${id}/delete/`, {});
    return data;
  },
  // HR
  async period(month: string): Promise<HrProduction> {
    const { data } = await api.get("/api/hr/production/", { params: month ? { month } : {} });
    return data;
  },
  async hrAdd(body: EntryBody): Promise<{ message: string }> {
    const { data } = await api.post("/api/hr/production/", body);
    return data;
  },
  async hrSaveDay(body: DayBody): Promise<{ message: string; changed: number }> {         // G26-3
    const { data } = await api.post("/api/hr/production/day/", body);
    return data;
  },
  async hrRemove(id: string): Promise<{ message: string }> {
    const { data } = await api.delete(`/api/hr/production/${id}/`);
    return data;
  },
};

/** "3.50" -> "3,5" (id-ID, no thousands dots: a quantity, not money) */
export function qtyText(q: string | number): string {
  return new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2, useGrouping: false }).format(Number(q));
}
