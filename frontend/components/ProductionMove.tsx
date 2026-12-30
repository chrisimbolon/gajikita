"use client";
// =============================================================================
// G48b (30 Des 2026): Produksi → «Per karyawan» → «Pindahkan catatan». A period entered under the wrong tarif goes to
// the right one in one step (HR only): dates, quantities, vehicles and notes stay. The server decides what is allowed
// and says why not (backend/apps/payroll/production_move.py); nothing is offered here that it would always refuse.
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { PersonPeriod, PersonSummary, productionApi, qtyText } from "@/lib/api/production";
import { ArrowRight } from "lucide-react";
import { useState } from "react";

type Person = NonNullable<PersonPeriod["person"]>;

/** the tarif this person's entries of `s` could go to: per date, in the same unit, not bagi hasil */
const targets = (person: Person, s: PersonSummary) => person.summary.filter((t) =>
  t.code !== s.code && t.source === "produksi" && t.eligible !== false && t.entry_unit.toLowerCase() === s.entry_unit.toLowerCase());

export default function ProductionMove({ person, month, onDone, onError }: {
  person: Person; month: string; onDone: (message: string) => Promise<void>; onError: (message: string) => void;
}) {
  const from = person.summary.filter((s) => s.source === "produksi" && person.entries.some((x) => x.code === s.code) && targets(person, s).length > 0);
  const [open, setOpen] = useState(false);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [busy, setBusy] = useState(false);
  if (!from.length) return null;
  const old = from.find((s) => s.code === a) ?? from[0];
  const list = targets(person, old);
  const next = list.find((s) => s.code === b) ?? list[0];
  const n = person.entries.filter((x) => x.code === old.code).length;

  const move = async () => {
    setBusy(true);
    try {
      const r = await productionApi.move({ employee: person.id, from: old.code, to: next.code, month });
      setOpen(false); await onDone(r.message);
    } catch (err) { onError(readErrors(err).summary); }
    finally { setBusy(false); }
  };

  if (!open) {
    return <button className="btn-ghost no-print" style={{ marginTop: 10, padding: "6px 12px", fontSize: 13 }} onClick={() => setOpen(true)}>
      Salah tarif? Pindahkan catatan</button>;
  }
  return (
    <div className="no-print" style={{ background: "var(--info-soft)", border: "1px solid var(--info-line)", borderRadius: 12, padding: 12, marginTop: 10, maxWidth: 720 }}>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
        <label style={{ fontSize: 13 }}><div className="label">Dari tarif</div>
          <select className="input" value={old.code} onChange={(e) => { setA(e.target.value); setB(""); }} style={{ width: 210 }}>
            {from.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}</select></label>
        <ArrowRight size={16} style={{ marginBottom: 12 }} />
        <label style={{ fontSize: 13 }}><div className="label">Ke tarif</div>
          <select className="input" value={next.code} onChange={(e) => setB(e.target.value)} style={{ width: 210 }}>
            {list.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}</select></label>
        <button className="btn-rust" disabled={busy} onClick={move}>Pindahkan {n} catatan</button>
        <button className="btn-ghost" onClick={() => setOpen(false)}>Batal</button>
      </div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 8 }}>
        Semua catatan {old.label} di halaman ini ({qtyText(old.recorded)} {old.entry_unit}) pindah ke {next.label}. Tanggal, jumlah, alat dan catatannya
        tetap. Bisa dipindahkan kembali dengan cara yang sama.
      </div>
    </div>
  );
}
