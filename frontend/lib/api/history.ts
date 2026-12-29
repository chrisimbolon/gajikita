// =============================================================================
// === frontend/lib/api/history.ts ===
// G45-3b (29 Des 2026): «Riwayat perubahan». Mirrors backend/apps/core/history_views.py (HR, Admin, Pemilik only).
// =============================================================================
import api from "@/lib/api";

export type ActorRole = "owner" | "admin" | "hr" | "staff" | "worker" | "system" | "";
export interface HistoryEntry {
  id: string; at: string; actor: string; role: ActorRole; role_label: string; role_name: string;
  action: string; area: string; area_label: string; summary: string; note: string;
  batch: string;                                           // the same for every line of one bulk action
  changes: { label: string; before: string; after: string }[];
}
export interface Choice { key: string; label: string }
export interface HistoryFilter { from: string; to: string; role: string; area: string; actor: string; q: string }
export interface HistoryPage {
  from: string; to: string; entries: HistoryEntry[]; next: string | null;
  total?: number; roles?: Choice[]; areas?: Choice[]; people?: { id: string; name: string; role_label: string }[];   // first page only
}

const URL_ = "/api/hr/history/";
const filled = (f: object) => Object.fromEntries(Object.entries(f).filter(([, v]) => v));

export const historyApi = {
  async page(f: HistoryFilter, before?: string | null): Promise<HistoryPage> {
    return (await api.get(URL_, { params: { ...filled(f), ...(before ? { before } : {}) } })).data;
  },
  async excel(f: HistoryFilter): Promise<void> {
    const { data } = await api.get(URL_, { params: { ...filled(f), download: "xlsx" }, responseType: "blob", timeout: 120000 });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = `Riwayat_perubahan_${f.from}_${f.to}.xlsx`;
    link.click();
    URL.revokeObjectURL(link.href);
  },
};

/** Lines of one bulk action that stand together become one group. */
export function grouped(rows: HistoryEntry[]): HistoryEntry[][] {
  const out: HistoryEntry[][] = [];
  for (const r of rows) {
    const last = out[out.length - 1]?.[0];
    if (last && r.batch && last.batch === r.batch && last.action === r.action) out[out.length - 1].push(r); else out.push([r]);
  }
  return out;
}
