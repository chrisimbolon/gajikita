"use client";
// =============================================================================
// /absen/terlambat — izin terlambat on the phone (G25-5b-3, 5 Des 2026). Mirrors backend/apps/attendance/late_permit.py.
// The worker asks (today or later) with "datang paling lambat jam" and a reason; his atasan approves or refuses here
// too. Approved and he came by then: no UL ½ / 1 hari for being late that day.
// =============================================================================
import { periodText } from "@/lib/api/leave";
import { PermitHome, PermitRow, latePermitApi } from "@/lib/api/latePermit";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { todayISO } from "@/lib/format";
import { ArrowLeft, Check, Clock, Loader2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const label: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginBottom: 4 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0 };
const COLOR: Record<string, string> = { approved: "#2E7D4F", rejected: "var(--danger)", cancelled: "var(--steel)", pending: "#9A6700" };

const line = (r: PermitRow) => `${periodText(r.date, r.date)} · datang paling lambat ${r.until}`;

function CrewCard({ r, busy, onDecide }: { r: PermitRow; busy: boolean; onDecide: (d: "approved" | "rejected", note: string) => void }) {
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  return (
    <div style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ fontWeight: 700, fontSize: 14.5 }}>{r.employee.full_name}</div>
      <div style={{ fontSize: 13.5 }}>{line(r)}</div>
      <div style={small}>{r.reason}</div>
      {!r.can_decide ? (
        <div style={{ fontSize: 12.5, color: "var(--hazard-dark)", marginTop: 4 }}>{r.why}</div>
      ) : rejecting ? (
        <div style={{ marginTop: 8 }}>
          <input className="input" value={note} maxLength={200} placeholder="Alasan ditolak (boleh kosong)" style={field}
                 onChange={(e) => setNote(e.target.value)} />
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <button className="btn-ghost" disabled={busy} onClick={() => setRejecting(false)} style={{ flex: 1, padding: "8px 0" }}>Batal</button>
            <button className="btn-rust" disabled={busy} onClick={() => onDecide("rejected", note)} style={{ flex: 1, padding: "8px 0" }}>Tolak</button>
          </div>
        </div>
      ) : (
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          <button className="btn-ghost" disabled={busy} onClick={() => setRejecting(true)}
                  style={{ flex: 1, padding: "8px 0", display: "flex", justifyContent: "center", alignItems: "center", gap: 4 }}><X size={15} /> Tolak</button>
          <button className="btn-rust" disabled={busy} onClick={() => onDecide("approved", "")}
                  style={{ flex: 1, padding: "8px 0", display: "flex", justifyContent: "center", alignItems: "center", gap: 4 }}><Check size={15} /> Setujui</button>
        </div>
      )}
    </div>
  );
}

