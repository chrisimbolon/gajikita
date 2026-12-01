"use client";
// =============================================================================
// === frontend/components/TeamVerify.tsx ===
// G25-2 (1 Des 2026): "Verifikasi lembur" on the atasan's phone (/absen/lembur). Mirrors
// backend/apps/attendance/team_verify.py. Per date: his crew's days with an accepted SPL, the finger time, and a
// "Lembur dibayar" pick starting at the finger rounded the company's way (blok 15/45), down in ½ hours to 0.
// Lower needs a reason. Pompa: no hours. His verification is final; HR only receives it.
// =============================================================================
import { minutesText } from "@/lib/api/attendance";
import { OvertimeHome, VerifyRow, teamOvertimeApi } from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { Check, Loader2 } from "lucide-react";
import { useState } from "react";

type Done = (h: OvertimeHome) => void;
interface Pick { minutes: number; note: string }

const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0, marginTop: 6 };

const dateText = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "short" });
const hm = (a: string | null, b: string | null) => `${a ?? "--"}–${b ?? "--"}`;

function choiceText(r: VerifyRow, m: number): string {
  if (r.flat_rest) return m > 0 ? "1 hari libur (dibayar per hari)" : "Tanpa lembur";
  if (m === r.choices[0]) return `${minutesText(m)} · sesuai finger`;
  return m === 0 ? "0 · hadir, tanpa lembur" : minutesText(m);
}

function paidText(r: VerifyRow): string {
  if (r.rejected) return "Ditolak HR";
  if (r.pompa && r.state === "mine") return "Insentif pompa";
  const m = r.paid ?? 0;
  if (r.flat_rest) return m > 0 ? "1 hari libur" : "Tanpa lembur";
  return m > 0 ? minutesText(m) : "Tanpa lembur";
}

export function needsReason(r: VerifyRow, p: Pick): boolean {
  return !r.pompa && p.minutes < r.choices[0] && !p.note.trim();
}

function Picker({ r, p, setP }: { r: VerifyRow; p: Pick; setP: (p: Pick) => void }) {
  if (r.pompa) {
    return <div style={{ fontSize: 13.5, marginTop: 6, color: "#5B3F94", fontWeight: 600 }}>Insentif pompa, bukan jam lembur</div>;
  }
  const lower = p.minutes < r.choices[0];
  return (
    <div style={{ marginTop: 8 }}>
      <select className="input" value={p.minutes} style={field} aria-label="Lembur dibayar"
              onChange={(e) => setP({ ...p, minutes: Number(e.target.value) })}>
        {r.choices.map((m) => <option key={m} value={m}>{choiceText(r, m)}</option>)}
      </select>
      {lower && (
        <input className="input" value={p.note} maxLength={200} style={{ ...field, marginTop: 6 }}
               placeholder="Alasan dikurangi (wajib), mis. cor selesai 21:00" onChange={(e) => setP({ ...p, note: e.target.value })} />
      )}
    </div>
  );
}

