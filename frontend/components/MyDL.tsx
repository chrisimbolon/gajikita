"use client";
// =============================================================================
// === frontend/components/MyDL.tsx ===
// Tugas luar (DL), the worker's side (/absen/tugas-luar, G36-2; was on /absen/lembur). G25-3b (1 Des 2026, Anthony): the worker asks, his atasan
// approves (final). Mirrors backend/apps/attendance/team_dl.py (DLAskView, DLWithdrawView, my_dl_rows).
// A forgotten DL: until the company's deadline (G35-1, AskUntil); "Batal" while it waits.
// =============================================================================
import AskUntil from "@/components/AskUntil";                                             // G35-1
import { periodText } from "@/lib/api/leave";
import { OvertimeHome, teamOvertimeApi } from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { todayISO } from "@/lib/format";
import { Briefcase, Loader2, X } from "lucide-react";
import { useState } from "react";

type Done = (h: OvertimeHome) => void;

const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const label: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginBottom: 4 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0 };
const COLOR: Record<string, string> = { approved: "#2E7D4F", rejected: "var(--danger)", cancelled: "var(--steel)", pending: "#9A6700" };

/** date (G36-2): opened from a day on the home calendar: the form is open with that day filled in. */
export default function MyDL({ home, onDone, date }: { home: OvertimeHome; onDone: Done; date?: string | null }) {
  const rows = home.my_dl ?? [];
  const [open, setOpen] = useState(!!date && !!home.atasan);
  const [start, setStart] = useState(date ?? todayISO());
  const [end, setEnd] = useState(date ?? todayISO());
  const [task, setTask] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (f: () => Promise<OvertimeHome>, fail: string, after?: () => void) => {
    setBusy(true); setError(null);
    try { onDone(await f()); after?.(); }
    catch (err) { setError(errorMessage(err, fail)); }
    finally { setBusy(false); }
  };
  const ask = () => run(() => teamOvertimeApi.askDL({ start_date: start, end_date: end < start ? start : end, task }),
    "Pengajuan gagal dikirim. Periksa sinyal lalu coba lagi.", () => { setOpen(false); setTask(""); });

  return (
    <div className="card" style={{ padding: 16, marginBottom: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div className="label" style={{ margin: 0 }}>Pengajuan saya</div>
        {!open && home.atasan && (
          <button className="btn-ghost" onClick={() => setOpen(true)}
                  style={{ padding: "6px 12px", fontSize: 13, display: "flex", alignItems: "center", gap: 6, whiteSpace: "nowrap" }}>
            <Briefcase size={14} /> Ajukan tugas luar</button>
        )}
      </div>
      <div style={{ ...small, marginTop: 4 }}>
        {home.atasan ? <>Diajukan ke atasan Anda ({home.atasan}). Disetujui = dihitung masuk seperti biasa, tanpa lembur.</>
          : <>Anda belum punya atasan di SeeGaji, jadi belum bisa mengajukan tugas luar. Minta HR mengaturnya.</>}
      </div>
      {open && (
        <div style={{ border: "1px solid var(--midnight)", borderRadius: 12, padding: 12, marginTop: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <b style={{ fontSize: 14 }}>Ajukan tugas luar</b>
            <button onClick={() => setOpen(false)} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
            <label><div style={label}>Tanggal</div>
              <input className="input" type="date" value={start} style={field}
                     onChange={(e) => { setStart(e.target.value); if (e.target.value > end) setEnd(e.target.value); }} /></label>
            <label><div style={label}>Sampai</div>
              <input className="input" type="date" value={end} min={start} style={field} onChange={(e) => setEnd(e.target.value)} /></label>
          </div>
          <label style={{ display: "block", marginTop: 10 }}><div style={label}>Tugasnya</div>
            <input className="input" value={task} maxLength={188} placeholder="mis. Belanja alat TMS, Standby di office BSP"
                   style={field} onChange={(e) => setTask(e.target.value)} /></label>
          <div style={{ ...small, marginTop: 6 }}>Lupa mengajukan? Masih bisa sesudahnya.</div>
          <AskUntil periods={home.ask_open} />
          <button className="btn-marigold" disabled={busy || !task.trim()} onClick={ask}
                  style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 10,
                           display: "flex", alignItems: "center", gap: 6 }}>
            {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : null} Kirim ke atasan
          </button>
        </div>
      )}
      {rows.length === 0 ? <div style={{ ...small, marginTop: 8 }}>Belum ada.</div> : rows.map((r) => (
        <div key={r.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)", marginTop: 6, display: "flex", justifyContent: "space-between", gap: 8 }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 14 }}>{periodText(r.start, r.end)}</div>
            <div style={small}>{r.task}{r.decision_note ? ` · Alasan: ${r.decision_note}` : ""}</div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div style={{ color: COLOR[r.status] ?? "var(--steel)", fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
            {r.can_withdraw && (
              <button style={linkBtn} disabled={busy}
                      onClick={() => run(() => teamOvertimeApi.withdrawDL(r.id), "Gagal membatalkan. Coba lagi.")}>Batal</button>
            )}
          </div>
        </div>
      ))}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}
