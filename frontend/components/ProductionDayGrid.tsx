"use client";
// =============================================================================
// === frontend/components/ProductionDayGrid.tsx ===
// G26-3 (3 Des 2026): "Isi per hari" — one date, every entitled person, that day's quantity each, saved at once.
// The way DKCB's TM sheet works (one row per date, one column per driver). Used on the operator's phone and by HR.
// A cell is the person's TOTAL for the day: typing 7,5 makes the day 7,5 (one entry added, changed or, when
// emptied, deleted). A day made of several tickets or with a No. DO is read-only here: changed one by one in the
// list, so no ticket is ever lost. A list pasted from Excel fills down. The server decides everything again
// (backend/apps/payroll/production.py save_day / plan_day).
// =============================================================================
import { DayBody, ProdEntry, ProdPerson, qtyText } from "@/lib/api/production";
import { Loader2, Save } from "lucide-react";
import { useMemo, useState, type ClipboardEvent } from "react";

/** what a quantity can hold (the unit pasted after it is dropped) */
function cleanQty(text: string, unit: string): string {
  let t = text.trim();
  if (unit && t.toLowerCase().endsWith(unit.toLowerCase())) t = t.slice(0, -unit.length);
  return t.replace(/[^\d.,]/g, "").slice(0, 10);
}
/** "7,5" / "7.5" / "1.234,5" -> number; "" -> 0; "1.234" and anything else -> NaN (mirrors piece_rates.parse_quantity) */
function qtyNumber(text: string): number {
  let t = text.replace(/\s/g, "");
  if (t === "") return 0;
  if (t.includes(",")) {
    if (!/^(\d{1,3}(\.\d{3})+|\d+),\d+$/.test(t)) return NaN;
    t = t.replace(/\./g, "").replace(",", ".");
  } else if (t.includes(".") && !/^\d+\.\d{1,2}$/.test(t)) return NaN;
  if (!/^\d+(\.\d{1,2})?$/.test(t) || Number(t) > 99999.99) return NaN;
  return Number(t);
}

export default function ProductionDayGrid({ code, unit, people, entries, today, earliest, onSave }: {
  code: string; unit: string; people: ProdPerson[]; entries: ProdEntry[]; today: string; earliest?: string;
  onSave: (body: DayBody) => Promise<boolean>;                    // true = saved
}) {
  const [date, setDate] = useState(today);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const day = useMemo(() => {
    const m: Record<string, { total: number; n: number; ref: boolean }> = {};
    for (const x of entries) {
      if (x.code !== code || x.date !== date) continue;
      const r = m[x.employee.id] ?? (m[x.employee.id] = { total: 0, n: 0, ref: false });
      r.total += Number(x.quantity); r.n += 1; r.ref = r.ref || !!x.ref;
    }
    return m;
  }, [entries, code, date]);

  const saved = (id: string) => (day[id] ? qtyText(day[id].total) : "");
  const value = (id: string) => (id in edits ? edits[id] : saved(id));
  const fixed = (id: string) => !!day[id] && (day[id].n > 1 || day[id].ref);
  const setCell = (id: string, v: string) => setEdits((cur) => {
    const n = { ...cur };
    if (v === saved(id)) delete n[id]; else n[id] = v;
    return n;
  });
  const dirty = Object.keys(edits).length;
  const bad = Object.values(edits).some((v) => !Number.isFinite(qtyNumber(v)));
  const total = people.reduce((s, p) => { const n = qtyNumber(value(p.id)); return s + (Number.isFinite(n) ? n : 0); }, 0);

  const changeDate = (d: string) => {
    if (dirty && !window.confirm("Ada isian yang belum disimpan. Ganti tanggal dan buang isian itu?")) return;
    setEdits({}); setDate(d);
  };
  /** a column pasted from Excel fills down from this row */
  const paste = (e: ClipboardEvent<HTMLInputElement>, index: number) => {
    const text = e.clipboardData.getData("text");
    if (!/\n/.test(text.trim())) return;
    e.preventDefault();
    text.replace(/\r/g, "").replace(/\n$/, "").split("\n").forEach((ln, k) => {
      const p = people[index + k];
      if (p && !fixed(p.id)) setCell(p.id, cleanQty(ln.split("\t")[0], unit));
    });
  };
  const save = async () => {
    setBusy(true);
    try {
      const rows = Object.entries(edits).map(([employee, quantity]) => ({ employee, quantity: quantity || "0" }));
      if (await onSave({ code, date, rows })) setEdits({});
    } finally { setBusy(false); }
  };

  return (
    <div>
      <label style={{ display: "block", maxWidth: 220 }}>
        <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Tanggal</div>
        <input className="input" type="date" value={date} max={today} min={earliest} style={{ width: "100%", fontSize: 15 }}
               onChange={(e) => e.target.value && changeDate(e.target.value)} />
      </label>
      <div style={{ marginTop: 10 }}>
        {people.map((p, i) => {
          const v = value(p.id);
          const n = qtyNumber(v);
          const changed = p.id in edits;
          return (
            <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 0", borderTop: "1px solid var(--line)" }}>
              <div style={{ flexGrow: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{p.full_name}</div>
                <div style={{ fontSize: 12, color: "var(--steel)" }}>{p.employee_no}</div>
              </div>
              {fixed(p.id) ? (
                <div style={{ textAlign: "right", fontSize: 13 }}>
                  <b>{saved(p.id)} {unit}</b>
                  <div style={{ fontSize: 12, color: "var(--steel)" }}>
                    {day[p.id].n > 1 ? `${day[p.id].n} catatan` : "ada No. DO"} · ubah di daftar</div>
                </div>
              ) : (
                <div style={{ textAlign: "right" }}>
                  <input className="input" inputMode="decimal" value={v} placeholder={unit} aria-label={`${p.full_name} ${unit}`}
                         onChange={(e) => setCell(p.id, cleanQty(e.target.value, unit))} onPaste={(e) => paste(e, i)}
                         style={{ width: 96, textAlign: "right", fontSize: 15,
                                  ...(changed ? { background: "var(--hazard-light)", borderColor: "var(--hazard-dark)" } : {}) }} />
                  {changed && !Number.isFinite(n) && <div style={{ fontSize: 12, color: "var(--danger)" }}>pakai koma, mis. 7,5</div>}
                  {changed && v === "" && saved(p.id) && <div style={{ fontSize: 12, color: "var(--steel)" }}>dihapus</div>}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700, padding: "8px 0", borderTop: "2px solid var(--line)" }}>
        <span>Total hari ini</span><span>{qtyText(total)} {unit}</span>
      </div>
      <button className="btn-marigold" disabled={busy || dirty === 0 || bad} onClick={save}
              style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 6,
                       display: "flex", alignItems: "center", gap: 6 }}>
        {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={16} />}
        {dirty ? `Simpan ${dirty} perubahan` : "Tidak ada perubahan"}
      </button>
    </div>
  );
}