function Row({ r, p, setP, editing, onEdit, onSave, busy }: {
  r: VerifyRow; p: Pick; setP: (p: Pick) => void; editing: boolean; onEdit: () => void; onSave: () => void; busy: boolean;
}) {
  const open = r.state === "open" && r.can_verify;
  const showPicker = open || editing;
  return (
    <div style={{ padding: "10px 0", borderTop: "1px dashed var(--line)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
        <span style={{ fontWeight: 700, fontSize: 14.5 }}>{r.employee.full_name}</span>
        {r.state === "mine" && !editing && (
          <span style={{ color: "#2E7D4F", fontWeight: 700, fontSize: 13 }}>Diverifikasi: {paidText(r)}</span>)}
        {r.state === "hr" && <span style={{ color: "var(--steel)", fontWeight: 700, fontSize: 13 }}>HR: {paidText(r)}</span>}
      </div>
      <div style={small}>
        SPL {r.spl}{r.rest_day ? " · hari libur" : ""}
        {r.in || r.out ? <> · {hm(r.in, r.out)} · finger {minutesText(r.finger)}</> : null}
      </div>
      {r.note && !showPicker && (r.state === "mine" || r.state === "hr") && <div style={small}>Catatan: {r.note}</div>}
      {!open && !editing && r.why && r.state !== "mine" && r.state !== "hr" && <div style={{ ...small, marginTop: 4 }}>{r.why}</div>}
      {r.locked && <div style={{ ...small, marginTop: 4 }}>{r.why}</div>}
      {showPicker && <Picker r={r} p={p} setP={setP} />}
      {editing && (
        <button className="btn-rust" disabled={busy || needsReason(r, p)} onClick={onSave}
                style={{ marginTop: 8, padding: "8px 14px", display: "flex", alignItems: "center", gap: 6 }}>
          {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Check size={15} />} Simpan</button>
      )}
      {r.state === "mine" && r.can_verify && !editing && <button style={linkBtn} onClick={onEdit}>Ubah</button>}
    </div>
  );
}

export default function TeamVerify({ rows, days, onDone }: { rows: VerifyRow[]; days: number; onDone: Done }) {
  const start = (r: VerifyRow): Pick => ({
    minutes: r.state === "mine" && r.paid != null && r.choices.includes(r.paid) ? r.paid : r.choices[0] ?? 0,
    note: r.state === "mine" ? r.note : "",
  });
  const [picks, setPicks] = useState<Record<string, Pick>>({});
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [all, setAll] = useState(false);

  const pick = (r: VerifyRow) => picks[r.day_id ?? ""] ?? start(r);
  const setPick = (r: VerifyRow, p: Pick) => setPicks({ ...picks, [r.day_id ?? ""]: p });
  const send = async (key: string, list: VerifyRow[]) => {
    setBusy(key); setError(null);
    try {
      const h = await teamOvertimeApi.verify(list.map((r) => ({ day: r.day_id!, minutes: pick(r).minutes, note: pick(r).note })));
      setPicks({}); setEditing(null); onDone(h);
    } catch (err) { setError(errorMessage(err, "Verifikasi gagal dikirim. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(null); }
  };

  const dates = Array.from(new Set(rows.map((r) => r.date)));
  const openOf = (d: string) => rows.filter((r) => r.date === d && r.state === "open" && r.can_verify);
  const shown = all ? dates : dates.filter((d) => openOf(d).length > 0 || rows.some((r) => r.date === d && r.day_id === editing));
  const hidden = dates.length - shown.length;

  return (
    <div>
      <div style={{ fontSize: 13, fontWeight: 700, margin: "16px 0 2px" }}>Verifikasi lembur ({days} hari terakhir)</div>
      <div style={small}>Jam dari finger, dibulatkan seperti payroll. Boleh dikurangi dengan alasan. Keputusan Anda final.</div>
      {shown.length === 0 && <div style={{ ...small, marginTop: 6 }}>Tidak ada yang perlu diverifikasi.</div>}
      {shown.map((d) => {
        const list = rows.filter((r) => r.date === d);
        const todo = openOf(d);
        const blocked = todo.some((r) => needsReason(r, pick(r)));
        return (
          <div key={d} style={{ marginTop: 10, padding: "8px 0", borderTop: "1px solid var(--line)" }}>
            <div style={{ fontWeight: 700, fontSize: 14 }}>{dateText(d)}</div>
            {list.map((r) => (
              <Row key={`${r.employee.id}-${r.date}`} r={r} p={pick(r)} setP={(p) => setPick(r, p)} busy={busy !== null}
                   editing={editing !== null && editing === r.day_id}
                   onEdit={() => { setEditing(r.day_id); setPick(r, start(r)); }}
                   onSave={() => send(`row-${r.day_id}`, [r])} />
            ))}
            {todo.length > 0 && (
              <button className="btn-rust" disabled={busy !== null || blocked} onClick={() => send(d, todo)}
                      style={{ width: "100%", justifyContent: "center", padding: "12px 0", marginTop: 8, display: "flex", alignItems: "center", gap: 6 }}>
                {busy === d ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Check size={16} />}
                Setujui {todo.length} orang</button>
            )}
            {blocked && <div style={{ ...small, marginTop: 4 }}>Tulis alasan untuk jam yang dikurangi.</div>}
          </div>
        );
      })}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
      {(hidden > 0 || all) && (
        <button style={linkBtn} onClick={() => setAll(!all)}>
          {all ? "Sembunyikan yang sudah selesai" : `Tampilkan semua (${hidden} tanggal lagi: sudah diverifikasi, menunggu absen, dll.)`}</button>
      )}
    </div>
  );
}
