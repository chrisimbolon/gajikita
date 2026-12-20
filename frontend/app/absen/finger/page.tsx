"use client";
// =============================================================================
// /absen/finger — lupa finger on the phone (G25-5b-2, 5 Des 2026). Mirrors backend/apps/attendance/forgot_tap.py.
// The worker asks for one missing tap (masuk or pulang, the time, a reason) until the company's deadline (G35-1,
// AskUntil); his atasan approves or refuses here too. Approved = a tap at that time: the day is complete.
// G27-5: a pulang earlier than that day's masuk is the next morning (lembur past midnight); the page asks the server
// (/check/) what the time means and shows "besok (Jum 6 Nov)" or why not, before anything is sent.
// G36-6: a day whose machine file isn't in yet is a calm grey "wait", not a red "no tap at all"; both point to Tugas
// luar, which needs no tap.
// =============================================================================
import AskUntil from "@/components/AskUntil";                                             // G35-1
import { ForgotCheck, ForgotHome, ForgotKind, ForgotRow, forgotApi } from "@/lib/api/forgot";
import { periodText } from "@/lib/api/leave";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { todayISO } from "@/lib/format";
import { ArrowLeft, Check, Fingerprint, Loader2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const label: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginBottom: 4 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0 };
const COLOR: Record<string, string> = { approved: "#2E7D4F", rejected: "var(--danger)", cancelled: "var(--steel)", pending: "#9A6700" };

const line = (r: ForgotRow) => `${periodText(r.date, r.date)} · ${r.kind_label.toLowerCase()} jam ${r.time}`
  + (r.next_day ? ` (besok, ${r.tap_day})` : "");                                                         // G27-5

function CrewCard({ r, busy, onDecide }: { r: ForgotRow; busy: boolean; onDecide: (d: "approved" | "rejected", note: string) => void }) {
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  return (
    <div style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ fontWeight: 700, fontSize: 14.5 }}>{r.employee.full_name}</div>
      <div style={{ fontSize: 13.5 }}>Lupa absen {line(r)}</div>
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

