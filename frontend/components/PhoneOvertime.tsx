"use client";
// =============================================================================
// === frontend/components/PhoneOvertime.tsx ===
// Lembur waiting for HR, one card per day (G34-2, 17 Des 2026). The same list, the same box and the same two decisions
// as Tinjau per periode on the laptop: "Bayar lembur" with the hours in the box, or "Tanpa lembur". One tap decides,
// "Urungkan" puts it back. No form (SPL) yet? Leave the card: undecided lembur is not paid.
// A late or early day keeps its fine here, unless HR forgave it before; forgiving stays on the laptop.
// =============================================================================
import { HrNoteLine } from "@/components/HrNote";
import { ReviewPeriodData, ReviewPeriodRow, attendanceApi, minutesText } from "@/lib/api/attendance";
import { readErrors } from "@/lib/api/hr";
import { hoursText, parseHours, proposedPay } from "@/lib/overtimeInput";
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Info, Loader2, Undo2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

const PAGE = 100;                                              // review_bulk.PAGE_SIZE
const DAY = new Intl.DateTimeFormat("id-ID", { timeZone: "UTC", weekday: "long", day: "numeric", month: "short" });
const dayText = (iso: string) => DAY.format(new Date(`${iso}T00:00:00Z`));
const jam = (m: number) => `${hoursText(m)} jam`;                // as in the box: "2 jam", "2:10 jam"
const FINED = ["late", "early_out", "no_clock_in", "no_clock_out"];

function Card({ r, cap, busy, error, onDecide }: {
  r: ReviewPeriodRow; cap: number | null; busy: boolean; error: string | null; onDecide: (minutes: number) => void;
}) {
  const proposed = r.overtime_proposed_minutes || 0;
  const [text, setText] = useState(() => hoursText(proposedPay(proposed, r.kinds.includes("day_off_work"), cap)));
  const minutes = parseHours(text);
  const canPay = r.employee.overtime_eligible !== false;
  const others = r.review_reasons.filter((x) => !x.startsWith("Lembur"));
  const move = (up: boolean) => {                               // to the next whole ½ hour
    const m = minutes ?? 0;
    setText(hoursText(Math.min(24 * 60, Math.max(0, up ? Math.floor(m / 30) * 30 + 30 : Math.ceil(m / 30) * 30 - 30))));
  };
  return (
    <section className="decide-card">
      <h2>{r.employee.full_name}</h2>
      <div style={{ fontSize: 15.5 }}>{dayText(r.date)} · masuk <b>{r.first_in ?? "?"}</b>, pulang <b>{r.last_out ?? "?"}</b></div>
      <ul className="decide-facts">
        <li><Info size={16} /> <span>Menurut jam absen: lembur <b>{minutesText(proposed)}</b>{r.kinds.includes("day_off_work") ? " (hari libur)" : ""}</span></li>
        {others.map((x) => <li key={x} style={{ color: "var(--hazard-dark)" }}><AlertTriangle size={16} /> {x}</li>)}
        {r.kinds.some((k) => FINED.includes(k)) && <li><Info size={16} /> Potongannya tetap menurut aturan. Mau dimaafkan? Buka tabel lengkap di bawah.</li>}
        {r.over_legal && <li style={{ color: "var(--hazard-dark)" }}><AlertTriangle size={16} /> Lebih dari 4 jam di hari kerja (batas PP 35/2021); tetap dibayar</li>}
        {r.hr_note && <li><HrNoteLine note={r.hr_note} maxWidth={260} /></li>}
      </ul>
      {canPay ? (
        <div className="decide-hours">
          <span>Lembur dibayar</span>
          <button type="button" className="btn-ghost" aria-label="Kurangi setengah jam" disabled={busy} onClick={() => move(false)}>−</button>
          <input className="input" inputMode="decimal" value={text} aria-label={`Lembur dibayar ${r.employee.full_name} ${r.date}, jam`}
                 onChange={(e) => setText(e.target.value)} style={minutes === null ? { borderColor: "var(--danger)" } : undefined} />
          <button type="button" className="btn-ghost" aria-label="Tambah setengah jam" disabled={busy} onClick={() => move(true)}>+</button>
          <span>jam</span>
        </div>
      ) : <div className="decide-error" style={{ color: "var(--hazard-dark)" }}>Karyawan ini tidak berhak upah lembur.</div>}
      {canPay && minutes === null && <div className="decide-error">Tulis jam seperti 2, 2,5 atau 1:30.</div>}
      {error && <div role="alert" className="decide-error">{error}</div>}
      <div className="decide-two">
        <button type="button" className="btn-ghost" disabled={busy} onClick={() => onDecide(0)}>Tanpa lembur</button>
        {canPay && (
          <button type="button" className="btn-rust" disabled={busy || !minutes} onClick={() => minutes && onDecide(minutes)}>
            {busy ? <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /> : minutes ? `Bayar ${jam(minutes)}` : "Bayar"}
          </button>
        )}
      </div>
    </section>
  );
}

