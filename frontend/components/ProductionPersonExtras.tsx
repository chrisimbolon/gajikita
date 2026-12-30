"use client";
// =============================================================================
// === frontend/components/ProductionPersonExtras.tsx ===
// G43-2b (24 Des 2026): the parts of Produksi → «Per karyawan» beyond the entry list (components/ProductionPerson.tsx):
//   FuelPanel     Isi solar of a «Bagi hasil kendaraan» rate: every fill (liter x harga), «+ Isi solar», Hapus, and the
//                 fuel check (filled vs what the routes should take), like «Balance Solar» on Ismet's sheet.
//   WorkdayPanel  the days of a «Hari kerja» rate (uang makan harian): from the entries, plus HR's «+ Tambah hari»
//                 (klaim uang makan on a day without a trip) or «Tidak dihitung», a reason each, back to the rule.
// The server works everything out and checks it again (backend/apps/payroll/production.py); a staff role gets no
// rupiah. Mirrors the design «bagi_hasil_rancangan.png».
// =============================================================================
import { periodText } from "@/lib/api/leave";
import { PersonDay, PersonSummary, FuelFill, productionApi, qtyText } from "@/lib/api/production";
import { readErrors } from "@/lib/api/hr";
import { rupiah, todayISO } from "@/lib/format";
import { Plus, X } from "lucide-react";
import { useState } from "react";

const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };
const cleanQty = (t: string) => t.replace(/[^\d.,]/g, "").slice(0, 8);
const digits = (t: string) => t.replace(/\D/g, "").slice(0, 8);
const money = (t: string) => { const d = String(t ?? "").replace(/\.00$/, "").replace(/\D/g, ""); return d ? Number(d).toLocaleString("id-ID") : ""; };

type Done = (message: string) => Promise<void>;
type Fail = (message: string) => void;

