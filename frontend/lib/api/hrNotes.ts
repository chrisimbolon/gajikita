// =============================================================================
// G28-4 (8 Des 2026) — Catatan HR: SeeGaji's own template (one row per exception), preview, save.
// =============================================================================
import api from "@/lib/api";

export interface HrNoteRow {
  row: number; date: string | null; employee_no: string; name: string; what: string; reason: string;
  ok: boolean; message: string | null;
  before?: string; after?: string; delta?: string; before_label?: string; after_label?: string; consequences?: string[];
}

export interface HrNotesResult {
  file: string; checksum: string; saved: boolean;
  counts: { rows: number; saved: number; refused: number; people: number };
  total_before: string; total_after: string; delta: string;
  people: { employee_no: string; name: string; rows: number; before: string; after: string; delta: string }[];
  rows: HrNoteRow[];
}

export const hrNotesApi = {
  async downloadTemplate(): Promise<void> {
    const { data } = await api.get("/api/hr/attendance/hr-notes/template/", { responseType: "blob" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data as Blob);
    link.download = "Template_Catatan_HR_SeeGaji.xlsx";
    link.click();
    URL.revokeObjectURL(link.href);
  },
  /** commit false = the preview (nothing saved); commit true = save, only with the preview's checksum. */
  async upload(file: File, commit: boolean, checksum?: string): Promise<HrNotesResult> {
    const f = new FormData();
    f.append("file", file, file.name);
    f.append("commit", commit ? "1" : "0");
    if (checksum) f.append("checksum", checksum);
    const { data } = await api.post("/api/hr/attendance/hr-notes/import/", f, { timeout: 300000 });
    return data;
  },
};