export default function PhoneOvertime() {
  const [month, setMonth] = useState<string | undefined>(undefined);
  const [data, setData] = useState<ReviewPeriodData | null>(null);
  const [rows, setRows] = useState<ReviewPeriodRow[]>([]);
  const [left, setLeft] = useState(0);                          // how many days still wait, shown or not
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [cardError, setCardError] = useState<{ id: string; text: string } | null>(null);
  const [done, setDone] = useState<{ text: string; batch: string | null } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const d = await attendanceApi.reviewPeriod({ month, kind: "overtime" });
      setData(d); setRows(d.rows); setLeft(d.total); setError(null);
    } catch (err) { setError(readErrors(err).summary); }
    finally { setLoading(false); }
  }, [month]);
  useEffect(() => { load(); }, [load]);

  // Decided days left the server's list, so the next ones are on the page after the cards still open here.
  const more = async () => {
    setLoading(true);
    try {
      const d = await attendanceApi.reviewPeriod({ month, kind: "overtime", page: Math.floor(rows.length / PAGE) + 1 });
      setRows((cur) => [...cur, ...d.rows.filter((r) => !cur.some((c) => c.day_id === r.day_id))]);
      setLeft(d.total); setError(null);
    } catch (err) { setError(readErrors(err).summary); }
    finally { setLoading(false); }
  };

  const decide = async (r: ReviewPeriodRow, minutes: number) => {
    const id = r.day_id!;
    setBusy(id); setCardError(null);
    try {
      const x = await attendanceApi.bulkDecide({ action: minutes ? "pay_overtime" : "no_overtime", note: "", waive_late: false, ids: [id],
                                                 ...(minutes ? { overtime: { [id]: minutes } } : {}) });
      if (!x.decided) {                                         // locked or changed meanwhile: say why, keep the card
        setCardError({ id, text: x.own_message ?? `Tidak disimpan: ${x.skipped_list?.[0]?.message ?? "hari ini sudah diubah"}.` });   // G38-2
        return;
      }
      setDone({ text: `${r.employee.full_name}, ${dayText(r.date)}: ${minutes ? `lembur ${jam(minutes)} dibayar` : "hadir, tanpa lembur"}.`, batch: x.batch ?? null });
      setRows((cur) => cur.filter((c) => c.day_id !== id)); setLeft((n) => n - 1);
    } catch (err) { setCardError({ id, text: readErrors(err).summary }); }
    finally { setBusy(null); }
  };

  const undo = async () => {
    if (!done?.batch) return;
    setBusy("undo");
    try {
      const x = await attendanceApi.undoBulk(done.batch);
      setDone({ text: x.undone ? "Diurungkan: hari itu menunggu lagi." : `Tidak bisa diurungkan: ${x.skipped_list?.[0]?.message ?? "sudah diubah"}.`, batch: null });
      await load();
    } catch (err) { setDone({ text: readErrors(err).summary, batch: null }); }
    finally { setBusy(null); }
  };

  const go = (m: string) => { setMonth(m); setData(null); setRows([]); setDone(null); setCardError(null); };

  return (
    <div style={{ maxWidth: 560 }}>
      <h1 className="display" style={{ fontSize: 24, margin: "2px 2px 8px", textTransform: "none" }}>Lembur menunggu</h1>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
        <button type="button" className="btn-ghost decide-arrow" disabled={!data || !!busy} onClick={() => data && go(data.prev)} aria-label="Periode sebelumnya"><ChevronLeft size={20} /></button>
        <div style={{ flexGrow: 1, textAlign: "center" }}>
          <b style={{ color: "var(--midnight)" }}>{data ? `Periode ${data.label}` : "…"}</b>
          <div style={{ fontSize: 13.5, color: "var(--steel)" }}>{data ? (left ? `${left} hari menunggu` : "semua beres") : " "}</div>
        </div>
        <button type="button" className="btn-ghost decide-arrow" disabled={!data || !!busy} onClick={() => data && go(data.next)} aria-label="Periode berikutnya"><ChevronRight size={20} /></button>
      </div>

      {done && (
        <div role="status" className="decide-done"><CheckCircle2 size={18} /> <span style={{ flexGrow: 1 }}>{done.text}</span>
          {done.batch && <button type="button" className="btn-ghost" disabled={!!busy} onClick={undo}><Undo2 size={16} /> Urungkan</button>}
        </div>
      )}
      {error && <div role="alert" className="decide-card" style={{ color: "var(--danger)" }}>{error}</div>}
      {rows.length > 0 && <p style={{ margin: "0 2px 12px", fontSize: 13.5, color: "var(--steel)" }}>Belum ada form lemburnya? Biarkan saja. Lembur yang belum diputuskan tidak dibayar.</p>}
      {rows.map((r) => (
        <Card key={r.day_id} r={r} cap={data?.cap_minutes ?? null} busy={busy === r.day_id} error={cardError && cardError.id === r.day_id ? cardError.text : null}
              onDecide={(m) => decide(r, m)} />
      ))}
      {loading && <div style={{ padding: 16, color: "var(--steel)" }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>}
      {!loading && data && left === 0 && (
        <div className="decide-card" style={{ color: "var(--workshop)", fontWeight: 700, display: "flex", gap: 10, alignItems: "center" }}>
          <CheckCircle2 size={22} /> Tidak ada lembur yang menunggu di periode ini.
        </div>
      )}
      {!loading && left > rows.length && <button type="button" className="btn-ghost decide-wide" onClick={more}>Tampilkan lagi ({left - rows.length} hari)</button>}
      <Link href="/dashboard/absensi/tinjau/periode?kind=overtime" className="btn-ghost decide-wide" style={{ textDecoration: "none", marginTop: 8 }}>Buka tabel lengkap <ChevronRight size={17} /></Link>
    </div>
  );
}
