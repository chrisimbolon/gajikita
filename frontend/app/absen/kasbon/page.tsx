"use client";
// =============================================================================
// /absen/kasbon — pengajuan kasbon dari HP (G29-2, 9 Des 2026). Mirrors backend/apps/payroll/kasbon.py.
// The worker asks (amount, keperluan; a cicilan only when the company allows it); (his atasan,) HR decides; HR
// hands the money over and only then it is deducted from his pay. He sees his own kasbon only, never his pay.
// An atasan (company setting "atasan dulu, lalu HR") decides his crew's requests here too.
// G37-K (21 Des 2026): after the company's last day of the period ("Batas pengajuan dari HP") the form is closed
// until the next period starts; the server refuses too (kasbon_rules.deadline_problem).
// =============================================================================
import { periodText } from "@/lib/api/leave";
import { KASBON_COLOR, KasbonHome, KasbonKind, KasbonRow, WAITING, installmentFor, kasbonAmount, kasbonApi, kasbonNews } from "@/lib/api/kasbon";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { rupiah } from "@/lib/format";
import { ArrowLeft, Check, Loader2, Send, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const label: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginBottom: 4 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0 };

const digits = (s: string) => s.replace(/\D/g, "").replace(/^0+/, "").slice(0, 9);
const dotted = (d: string) => (d ? new Intl.NumberFormat("id-ID").format(Number(d)) : "");
// G29-4b: in his list the amount is already in the title, so the line under it only says what happens next
const listNews = (r: KasbonRow) =>
  r.status === "approved" ? "Tunggu dicairkan HR"
  : r.status === "paid" ? `Dicairkan${r.paid_on ? ` ${periodText(r.paid_on, r.paid_on)}` : ""}${r.via ? ` (${r.via})` : ""}`
                          + (r.deduct_month ? ` · dipotong dari gaji ${r.deduct_month}` : "")
  : kasbonNews(r);
const what = (r: KasbonRow) =>
  `${r.kind === "cicilan" ? "Pinjaman" : "Kasbon"} ${kasbonAmount(r)}` +                // G29-4: as approved
  (r.kind === "cicilan" && r.installment ? ` · ${r.months}× ±${rupiah(r.installment)}` : "");

function CrewCard({ r, busy, onDecide }: { r: KasbonRow; busy: boolean; onDecide: (d: "approved" | "rejected", note: string) => void }) {
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  return (
    <div style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ fontWeight: 700, fontSize: 14.5 }}>{r.employee?.full_name}</div>
      <div style={{ fontSize: 13.5 }}>{what(r)} · diajukan {periodText(r.asked_on, r.asked_on)}</div>
      {r.reason && <div style={small}>{r.reason}</div>}
      {rejecting ? (
        <div style={{ marginTop: 8 }}>
          <input className="input" value={note} maxLength={200} placeholder="Alasan ditolak (wajib)" style={field}
                 onChange={(e) => setNote(e.target.value)} />
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <button className="btn-ghost" disabled={busy} onClick={() => setRejecting(false)} style={{ flex: 1, padding: "8px 0" }}>Batal</button>
            <button className="btn-rust" disabled={busy || note.trim().length < 2} onClick={() => onDecide("rejected", note)}
                    style={{ flex: 1, padding: "8px 0" }}>Tolak</button>
          </div>
        </div>
      ) : (
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          <button className="btn-ghost" disabled={busy} onClick={() => setRejecting(true)}
                  style={{ flex: 1, padding: "8px 0", display: "flex", justifyContent: "center", alignItems: "center", gap: 4 }}><X size={15} /> Tolak</button>
          <button className="btn-rust" disabled={busy} onClick={() => onDecide("approved", "")}
                  style={{ flex: 1, padding: "8px 0", display: "flex", justifyContent: "center", alignItems: "center", gap: 4 }}><Check size={15} /> Setujui, lanjut ke HR</button>
        </div>
      )}
    </div>
  );
}

