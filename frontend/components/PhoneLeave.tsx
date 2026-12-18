"use client";
// =============================================================================
// === frontend/components/PhoneLeave.tsx ===
// Cuti & Izin on HR's phone (G34-2, 17 Des 2026): only what waits, one card per request, with what HR needs to decide
// (sisa cuti if he says yes, who else is off) and big buttons. Deciding goes through the same door as on the laptop
// (hrLeaveApi.decide). Setujui and Tolak open inside the card, so a wrong tap is never a decision. The list with every
// request, and the paper form, stay one tap away (onAll). Backend: apps/leave/waiting.py.
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { Leave, LeaveMc, WaitingLeave, WaitingLeaveList, daysText, hrLeaveApi, periodText } from "@/lib/api/leave";
import { todayISO } from "@/lib/format";
import { AlertTriangle, CalendarOff, CheckCircle2, ChevronRight, Info, Loader2, Paperclip, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

type Step = { id: string; what: "approve" | "reject" } | null;

const daysTo = (iso: string, today: string) => Math.round((Date.parse(iso) - Date.parse(today)) / 86400000);
const startText = (n: number) => (n < 0 ? "sudah mulai" : n === 0 ? "mulai hari ini" : n === 1 ? "mulai besok" : `mulai ${n} hari lagi`);

function Card({ l, checksMc, step, setStep, busy, error, onDecide, onView }: {
  l: WaitingLeave; checksMc: boolean; step: Step; setStep: (s: Step) => void; busy: boolean; error: string | null;
  onDecide: (action: "approve" | "reject", note: string, mc: LeaveMc) => void; onView: (l: Leave) => void;
}) {
  const [note, setNote] = useState("");
  const what = step?.id === l.id ? step.what : null;
  const { balance: b, others: o } = l.info;
  const away = daysTo(l.start_date, todayISO());
  return (
    <section className="decide-card">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, alignItems: "flex-start" }}>
        <h2>{l.employee.full_name}</h2>
        <span className="pill" style={{ whiteSpace: "nowrap", background: away <= 1 ? "var(--hazard-light)" : "var(--paper-2)",
                                        color: away <= 1 ? "var(--hazard-dark)" : "var(--steel)" }}>{startText(away)}</span>
      </div>
      <div style={{ fontSize: 15.5, marginTop: 2 }}>
        <b>{l.label}</b>{!l.paid && <span style={{ color: "var(--hazard-dark)" }}> · tidak dibayar</span>}
      </div>
      <div style={{ fontSize: 15.5 }}>{periodText(l.start_date, l.end_date)} · {daysText(l)} hari{l.calendar_days ? " kalender" : ""}</div>
      {l.reason && <div className="decide-quote">{l.reason}</div>}

      <ul className="decide-facts">
        {b && (
          <li style={b.over ? { color: "var(--danger)", fontWeight: 700 } : undefined}><CalendarOff size={16} />
            {b.over ? `Melebihi jatah cuti ${b.year}` : <span>Sisa cuti {b.year} kalau disetujui: <b>{String(b.left).replace(".", ",")} hari</b></span>}</li>
        )}
        <li><Users size={16} />
          <span>{o.total === 0 ? "Tidak ada rekan lain yang cuti di tanggal itu" : (
            <>Juga cuti di tanggal itu: {o.rows.map((x) => `${x.name} (${x.label}${x.waiting ? ", masih menunggu" : ""})`).join(", ")}
              {o.total > o.rows.length ? ` dan ${o.total - o.rows.length} orang lagi` : ""}</>
          )}</span></li>
        {l.sick_note_missing && <li style={{ color: "var(--hazard-dark)" }}><AlertTriangle size={16} /> Sakit lebih dari 2 hari, belum ada surat dokter</li>}
        {(l.notes ?? []).map((n) => <li key={n}><Info size={16} /> {n}</li>)}
        {l.waiting_hr
          ? <li><CheckCircle2 size={16} /> Sudah disetujui {l.supervisor_ok_by ?? "atasan"}; tinggal cek surat dokter</li>
          : l.approver && <li><Info size={16} /> <span>Atasannya, {l.approver}, belum memutuskan. Anda boleh memutuskan langsung.</span></li>}
      </ul>

      {l.has_attachment && (
        <button type="button" className="btn-ghost decide-wide" onClick={() => onView(l)}><Paperclip size={17} /> Lihat surat / lampiran</button>
      )}
      {error && <div role="alert" className="decide-error">{error}</div>}

      {!what && (
        <div className="decide-two">
          <button type="button" className="btn-ghost decide-no" disabled={busy} onClick={() => setStep({ id: l.id, what: "reject" })}>Tolak</button>
          <button type="button" className="btn-rust" disabled={busy} onClick={() => setStep({ id: l.id, what: "approve" })}>Setujui</button>
        </div>
      )}
      {what === "approve" && (
        <div className="decide-step">
          <b>{checksMc ? "Surat dokter asli sudah Anda terima?" : "Setujui pengajuan ini?"}</b>
          {checksMc ? (
            <>
              <button type="button" className="btn-rust decide-wide" disabled={busy} onClick={() => onDecide("approve", "", "ok")}>Ada: setujui, sakit dibayar</button>
              <button type="button" className="btn-ghost decide-wide" disabled={busy} style={{ color: "var(--hazard-dark)" }}
                      onClick={() => onDecide("approve", "", "none")}>Tidak ada: setujui, tidak dibayar (UL)</button>
              <button type="button" className="btn-ghost decide-wide" disabled={busy} onClick={() => setStep(null)}>Batal</button>
            </>
          ) : (
            <div className="decide-two">
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => setStep(null)}>Batal</button>
              <button type="button" className="btn-rust" disabled={busy} onClick={() => onDecide("approve", "", "")}>
                {busy ? <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /> : "Ya, setujui"}</button>
            </div>
          )}
        </div>
      )}
      {what === "reject" && (
        <div className="decide-step">
          <label><b>Alasan ditolak</b> <span style={{ color: "var(--steel)", fontSize: 13 }}>(dibaca karyawan di HP)</span>
            <textarea className="input" rows={2} maxLength={255} value={note} onChange={(e) => setNote(e.target.value)} style={{ marginTop: 6 }} autoFocus /></label>
          <div className="decide-two">
            <button type="button" className="btn-ghost" disabled={busy} onClick={() => setStep(null)}>Batal</button>
            <button type="button" className="btn-rust" disabled={busy || !note.trim()} style={{ background: "var(--danger)" }}
                    onClick={() => onDecide("reject", note.trim(), "")}>Tolak</button>
          </div>
        </div>
      )}
    </section>
  );
}