export default function TerlambatPage() {
  const [home, setHome] = useState<PermitHome | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState(todayISO());
  const [until, setUntil] = useState("");
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    try { setHome(await latePermitApi.home()); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Data tidak bisa dimuat. Periksa sinyal.") }); }
  }, []);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/absen/masuk"; return; }
    load();
  }, [load]);

  const run = async (f: () => Promise<PermitHome>, fail: string, after?: () => void) => {
    setBusy(true); setNotice(null);
    try { const h = await f(); setHome(h); setNotice({ tone: "ok", text: h.message ?? "Tersimpan." }); after?.(); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, fail) }); }
    finally { setBusy(false); }
  };

  if (!home) {
    return (
      <div style={{ paddingTop: 80, textAlign: "center", color: "var(--steel)" }}>
        {notice ? notice.text : <Loader2 size={22} style={{ animation: "spin 1s linear infinite" }} />}
        <div style={{ marginTop: 16 }}><Link href="/absen">Kembali ke absen</Link></div>
      </div>
    );
  }

  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Izin terlambat</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>
          {home.employee.full_name}{home.shift ? ` · shift ${home.shift.start}-${home.shift.end}` : ""}</div>
      </div>

      {notice && (
        <div style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "#FDECEA", color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 8, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {home.is_atasan && (
        <div className="card" style={{ padding: 16, marginBottom: 14 }}>
          <div className="label" style={{ marginBottom: 2 }}>Perlu keputusan Anda</div>
          <div style={small}>Disetujui = datang sampai jam itu tidak dipotong ½ / 1 hari (UL). Datang lebih siang dari jam itu: aturan biasa.</div>
          {home.team.waiting.length === 0 ? <div style={{ ...small, marginTop: 8 }}>Tidak ada yang menunggu.</div>
            : home.team.waiting.map((r) => (
              <CrewCard key={r.id} r={r} busy={busy}
                        onDecide={(d, note) => run(() => latePermitApi.decide(r.id, d, note), "Keputusan gagal disimpan. Coba lagi.")} />
            ))}
          {home.team.recent.length > 0 && (
            <>
              <div className="label" style={{ margin: "14px 0 2px" }}>Sudah diputuskan</div>
              {home.team.recent.map((r) => (
                <div key={r.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>{r.employee.full_name}</div>
                    <div style={small}>{line(r)}</div>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div style={{ color: COLOR[r.status] ?? "var(--steel)", fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
                    {r.can_cancel && (
                      <button style={linkBtn} disabled={busy}
                              onClick={() => { if (window.confirm(`Batalkan persetujuan izin terlambat ${r.employee.full_name}?`))
                                run(() => latePermitApi.cancel(r.id), "Gagal membatalkan. Coba lagi."); }}>Batalkan</button>
                    )}
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      )}

      {!home.atasan && home.is_atasan ? (
        <div style={{ ...small, margin: "0 4px 14px" }}>Izin terlambat Anda sendiri: belum ada atasan di SeeGaji (diatur HR).</div>
      ) : (
        <div className="card" style={{ padding: 16, marginBottom: 14 }}>
          <div className="label" style={{ marginBottom: 2 }}>Ajukan izin terlambat</div>
          {!home.atasan ? (
            <div style={small}>Anda belum punya atasan di SeeGaji, jadi belum bisa mengajukan izin terlambat. Minta HR mengaturnya.</div>
          ) : (
            <>
              <div style={small}>
                Ajukan sebelum datang (paling lambat hari itu) ke atasan Anda ({home.atasan}). Disetujui = datang sampai jam itu
                tidak dipotong ½ / 1 hari. Datang lebih siang dari jam itu: aturan biasa.
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
                <label><div style={label}>Tanggal</div>
                  <input className="input" type="date" value={date} min={home.today} style={field} onChange={(e) => setDate(e.target.value)} /></label>
                <label><div style={label}>Datang paling lambat</div>
                  <input className="input" type="time" value={until} min={home.shift?.start} max={home.shift?.end} style={field}
                         onChange={(e) => setUntil(e.target.value)} /></label>
              </div>
              <label style={{ display: "block", marginTop: 10 }}><div style={label}>Alasan</div>
                <input className="input" value={reason} maxLength={200} placeholder="mis. Antar anak ke rumah sakit" style={field}
                       onChange={(e) => setReason(e.target.value)} /></label>
              <button className="btn-marigold" disabled={busy || !until || reason.trim().length < 3}
                      onClick={() => run(() => latePermitApi.ask({ date, until, reason }), "Pengajuan gagal dikirim. Periksa sinyal lalu coba lagi.",
                                         () => { setReason(""); setUntil(""); })}
                      style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 12,
                               display: "flex", alignItems: "center", gap: 6 }}>
                {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Clock size={16} />} Kirim ke atasan
              </button>
            </>
          )}
        </div>
      )}

      <div className="card" style={{ padding: 16 }}>
        <div className="label" style={{ marginBottom: 2 }}>Pengajuan saya</div>
        {home.mine.length === 0 ? <div style={{ ...small, marginTop: 6 }}>Belum ada.</div> : home.mine.map((r) => (
          <div key={r.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)", marginTop: 6, display: "flex", justifyContent: "space-between", gap: 8 }}>
            <div>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{line(r)}</div>
              <div style={small}>{r.reason}{r.decision_note ? ` · Alasan atasan: ${r.decision_note}` : ""}</div>
            </div>
            <div style={{ textAlign: "right" }}>
              <div style={{ color: COLOR[r.status] ?? "var(--steel)", fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
              {r.can_withdraw && (
                <button style={linkBtn} disabled={busy} onClick={() => run(() => latePermitApi.withdraw(r.id), "Gagal membatalkan. Coba lagi.")}>Batal</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