export function FuelPanel({ s, fills, employee, period, canWrite, tools, onDone, onError }: {
  s: PersonSummary; fills: FuelFill[]; employee: string; period: { start: string; end: string };
  canWrite: boolean; tools: string[]; onDone: Done; onError: Fail;
}) {
  const maxDate = period.end < todayISO() ? period.end : todayISO();
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(maxDate);
  const [liters, setLiters] = useState("");
  const [price, setPrice] = useState("");
  const [tool, setTool] = useState(tools[0] ?? "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const money_ = s.fares_amount !== undefined;
  const diff = Number(s.fuel_liters ?? 0) - Number(s.route_liters ?? 0);

  const save = async () => {
    setBusy(true);
    try {
      const r = await productionApi.fuelAdd({ code: s.code, employee, date, liters: liters.trim(), price, tool: tool.trim(), note: note.trim() });
      setLiters(""); setNote(""); await onDone(r.message);
    } catch (err) { onError(readErrors(err).summary); }
    finally { setBusy(false); }
  };
  const remove = async (f: FuelFill) => {
    if (!window.confirm(`Hapus isi solar ${periodText(f.date, f.date)}, ${qtyText(f.liters)} L?`)) return;
    try { await onDone((await productionApi.fuelRemove(f.id)).message); }
    catch (err) { onError(readErrors(err).summary); }
  };

  return (
    <div style={{ marginTop: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <div className="display" style={{ fontSize: 17 }}>Isi solar · {s.label} · {qtyText(s.fuel_liters ?? 0)} L</div>
        {canWrite && !open && <button className="btn-ghost no-print" onClick={() => setOpen(true)}><Plus size={14} /> Isi solar</button>}
      </div>
      {open && canWrite && (
        <div className="no-print" style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, marginTop: 8, maxWidth: 620 }}>
          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
            <b>Isi solar</b>
            <button onClick={() => setOpen(false)} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: 8 }}>
            <label style={{ fontSize: 13 }}><div className="label">Tanggal</div>
              <input className="input" type="date" value={date} min={period.start} max={maxDate} onChange={(e) => setDate(e.target.value)} /></label>
            <label style={{ fontSize: 13 }}><div className="label">Liter</div>
              <input className="input" inputMode="decimal" value={liters} placeholder="mis. 72" style={{ textAlign: "right" }}
                     onChange={(e) => setLiters(cleanQty(e.target.value))} /></label>
            <label style={{ fontSize: 13 }}><div className="label">Harga / liter</div>
              <input className="input" inputMode="numeric" value={money(price)} placeholder={s.fuel_price_rate ? money(s.fuel_price_rate) : "bawaan"}
                     onChange={(e) => setPrice(digits(e.target.value))} /></label>
            <label style={{ fontSize: 13 }}><div className="label">Kendaraan</div>
              <input className="input" value={tool} maxLength={60} list={`fuel-${s.code}`} onChange={(e) => setTool(e.target.value)} />
              <datalist id={`fuel-${s.code}`}>{tools.map((t) => <option key={t} value={t} />)}</datalist></label>
          </div>
          <label style={{ display: "block", fontSize: 13, marginTop: 8 }}><div className="label">Catatan (boleh kosong)</div>
            <input className="input" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} /></label>
          <div style={{ ...small, marginTop: 6 }}>Harga kosong = harga bawaan di Pengaturan payroll.</div>
          <button className="btn-marigold" disabled={busy || !liters.trim() || !date} onClick={save} style={{ marginTop: 8 }}>Simpan</button>
        </div>
      )}
      {fills.length === 0 ? <div style={{ ...small, marginTop: 6 }}>Belum ada isi solar di periode ini.</div> : (
        <table className="data-table" style={{ marginTop: 6, maxWidth: 720 }}>
          <thead><tr><th>Tanggal</th><th>Kendaraan</th><th style={{ textAlign: "right" }}>Liter</th>
            {money_ && <><th style={{ textAlign: "right" }}>Harga</th><th style={{ textAlign: "right" }}>Jumlah</th></>}
            <th>Catatan</th><th className="no-print" /></tr></thead>
          <tbody>
            {fills.map((f) => (
              <tr key={f.id}>
                <td className="mono" style={{ whiteSpace: "nowrap" }}>{periodText(f.date, f.date)}</td>
                <td>{f.tool || "-"}</td>
                <td className="mono" style={{ textAlign: "right" }}>{qtyText(f.liters)} L</td>
                {money_ && <><td className="mono" style={{ textAlign: "right" }}>{f.rate !== undefined ? rupiah(f.rate) : ""}</td>
                  <td className="mono" style={{ textAlign: "right" }}>{f.amount !== undefined ? rupiah(f.amount) : ""}</td></>}
                <td style={small}>{f.note || "-"}</td>
                <td className="no-print">{f.can_delete && canWrite &&
                  <button className="btn-ghost" style={{ padding: "4px 10px", fontSize: 12.5 }} onClick={() => remove(f)}>Hapus</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div style={{ background: "var(--info-soft)", borderRadius: 10, padding: "9px 11px", fontSize: 12.5, marginTop: 8, maxWidth: 720 }}>
        Cek solar: terisi <b>{qtyText(s.fuel_liters ?? 0)} L</b>, terpakai menurut rute <b>{qtyText(s.route_liters ?? 0)} L</b>,
        selisih <b>{qtyText(Math.round(diff * 100) / 100)} L</b>. Yang dipotong dari ongkos: solar yang diisi.
      </div>
    </div>
  );
}

export function WorkdayPanel({ s, days, employee, period, canWrite, onDone, onError }: {
  s: PersonSummary; days: PersonDay[]; employee: string; period: { start: string; end: string };
  canWrite: boolean; onDone: Done; onError: Fail;
}) {
  const maxDate = period.end < todayISO() ? period.end : todayISO();
  const [adding, setAdding] = useState(false);
  const [date, setDate] = useState(maxDate);
  const [reason, setReason] = useState("");
  const [off, setOff] = useState<string | null>(null);              // the date being set to «tidak dihitung»
  const [times, setTimes] = useState("1");                          // G48: with extra_over HR may also choose 1 or 2
  const two = !!s.extra_over;
  const [busy, setBusy] = useState(false);

  const ruleOf = (date: string) => Number(days.find((d) => d.date === date)?.rule ?? 0);
  /** what HR did to a day: added one, took it away, or (G48) counts it once instead of twice */
  const byHand = (d: PersonDay) => Number(d.value) === 0 ? "tidak dihitung" : Number(d.value) > Number(d.rule) ? "ditambah HR" : `jadi ${Number(d.value)}× (HR)`;
  const send = async (d: string, value: string, why: string) => {
    setBusy(true);
    try {
      const r = await productionApi.dayFix({ code: s.code, employee, date: d, value, reason: why.trim() });
      setAdding(false); setOff(null); setReason(""); await onDone(r.message);
    } catch (err) { onError(readErrors(err).summary); }
    finally { setBusy(false); }
  };

  return (
    <div style={{ marginTop: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <div className="display" style={{ fontSize: 17 }}>{s.label} · {qtyText(s.quantity)} {s.unit}</div>
        {canWrite && !adding && <button className="btn-ghost no-print" onClick={() => { setAdding(true); setOff(null); setReason(""); setTimes("1"); }}>
          <Plus size={14} /> Tambah hari</button>}
      </div>
      <div style={small}>Hari kerja = tanggal yang ada catatan di {s.from.join(", ")}. HR bisa menambah hari tanpa catatan
        (mis. klaim uang makan) atau mengeluarkan satu hari, dengan alasan.
        {two && ` Lebih dari ${qtyText(s.extra_over ?? 0)} jam sehari = 2×.`}</div>
      {adding && canWrite && (
        <div className="no-print" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end", marginTop: 8,
                                           background: "var(--paper)", borderRadius: 10, padding: 10 }}>
          <label style={{ fontSize: 13 }}><div className="label">Tanggal</div>
            <input className="input" type="date" value={date} min={period.start} max={maxDate} onChange={(e) => setDate(e.target.value)} /></label>
          {two && <label style={{ fontSize: 13 }}><div className="label">Dihitung</div>
            <select className="input" value={times} onChange={(e) => setTimes(e.target.value)} style={{ width: 130 }}><option value="1">1×</option><option value="2">2×</option></select></label>}
          <label style={{ fontSize: 13, flex: 1, minWidth: 220 }}><div className="label">Alasan</div>
            <input className="input" value={reason} maxLength={200} placeholder="mis. klaim uang makan, menunggu muatan"
                   onChange={(e) => setReason(e.target.value)} /></label>
          <button className="btn-rust" disabled={busy || !reason.trim()} onClick={() => send(date, times, reason)}>Tambah</button>
          <button className="btn-ghost" onClick={() => setAdding(false)}>Batal</button>
        </div>
      )}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
        {days.map((d) => {
          const counted = Number(d.value) > 0;
          const byHr = !!d.fix;
          return (
            <span key={d.date} className="pill" title={d.fix ? `${d.fix.reason} (${d.fix.by})` : "dari catatan"}
                  style={{ background: !counted ? "var(--paper-2)" : byHr ? "var(--info-soft)" : "var(--workshop-lt)",
                           color: !counted ? "var(--steel)" : byHr ? "var(--action)" : "#1E6B44",
                           textDecoration: counted ? undefined : "line-through" }}>
              {periodText(d.date, d.date)}{Number(d.value) > 1 ? " · 2×" : ""}{byHr ? ` · ${byHand(d)}` : ""}
              {canWrite && (byHr
                ? <button className="no-print" onClick={() => send(d.date, "", "")} disabled={busy} title="Ikuti aturan"
                          style={{ background: "none", border: "none", padding: 0, marginLeft: 4, color: "inherit", cursor: "pointer" }}>↺</button>
                : <button className="no-print" onClick={() => { setOff(d.date); setAdding(false); setReason(""); setTimes("0"); }} title={two ? "Ubah hitungan" : "Tidak dihitung"}
                          style={{ background: "none", border: "none", padding: 0, marginLeft: 4, color: "inherit", cursor: "pointer" }}>×</button>)}
            </span>
          );
        })}
      </div>
      {off && canWrite && (
        <div className="no-print" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end", marginTop: 8,
                                           background: "var(--paper)", borderRadius: 10, padding: 10 }}>
          <label style={{ fontSize: 13, flex: 1, minWidth: 220 }}><div className="label">{periodText(off, off)} {two ? "" : "tidak dihitung "}· alasan</div>
            <input className="input" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} /></label>
          {two && <label style={{ fontSize: 13 }}><div className="label">Dihitung</div>
            <select className="input" value={times} onChange={(e) => setTimes(e.target.value)} style={{ width: 130 }}><option value="0">tidak dihitung</option><option value="1">1×</option><option value="2">2×</option></select></label>}
          <button className="btn-rust" disabled={busy || (!reason.trim() && Number(times) !== ruleOf(off))} onClick={() => send(off, times, reason)}>Simpan</button>
          <button className="btn-ghost" onClick={() => setOff(null)}>Batal</button>
        </div>
      )}
      {days.some((d) => d.fix) && (
        <ul style={{ ...small, margin: "8px 0 0", paddingLeft: 18, listStyle: "disc" }}>
          {days.filter((d) => d.fix).map((d) => (
            <li key={d.date}>{periodText(d.date, d.date)}: {byHand(d).replace(" HR", "")} — {d.fix!.reason} ({d.fix!.by})</li>
          ))}
        </ul>
      )}
    </div>
  );
}