export default function FingerPage() {
  const [home, setHome] = useState<ForgotHome | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState(todayISO());
  const [kind, setKind] = useState<ForgotKind>("out");
  const [time, setTime] = useState("");
  const [reason, setReason] = useState("");
  const [checked, setChecked] = useState<{ key: string; c: ForgotCheck } | null>(null);       // G27-5
  const seq = useRef(0);

  // G27-6: opened from a day on the home calendar (?date=YYYY-MM-DD&kind=in|out): that day, that tap
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const d = q.get("date"), k = q.get("kind");
    if (d && /^\d{4}-\d{2}-\d{2}$/.test(d)) setDate(d);
    if (k === "in" || k === "out") setKind(k);
  }, []);

  // G25-5b-3: the time starts at the shift's masuk / pulang; for today only a time already past
  const defTime = home?.shift ? (kind === "in" ? home.shift.start : home.shift.end) : "";
  const n = new Date();
  const nowHM = `${String(n.getHours()).padStart(2, "0")}:${String(n.getMinutes()).padStart(2, "0")}`;
  const isToday = !!home && date === home.today;
  const shown = time || (isToday && defTime > nowHM ? "" : defTime);
  const key = `${date}|${kind}|${shown}`;
  const canAsk = !!home?.atasan;

  // G27-5: ask the server what this date / time means (the same rules as sending), a moment after typing stops
  useEffect(() => {
    if (!canAsk || !date) return;
    const id = ++seq.current;
    const timer = setTimeout(() => {
      forgotApi.check(date, kind, shown || undefined)
        .then((c) => { if (id === seq.current) setChecked({ key, c }); })
        .catch(() => { if (id === seq.current) setChecked(null); });                // the POST still checks
    }, 300);
    return () => clearTimeout(timer);
  }, [canAsk, date, kind, shown, key]);
  const chk = checked && checked.key === key ? checked.c : null;

  const load = useCallback(async () => {
    try { setHome(await forgotApi.home()); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Data tidak bisa dimuat. Periksa sinyal.") }); }
  }, []);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/absen/masuk"; return; }
    load();
  }, [load]);

  const run = async (f: () => Promise<ForgotHome>, fail: string, after?: () => void) => {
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

  // G27-5: the time defaults (defTime, shown) are worked out above, before the page waits for its data
  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Lupa finger</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{home.employee.full_name}</div>
      </div>

      {notice && (
        <div style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "#FDECEA", color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 8, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {home.is_atasan && (
        <div className="card" style={{ padding: 16, marginBottom: 14 }}>
          <div className="label" style={{ marginBottom: 2 }}>Perlu keputusan Anda</div>
          <div style={small}>Disetujui = tap ditambahkan pada jam itu, hari kerjanya lengkap. Jam yang terlambat tetap dihitung terlambat.</div>
          {home.team.waiting.length === 0 ? <div style={{ ...small, marginTop: 8 }}>Tidak ada yang menunggu.</div>
            : home.team.waiting.map((r) => (
              <CrewCard key={r.id} r={r} busy={busy}
                        onDecide={(d, note) => run(() => forgotApi.decide(r.id, d, note), "Keputusan gagal disimpan. Coba lagi.")} />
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
                              onClick={() => { if (window.confirm(`Batalkan persetujuan lupa finger ${r.employee.full_name}? Tapnya dihapus.`))
                                run(() => forgotApi.cancel(r.id), "Gagal membatalkan. Coba lagi."); }}>Batalkan</button>
                    )}
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      )}

      {!home.atasan && home.is_atasan ? (                                                     /* G25-5b-3 */
        <div style={{ ...small, margin: "0 4px 14px" }}>Lupa finger Anda sendiri: belum ada atasan di SeeGaji (diatur HR).</div>
      ) : (
      <div className="card" style={{ padding: 16, marginBottom: 14 }}>
        <div className="label" style={{ marginBottom: 2 }}>Ajukan lupa finger</div>
        {!home.atasan ? (
          <div style={small}>Anda belum punya atasan di SeeGaji, jadi belum bisa mengajukan lupa finger. Minta HR mengaturnya.</div>
        ) : (
          <>
            <div style={small}>
              Untuk satu tap yang terlewat (masuk atau pulang). Diajukan ke atasan Anda ({home.atasan}). Disetujui = hari itu lengkap.
            </div>
            <AskUntil periods={home.ask_open} />
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
              {(["in", "out"] as ForgotKind[]).map((k) => (
                <button key={k} className={kind === k ? "btn-rust" : "btn-ghost"} onClick={() => setKind(k)} style={{ padding: "10px 0" }}>
                  Lupa absen {k === "in" ? "masuk" : "pulang"}</button>
              ))}
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
              <label><div style={label}>Tanggal</div>
                <input className="input" type="date" value={date} max={home.today} style={field} onChange={(e) => setDate(e.target.value)} /></label>
              <label><div style={label}>Jam {kind === "in" ? "masuk" : "pulang"}</div>
                <input className="input" type="time" value={shown} max={isToday ? nowHM : undefined} style={field}
                       onChange={(e) => setTime(e.target.value)} /></label>
            </div>
            {isToday && <div style={{ ...small, marginTop: 6 }}>Untuk hari ini, hanya jam yang sudah lewat.</div>}
            {chk && (                                                                                  /* G27-5 */
              <div style={{ marginTop: 8 }}>
                {chk.no_data ? (                                                                        /* G36-6 */
                  <div style={{ background: "var(--paper-2)", borderRadius: 8, padding: "10px 12px", fontSize: 13.5 }}>{chk.problem}</div>
                ) : (
                <div style={small}>
                  Tap tercatat hari itu: masuk {chk.first_in ?? "–"} · pulang {chk.last_out ?? "–"}
                  {chk.last_out_day ? ` (${chk.last_out_day})` : ""}
                </div>
                )}
                {chk.next_day && !chk.problem && (
                  <div style={{ marginTop: 6, background: "#FFF4D6", color: "#6A4400", borderRadius: 8, padding: "8px 10px",
                                fontSize: 14, fontWeight: 700 }}>
                    Pulang {shown} · besok ({chk.tap_day}), lewat tengah malam.
                  </div>
                )}
                {chk.problem && !chk.no_data && <div style={{ marginTop: 6, color: "var(--danger)", fontSize: 13.5, fontWeight: 600 }}>{chk.problem}</div>}
                {(chk.no_data || chk.no_tap) && (                                                       /* G36-6 */
                  <div style={{ fontSize: 13.5, marginTop: 8 }}>
                    Tugas kantor di luar hari itu? <Link href={`/absen/tugas-luar?date=${date}`} style={{ fontWeight: 700 }}>Ajukan Tugas luar</Link>
                  </div>
                )}
              </div>
            )}
            <label style={{ display: "block", marginTop: 10 }}><div style={label}>Alasan</div>
              <input className="input" value={reason} maxLength={200} placeholder="mis. Lupa finger pulang, buru-buru" style={field}
                     onChange={(e) => setReason(e.target.value)} /></label>
            <button className="btn-marigold" disabled={busy || !shown || reason.trim().length < 3 || !!chk?.problem}
                    onClick={() => run(() => forgotApi.ask({ date, kind, time: shown, reason }), "Pengajuan gagal dikirim. Periksa sinyal lalu coba lagi.",
                                       () => { setReason(""); setTime(""); })}
                    style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 12,
                             display: "flex", alignItems: "center", gap: 6 }}>
              {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Fingerprint size={16} />} Kirim ke atasan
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
              <div style={{ fontWeight: 600, fontSize: 14 }}>Lupa absen {line(r)}</div>
              <div style={small}>{r.reason}{r.decision_note ? ` · Alasan atasan: ${r.decision_note}` : ""}</div>
            </div>
            <div style={{ textAlign: "right" }}>
              <div style={{ color: COLOR[r.status] ?? "var(--steel)", fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
              {r.can_withdraw && (
                <button style={linkBtn} disabled={busy} onClick={() => run(() => forgotApi.withdraw(r.id), "Gagal membatalkan. Coba lagi.")}>Batal</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
