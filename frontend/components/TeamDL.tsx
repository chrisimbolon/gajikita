"use client";
// =============================================================================
// === frontend/components/TeamDL.tsx ===
// Tugas luar (DL), the atasan's side (/absen/tugas-luar, G36-2; was on /absen/lembur). G25-3b (1 Des 2026, Anthony): the worker asks, the atasan
// only approves; final with him, HR approves nothing. Mirrors backend/apps/attendance/team_dl.py (team_dl).
// Approved = a full normal working day, no late fine, no lembur. "Batalkan" undoes his own approval (7 days).
// =============================================================================
import { periodText } from "@/lib/api/leave";
import { DLRequest, OvertimeHome, teamOvertimeApi } from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { Check, Loader2 } from "lucide-react";
import { useState } from "react";

type Done = (h: OvertimeHome) => void;

const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0 };
const COLOR: Record<string, string> = { approved: "#2E7D4F", rejected: "var(--danger)", cancelled: "var(--steel)", pending: "#9A6700" };

export default function TeamDL({ home, onDone }: { home: OvertimeHome; onDone: Done }) {
  const dl = home.team?.dl ?? { waiting: [], recent: [] };
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (id: string, f: () => Promise<OvertimeHome>) => {
    setBusy(id); setError(null);
    try { onDone(await f()); }
    catch (err) { setError(errorMessage(err, "Gagal menyimpan. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(null); }
  };
  const reject = (r: DLRequest) => {
    const note = window.prompt(`Tolak tugas luar ${r.employee.full_name}? Alasan (boleh kosong, terlihat di HP-nya):`, "");
    if (note !== null) run(r.id, () => teamOvertimeApi.decideDL(r.id, "rejected", note));
  };
  const cancel = (r: DLRequest) => {
    if (window.confirm(`Batalkan tugas luar ${r.employee.full_name} ${periodText(r.start, r.end)}? Harinya kembali dihitung dari finger.`)) {
      run(r.id, () => teamOvertimeApi.cancelDL(r.id));
    }
  };
  return (
    <div>
      <div style={{ fontSize: 13, fontWeight: 700, margin: "0 0 2px" }}>Tugas luar (DL) dari tim</div>
      <div style={small}>Karyawan mengajukan di HP-nya, Anda yang memutuskan. Disetujui = hari kerja normal, tanpa lembur.</div>
      {dl.waiting.length === 0 && <div style={{ ...small, marginTop: 6 }}>Tidak ada pengajuan yang menunggu.</div>}
      {dl.waiting.map((r) => (
        <div key={r.id} style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
            <b style={{ fontSize: 14.5 }}>{r.employee.full_name}</b>
            <span style={{ color: COLOR.pending, fontWeight: 700, fontSize: 13 }}>Menunggu Anda</span>
          </div>
          <div style={small}>{periodText(r.start, r.end)} · {r.task}</div>
          {r.can_decide ? (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 8 }}>
              <button className="btn-ghost" disabled={busy !== null} onClick={() => reject(r)} style={{ padding: "10px 0" }}>Tolak</button>
              <button className="btn-rust" disabled={busy !== null} onClick={() => run(r.id, () => teamOvertimeApi.decideDL(r.id, "approved", ""))}
                      style={{ padding: "10px 0", justifyContent: "center", display: "flex", alignItems: "center", gap: 6 }}>
                {busy === r.id ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Check size={15} />} Setujui</button>
            </div>
          ) : <div style={{ ...small, marginTop: 4 }}>{r.why}</div>}
        </div>
      ))}
      {dl.recent.length > 0 && (
        <>
          <div style={{ ...small, fontWeight: 700, marginTop: 10 }}>Sudah diputuskan</div>
          {dl.recent.map((r) => (
            <div key={r.id} style={{ padding: "8px 0", borderTop: "1px dashed var(--line)", display: "flex", justifyContent: "space-between", gap: 8 }}>
              <div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{r.employee.full_name}</div>
                <div style={small}>{periodText(r.start, r.end)} · {r.task}{r.decision_note ? ` · Alasan: ${r.decision_note}` : ""}</div>
              </div>
              <div style={{ textAlign: "right" }}>
                <div style={{ color: COLOR[r.status] ?? "var(--steel)", fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
                {r.can_cancel && <button style={linkBtn} disabled={busy !== null} onClick={() => cancel(r)}>Batalkan</button>}
              </div>
            </div>
          ))}
        </>
      )}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}
