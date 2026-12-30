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
  tool?: string;                                                  // G43-1a: alat / kendaraan
  route?: string;                                                 // G43-2a: bagi hasil (a route code)
}
export interface ProdRoute { code: string; name: string }        // G43-2a
/** the operator's phone: what he fills in (no rupiah). G43-1a: unit = what is entered (trip); ask_tool. */
export interface OperatorJenis {
  code: string; label: string; unit: string; people: ProdPerson[]; entries: ProdEntry[]; ask_tool?: boolean;
  shared?: boolean; routes?: ProdRoute[];                         // G43-2a: bagi hasil, trips by route
}
export interface OperatorHome {
  employee: ProdPerson; today: string; earliest: string; jenis: OperatorJenis[]; message?: string;
}
export interface EntryBody {
  code: string; date: string; employee: string; quantity: string; ref: string; note: string; tool?: string;
  route?: string;                                                 // G43-2a
}
/** G43-2a: Isi solar. price empty = the rate's fuel price */
export interface FuelBody { code: string; employee: string; date: string; liters: string; price: string; tool: string; note: string }
export interface FuelFill {
  id: string; code: string; date: string; liters: string; rate?: string; amount?: string; tool: string; note: string;
  entered_by: string; entered_at: string; can_delete: boolean;
}
/** G26-3 "Isi per hari": each person's total for that date ("" or "0" = nothing that day) */
export interface DayBody { code: string; date: string; rows: { employee: string; quantity: string }[] }

/** HR: one period */
export interface HrJenis {
  // G38-3: rate / amount / total_amount are not sent to a Staf HR
  code: string; label: string; unit: string; rate?: string; operators: string[]; eligible: ProdPerson[];
  people: { employee: ProdPerson; eligible: boolean; quantity: string; paid_quantity?: string; amount?: string;
            entries: number }[];
  total_quantity: string; total_amount?: string; entries: ProdEntry[];
  paid_unit?: string; rule?: string; ask_tool?: boolean;          // G43-1a: «Jadi hari» (unit = trip, paid_unit = hari)
  shared?: boolean; share?: string | null; routes?: ProdRoute[];  // G43-2a: bagi hasil
  start?: string; end?: string; calendar?: boolean;               // G48: the dates this rate pays in this payroll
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
  async person(month: string, employee: string): Promise<PersonPeriod> {                  // G43-1b: «Per karyawan»
    const params: Record<string, string> = {};
    if (month) params.month = month;
    if (employee) params.employee = employee;
    const { data } = await api.get("/api/hr/production/person/", { params });
    return data;
  },
  async downloadPerson(month: string, employee: string, name: string): Promise<void> {
    const { data } = await api.get("/api/hr/production/person/", { params: { month, employee, download: "xlsx" },
                                                                     responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = `Rekapan_${name.replace(/[^A-Za-z0-9]+/g, "_")}_${month}.xlsx`;
    link.click();
    URL.revokeObjectURL(link.href);
  },
  async fuelAdd(body: FuelBody): Promise<{ message: string }> {                           // G43-2a
    const { data } = await api.post("/api/hr/production/fuel/", body);
    return data;
  },
  async fuelRemove(id: string): Promise<{ message: string }> {
    const { data } = await api.delete(`/api/hr/production/fuel/${id}/`);
    return data;
  },
  async dayFix(body: { code: string; employee: string; date: string; value: string; reason: string }): Promise<{ message: string }> {
    const { data } = await api.post("/api/hr/production/day-fix/", body);
    return data;
  },
  async move(body: { employee: string; from: string; to: string; month: string }): Promise<{ message: string }> {   // G48b
    const { data } = await api.post("/api/hr/production/move/", body);
    return data;
  },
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

// G43-1b: «Per karyawan» (backend production.person_payload). rate / amount / net_amount / loan_deduction are not
// sent to a staff role.
export interface PersonDay {
  code: string; date: string; recorded: string; rule: string; value: string; unit: string; can_fix: boolean;
  fix: { reason: string; by: string; at: string } | null;
}
export interface PersonSummary {
  code: string; label: string; source: "produksi" | "hari_kerja" | "bagi_hasil"; unit: string; entry_unit: string; rule: string;
  ask_tool: boolean; from: string[]; recorded: string; quantity: string; days: number; rate?: string;
  own_rate?: boolean; amount?: string;
  // G43-2a: bagi hasil (the *_amount and fuel_price_rate keys are not sent to a staff role)
  share?: string; fares_amount?: string; fuel_amount?: string; net_amount?: string; fuel_liters?: string;
  route_liters?: string; unpriced?: number; fuel_price_rate?: string; routes?: ProdRoute[];
  start?: string; end?: string; calendar?: boolean;               // G48: the dates this rate pays in this payroll
  extra_over?: string | null; twice?: number; eligible?: boolean;  // G48: a second meal above so many hours
}
export interface PersonPeriod {
  period: { start: string; end: string; locked: boolean; run: { id: string; name: string } | null };
  people: (ProdPerson & { position: string })[];
  signatures?: import("@/components/payroll/RekapSignatures").SignatureBox[];   // G43-3a: boxes under Cetak rekapan
  person: (ProdPerson & {
    position: string; entries: ProdEntry[]; days: PersonDay[]; summary: PersonSummary[]; total_amount?: string;
    fuel?: FuelFill[];                                            // G43-2a
    payroll: { line_id: string; net_amount?: string; loan_deduction?: string } | null;
  }) | null;
}

/** G48: the dates a rate pays in this payroll: its own (1–31 Des) or the payroll's */
export const spanOf = (r: { start?: string; end?: string } | undefined, period: { start: string; end: string }) =>
  ({ start: r?.start ?? period.start, end: r?.end ?? period.end });

/** "3.50" -> "3,5" (id-ID, no thousands dots: a quantity, not money) */
export function qtyText(q: string | number): string {
  return new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2, useGrouping: false }).format(Number(q));
}