export default function KasbonPage() {
  const [home, setHome] = useState<KasbonHome | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState<KasbonKind>("kasbon");
  const [amount, setAmount] = useState("");          // digits only
  const [months, setMonths] = useState(3);
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    try { setHome(await kasbonApi.home()); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Data tidak bisa dimuat. Periksa sinyal.") }); }
  }, []);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/karyawan"; return; }
    load();
  }, [load]);

  const run = async (f: () => Promise<KasbonHome>, fail: string, after?: () => void) => {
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

  const cicilan = kind === "cicilan" && home.rules.installment;
  const n = Number(amount || 0);
  const waiting = home.mine.some((r) => WAITING.includes(r.status));
  const overLimit = !cicilan && home.left !== null && n > Number(home.left);
  const special = home.rules.above_limit !== "block";              // G29-4: over the limit may still be asked
  const ready = n >= 10000 && !(overLimit && !special) && !waiting && (!cicilan || reason.trim().length >= 3);
  const monthOptions = Array.from({ length: Math.max(0, home.rules.max_months - 1) }, (_, i) => i + 2);
  // G29-2b: the atasan only decides when the company chose "atasan dulu, lalu HR" (having an atasan is not enough)
  const viaAtasan = home.rules.approver === "atasan_hr" && !!home.rules.atasan;
  const who = viaAtasan ? `atasan Anda (${home.rules.atasan}), lalu HR` : "HR";

  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Kasbon</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{home.employee.full_name}</div>
      </div>

      {notice && (
        <div style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "#FDECEA", color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 8, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {home.team.length > 0 && (
        <div className="card" style={{ padding: 16, marginBottom: 14 }}>
          <div className="label" style={{ marginBottom: 2 }}>Perlu keputusan Anda</div>
          <div style={small}>Disetujui = diteruskan ke HR. HR yang memutuskan dan mencairkan uangnya.</div>
          {home.team.map((r) => (
            <CrewCard key={r.id} r={r} busy={busy}
                      onDecide={(d, note) => run(() => kasbonApi.decide(r.id, d, note), "Keputusan gagal disimpan. Coba lagi.")} />
          ))}
        </div>
      )}

      <div className="card" style={{ padding: 16, marginBottom: 14 }}>
        <div className="label" style={{ marginBottom: 2 }}>Ajukan kasbon</div>
        {!home.enabled ? (
          <div style={small}>Pengajuan kasbon dari HP belum dibuka perusahaan. Untuk kasbon, hubungi HR.</div>
        ) : home.ask?.closed ? (                                      /* G37-K: this period's asking days are over */
          <>
            <div role="status" style={{ background: "var(--hazard-light)", border: "1px solid #F1D29A", color: "var(--hazard-dark)",
                                        borderRadius: 12, padding: "12px 14px", fontSize: 14, marginTop: 8 }}>
              <b>Batas pengajuan periode ini sudah lewat (tanggal {home.rules.ask_until_day}).</b><br />
              Bisa ajukan lagi mulai <b>{home.ask.reopens_text}</b>. Perlu cepat? Hubungi HR.
            </div>
            <button className="btn-marigold" disabled
                    style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 12 }}>
              Ajukan kasbon
            </button>
          </>
        ) : (
          <>
            <div style={small}>
              Diputuskan oleh {who}. Dipotong dari gaji setelah uangnya Anda terima
              {home.rules.cutoff_day ? ` (lewat tanggal ${home.rules.cutoff_day}: dipotong gaji bulan berikutnya)` : ""}.
              {home.ask?.until_text && <> Ajukan paling lambat <b>{home.ask.until_text}</b>.</>}{/* G37-K */}
            </div>
            {home.rules.installment && (
              <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                {(["kasbon", "cicilan"] as KasbonKind[]).map((k) => (
                  <button key={k} type="button" className={kind === k ? "btn-rust" : "btn-ghost"} onClick={() => setKind(k)}
                          style={{ flex: 1, padding: "8px 0", fontSize: 14 }}>
                    {k === "kasbon" ? "Kasbon" : "Pinjaman cicilan"}</button>
                ))}
              </div>
            )}
            <div style={{ ...small, marginTop: 8 }}>
              {cicilan ? "Dicicil tiap bulan dari gaji." : "Dipotong penuh di gajian berikutnya."}
              {!cicilan && home.left !== null && <> Sisa yang bisa diajukan untuk gaji {home.month}: <b>{rupiah(home.left)}</b>.</>}
            </div>
            <label style={{ display: "block", marginTop: 10 }}><div style={label}>Jumlah (Rp)</div>
              <input className="input" inputMode="numeric" value={dotted(amount)} placeholder="500.000" style={field}
                     onChange={(e) => setAmount(digits(e.target.value))} /></label>
            {overLimit && (special
              ? <div style={{ fontSize: 12.5, color: "var(--hazard-dark)", marginTop: 4 }}>Melebihi batas kasbon: perlu persetujuan khusus. Jumlah pastinya diputuskan HR / finance.</div>
              : <div style={{ fontSize: 12.5, color: "var(--danger)", marginTop: 4 }}>Melebihi sisa yang bisa diajukan.</div>)}
            {cicilan && (
              <label style={{ display: "block", marginTop: 10 }}><div style={label}>Lama cicilan</div>
                <select className="input" value={months} style={field} onChange={(e) => setMonths(Number(e.target.value))}>
                  {monthOptions.map((m) => <option key={m} value={m}>{m} bulan</option>)}
                </select>
                {n >= 10000 && <div style={{ ...small, marginTop: 4 }}>± {rupiah(installmentFor(n, months))} per bulan</div>}
              </label>
            )}
            <label style={{ display: "block", marginTop: 10 }}><div style={label}>Keperluan{cicilan ? "" : " (boleh kosong)"}</div>
              <input className="input" value={reason} maxLength={200} placeholder="mis. Biaya sekolah anak" style={field}
                     onChange={(e) => setReason(e.target.value)} /></label>
            {waiting && <div style={{ fontSize: 12.5, color: "var(--hazard-dark)", marginTop: 8 }}>Masih ada pengajuan yang menunggu keputusan.</div>}
            <button className="btn-marigold" disabled={busy || !ready}
                    onClick={() => run(() => kasbonApi.ask({ kind: cicilan ? "cicilan" : "kasbon", amount, reason, ...(cicilan ? { months } : {}) }),
                                       "Pengajuan gagal dikirim. Periksa sinyal lalu coba lagi.",
                                       () => { setAmount(""); setReason(""); })}
                    style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 12,
                             display: "flex", alignItems: "center", gap: 6 }}>
              {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Send size={16} />}
              {" "}Ajukan {n >= 10000 ? rupiah(n) : ""}
            </button>
          </>
        )}
      </div>

      <div className="card" style={{ padding: 16 }}>
        <div className="label" style={{ marginBottom: 2 }}>Pengajuan saya</div>
        {home.mine.length === 0 ? <div style={{ ...small, marginTop: 6 }}>Belum ada.</div> : home.mine.map((r) => (
          <div key={r.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)", marginTop: 6, display: "flex", justifyContent: "space-between", gap: 8 }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{what(r)}</div>
              <div style={small}>Diajukan {periodText(r.asked_on, r.asked_on)}{r.reason ? ` · ${r.reason}` : ""}</div>
              {r.status !== "cancelled" && !WAITING.includes(r.status) && (   /* G29-3: waiting = the status on the right says it */
                <div style={{ fontSize: 13, color: KASBON_COLOR[r.status] }}>
                  {listNews(r)}</div>
              )}
            </div>
            <div style={{ textAlign: "right", flexShrink: 0 }}>
              <div style={{ color: KASBON_COLOR[r.status] ?? "var(--steel)", fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
              {r.can_withdraw && (
                <button style={linkBtn} disabled={busy}
                        onClick={() => { if (window.confirm(`Batalkan pengajuan ${what(r)}?`))
                          run(() => kasbonApi.withdraw(r.id), "Gagal membatalkan. Coba lagi."); }}>Batalkan</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