export default function PhoneLeave({ onAll, onView }: { onAll: () => void; onView: (l: Leave) => void }) {
  const [data, setData] = useState<WaitingLeaveList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState<Step>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [cardError, setCardError] = useState<{ id: string; text: string } | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setData(await hrLeaveApi.waiting()); setError(null); }
    catch (err) { setError(readErrors(err).summary); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const decide = async (l: WaitingLeave, action: "approve" | "reject", note: string, mc: LeaveMc) => {
    setBusy(l.id); setCardError(null); setDone(null);
    try {
      await hrLeaveApi.decide(l.id, action, note, mc);
      setDone(`${l.employee.full_name}: ${l.label} ${action === "approve" ? "disetujui" : "ditolak"}${mc === "none" ? ", tidak dibayar (UL)" : ""}.`);
      setStep(null);
      setData((d) => d && { ...d, total: d.total - 1, requests: d.requests.filter((x) => x.id !== l.id) });
      await load();                                        // the others' sisa cuti and "juga cuti" may have changed
    } catch (err) { setCardError({ id: l.id, text: readErrors(err).summary }); }
    finally { setBusy(null); }
  };

  const groups = data ? [
    { title: "Menunggu Anda", rows: data.requests.filter((l) => l.waiting_hr || !l.approver) },
    { title: "Menunggu atasannya", rows: data.requests.filter((l) => !l.waiting_hr && l.approver) },
  ].filter((g) => g.rows.length > 0) : [];

  return (
    <div>
      <h1 className="display" style={{ fontSize: 24, margin: "2px 2px 12px", textTransform: "none" }}>Cuti & Izin</h1>
      {done && <div role="status" className="decide-done"><CheckCircle2 size={18} /> {done}</div>}
      {error && <div role="alert" className="decide-card" style={{ color: "var(--danger)" }}>{error}</div>}
      {!data && !error && <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>}
      {data && data.requests.length === 0 && (
        <div className="decide-card" style={{ color: "var(--workshop)", fontWeight: 700, display: "flex", gap: 10, alignItems: "center" }}>
          <CheckCircle2 size={22} /> Tidak ada pengajuan yang menunggu.
        </div>
      )}
      {groups.map((g) => (
        <div key={g.title}>
          <div className="decide-group">{g.title} ({g.rows.length})</div>
          {g.rows.map((l) => (
            <Card key={l.id} l={l} checksMc={l.kind === "sick" && (!!data?.sick_needs_hr || !!l.waiting_hr || !!l.mc)}
                  step={step} setStep={(s) => { setStep(s); setCardError(null); }} busy={busy === l.id}
                  error={cardError?.id === l.id ? cardError.text : null}
                  onDecide={(a, n, mc) => decide(l, a, n, mc)} onView={onView} />
          ))}
        </div>
      ))}
      {data && data.total > data.requests.length && (
        <div className="decide-group">{data.total - data.requests.length} pengajuan lagi tampil setelah yang di atas diputuskan.</div>
      )}
      <button type="button" className="btn-ghost decide-wide" onClick={onAll}>Semua pengajuan & catat formulir <ChevronRight size={17} /></button>
    </div>
  );
}
