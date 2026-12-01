"use client";
// =============================================================================
// === frontend/components/TeamDL.tsx ===
// G25-3 (1 Des 2026): "Tugas luar (DL)" on the atasan's phone (/absen/lembur). Mirrors
// backend/apps/attendance/team_dl.py. He picks people of his crew, the date(s) and the task; each person gets a
// one-day "tidak wajib absen" per date: a full working day, no late fine, no automatic lembur or uang makan.
// Final (HR can still remove a day). His own recent DL days are listed with "Batalkan".
// =============================================================================
import { periodText } from "@/lib/api/leave";
import { CrewMember, DLRow, OvertimeHome, teamOvertimeApi } from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { Briefcase, Loader2, X } from "lucide-react";
import { useState } from "react";

type Done = (h: OvertimeHome) => void;

const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0 };
const label: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginBottom: 4 };

function DLForm({ crew, today, earliest, latest, onClose, onDone }: {
  crew: CrewMember[]; today: string; earliest: string; latest: string; onClose: () => void; onDone: Done;
}) {
  const [people, setPeople] = useState<string[]>([]);
  const [start, setStart] = useState(today);
  const [end, setEnd] = useState(today);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = (id: string) => setPeople(people.includes(id) ? people.filter((p) => p !== id) : [...people, id]);
  const save = async () => {
    setBusy(true); setError(null);
    try {
      onDone(await teamOvertimeApi.createDL({ people, start_date: start, end_date: end < start ? start : end, reason }));
    } catch (err) { setError(errorMessage(err, "Tugas luar gagal disimpan. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };
  return (
    <div style={{ border: "1px solid var(--midnight)", borderRadius: 12, padding: 12, marginTop: 8 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <b style={{ fontSize: 14 }}>Catat tugas luar</b>
        <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
      </div>
      <div style={{ ...small, marginTop: 4 }}>
        Dihitung hari kerja penuh, tanpa denda terlambat. Tidak ada lembur atau uang makan dari finger hari itu.
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
        <label><div style={label}>Tanggal</div>
          <input className="input" type="date" value={start} min={earliest} max={latest} style={field}
                 onChange={(e) => { setStart(e.target.value); if (e.target.value > end) setEnd(e.target.value); }} /></label>
        <label><div style={label}>Sampai</div>
          <input className="input" type="date" value={end} min={start} max={latest} style={field}
                 onChange={(e) => setEnd(e.target.value)} /></label>
      </div>
      <label style={{ display: "block", marginTop: 10 }}><div style={label}>Tugasnya</div>
        <input className="input" value={reason} maxLength={188} placeholder="mis. Belanja alat TMS, Standby di office BSP"
               style={field} onChange={(e) => setReason(e.target.value)} /></label>
      <div style={{ ...label, margin: "12px 0 4px" }}>Siapa ({people.length} dipilih)</div>
      {crew.map((c) => (
        <label key={c.id} style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 15, padding: "6px 0", borderTop: "1px solid var(--line)" }}>
          <input type="checkbox" checked={people.includes(c.id)} onChange={() => toggle(c.id)} style={{ width: 20, height: 20 }} />
          <span>{c.full_name}</span>
        </label>
      ))}
      {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 8 }}>{error}</div>}
      <button className="btn-marigold" disabled={busy || !people.length || !reason.trim()} onClick={save}
              style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 10,
                       display: "flex", alignItems: "center", gap: 6 }}>
        {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : null} Simpan tugas luar
      </button>
    </div>
  );
}

export default function TeamDL({ home, onDone }: { home: OvertimeHome; onDone: Done }) {
  const team = home.team!;
  const rows: DLRow[] = team.dl ?? [];
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cancel = async (r: DLRow) => {
    if (!window.confirm(`Batalkan tugas luar ${r.employee.full_name} ${periodText(r.date, r.date)}?`)) return;
    setBusy(r.id); setError(null);
    try { onDone(await teamOvertimeApi.cancelDL(r.id)); }
    catch (err) { setError(errorMessage(err, "Gagal membatalkan. Coba lagi.")); }
    finally { setBusy(null); }
  };
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", margin: "16px 0 2px" }}>
        <div style={{ fontSize: 13, fontWeight: 700 }}>Tugas luar (DL)</div>
        {!open && (
          <button className="btn-ghost" onClick={() => setOpen(true)}
                  style={{ padding: "6px 12px", fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
            <Briefcase size={14} /> Catat tugas luar</button>
        )}
      </div>
      {open && <DLForm crew={team.crew} today={team.today} earliest={team.earliest} latest={team.latest}
                       onClose={() => setOpen(false)} onDone={(h) => { setOpen(false); onDone(h); }} />}
      {rows.length === 0 ? <div style={small}>Belum ada.</div> : rows.map((r) => (
        <div key={r.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 8 }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 14 }}>{r.employee.full_name}</div>
            <div style={small}>{periodText(r.date, r.date)} · {r.reason}</div>
          </div>
          {r.can_cancel
            ? <button style={linkBtn} disabled={busy !== null} onClick={() => cancel(r)}>{busy === r.id ? "..." : "Batalkan"}</button>
            : r.locked ? <span style={small}>dikunci</span> : null}
        </div>
      ))}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}
