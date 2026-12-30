"use client";
// =============================================================================
// === frontend/components/production/BulkTable.tsx ===
// G45-2b (28 Des 2026): «Isi di tabel»: one row per job per date, several people at once. Pasting from Excel works from
// the cell the cursor is in (lib/bulkRows.ts). "Dihitung" is a help while typing; the server's Pratinjau decides, and
// its message for a row shows under that row.
// =============================================================================
import type { BulkOptions } from "@/lib/api/productionBulk";
import { Draft, FIELDS, Field, Live, live, nextRow, paste, rateOf, rowSpan, routeNames, splitJenis, TABLE_MAX, uses } from "@/lib/bulkRows";
import { rupiah, todayISO } from "@/lib/format";
import { Plus, X } from "lucide-react";
import { ClipboardEvent, KeyboardEvent, memo, useCallback, useEffect, useMemo, useRef } from "react";

const HEAD: [string, number][] = [["Tanggal", 134], ["Karyawan", 156], ["Jenis", 156], ["Rute", 176], ["Alat / kendaraan", 150],
                                  ["Jumlah", 104], ["Harga / L", 80], ["Pekerjaan / catatan", 160], ["Hitung hari", 96]];
const [NO, SUM, DEL] = [34, 122, 34];
const WIDTH = HEAD.reduce((t, [, w]) => t + w, NO + SUM + DEL);

interface RowProps {
  r: Draft; i: number; o: BulkOptions; max: string; got?: Live; error?: string;
  onChange: (key: string, patch: Partial<Draft>) => void; onRemove: (key: string) => void; onEnter: (i: number) => void;
}

const Row = memo(function Row({ r, i, o, max, got, error, onChange, onRemove, onEnter }: RowProps) {
  const u = uses(o, r.jenis);
  const [type] = splitJenis(r.jenis);
  const rate = rateOf(o, r.jenis);
  const span = rowSpan(o, r.jenis), today = todayISO();                                       // G48: the dates of its own rate
  const last = rate?.calendar ? (span.end < today ? span.end : today) : max;
  const set = (f: keyof Draft, v: string) => {
    const bad = { ...(r.bad ?? {}) };
    delete bad[f as Field];
    onChange(r.key, { [f]: v, bad });
  };
  const mayHave = (list: string[]) => !r.employee || list.includes(r.employee);
  const daily = o.jenis.filter((j) => mayHave(j.eligible));
  const items = o.components.filter(() => !r.employee || o.item_people.some((p) => p.id === r.employee));
  const known = r.jenis && [...daily.map((j) => `entry:${j.code}`), ...daily.filter((j) => j.shared).map((j) => `fuel:${j.code}`),
                            ...items.map((c) => `item:${c.code}`)].includes(r.jenis);
  const people = o.people.concat(o.item_people.filter((p) => !o.people.some((x) => x.id === p.id)));
  const cell = (f: Field, on: boolean, body: React.ReactNode) => (
    <td className={on ? (r.bad?.[f] ? "bad" : "") : "off"} title={r.bad?.[f] ? `«${r.bad[f]}» tidak ada di daftar` : undefined}>
      {on ? body : null}{r.bad?.[f] && <div className="hint">«{r.bad[f]}»?</div>}
    </td>
  );
  const enter = (e: KeyboardEvent) => { if (e.key === "Enter") { e.preventDefault(); onEnter(i); } };
  const at = (f: Field) => ({ "data-row": i, "data-field": f });
  return (
    <>
      <tr>
        <td className="no">{i + 1}</td>
        {cell("date", u.date, <input {...at("date")} type="date" aria-label={`Tanggal baris ${i + 1}`} value={r.date} min={span.start} max={last}
                                     onChange={(e) => set("date", e.target.value)} />)}
        {cell("employee", true, (
          <select {...at("employee")} aria-label={`Karyawan baris ${i + 1}`} value={r.employee} onChange={(e) => set("employee", e.target.value)}>
            <option value="">Pilih</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
          </select>))}
        {cell("jenis", true, (
          <select {...at("jenis")} aria-label={`Jenis baris ${i + 1}`} value={r.jenis} onChange={(e) => set("jenis", e.target.value)}>
            <option value="">Pilih</option>
            {r.jenis && !known && <option value={r.jenis}>(tidak berhak) {rate?.label ?? "komponen"}</option>}
            {daily.length > 0 && <optgroup label="Catatan harian">
              {daily.map((j) => <option key={j.code} value={`entry:${j.code}`}>{j.label}</option>)}</optgroup>}
            {daily.some((j) => j.shared) && <optgroup label="Solar">
              {daily.filter((j) => j.shared).map((j) => <option key={j.code} value={`fuel:${j.code}`}>
                Isi solar{o.jenis.filter((x) => x.shared).length > 1 ? ` · ${j.label}` : ""}</option>)}</optgroup>}
            {items.length > 0 && <optgroup label="Komponen gaji (sebulan)">
              {items.map((c) => <option key={c.code} value={`item:${c.code}`}>{c.label}</option>)}</optgroup>}
          </select>))}
        {cell("route", u.route, (
          <select {...at("route")} aria-label={`Rute baris ${i + 1}`} value={r.route} onChange={(e) => set("route", e.target.value)}>
            <option value="">Pilih</option>
            {routeNames(rate).map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}
          </select>))}
        {cell("tool", u.tool, <input {...at("tool")} list="bulk-tools" aria-label={`Alat atau kendaraan baris ${i + 1}`} value={r.tool} maxLength={60}
                                     onChange={(e) => set("tool", e.target.value)} />)}
        {cell("quantity", u.quantity, (
          <span className="qty"><input {...at("quantity")} inputMode="decimal" aria-label={`Jumlah baris ${i + 1}`} value={r.quantity} maxLength={14}
                                       onKeyDown={enter} onChange={(e) => set("quantity", e.target.value.replace(/[^\d.,]/g, ""))} />
            <i>{u.unit === "rupiah" ? "Rp" : u.unit}</i></span>))}
        {cell("price", u.price, <input {...at("price")} inputMode="numeric" aria-label={`Harga solar baris ${i + 1}`} value={r.price} style={{ textAlign: "right" }}
                                       placeholder={rate?.fuel_rate ? new Intl.NumberFormat("id-ID").format(Number(rate.fuel_rate)) : ""}
                                       onChange={(e) => set("price", e.target.value.replace(/[^\d.]/g, ""))} />)}
        {cell("note", true, <input {...at("note")} aria-label={`Pekerjaan atau catatan baris ${i + 1}`} value={r.note} maxLength={200} onKeyDown={enter}
                                   onChange={(e) => set("note", e.target.value)} />)}
        <td className={u.day ? "" : "off"}>{u.day && (
          <select aria-label={`Hitung hari baris ${i + 1}`} value={r.day} onChange={(e) => set("day", e.target.value)}>
            <option value="">{rate?.counted ? "Pilih" : "ikut aturan"}</option>{rate?.extra_over && <option value="2">2</option>}<option value="1">1</option>
            {!rate?.counted && <option value="½">½</option>}<option value="0">0</option>
          </select>)}</td>
        <td className="got stay sum">{got && <>
          <b className={got.half || (got.amount ?? 0) < 0 ? "half" : ""}>{got.text}</b>
          {got.amount !== undefined && <span>{got.amount < 0 ? "− " : ""}{rupiah(Math.abs(got.amount))}</span>}</>}</td>
        <td className="no stay"><button type="button" aria-label={`Hapus baris ${i + 1}`} onClick={() => onRemove(r.key)}><X size={15} /></button></td>
      </tr>
      {(error || (u.day && r.day)) && (
        <tr className="under"><td /><td colSpan={11}>
          {u.day && r.day && <label>Alasan hitung hari (wajib):{" "}
            <input className="reason" value={r.reason} maxLength={200} placeholder="mis. klaim uang makan, menunggu muatan"
                   onChange={(e) => set("reason", e.target.value)} /></label>}
          {error && <div className="err">{error}</div>}
        </td></tr>
      )}
    </>
  );
});

export default function BulkTable({ o, rows, setRows, max, errors }: {
  o: BulkOptions; rows: Draft[]; setRows: (f: (r: Draft[]) => Draft[]) => void; max: string; errors: Record<string, string>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const goTo = useRef<number | null>(null);
  const got = useMemo(() => live(o, rows), [o, rows]);

  const change = useCallback((key: string, patch: Partial<Draft>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r))), [setRows]);
  const remove = useCallback((key: string) => setRows((rs) => (rs.length > 1 ? rs.filter((r) => r.key !== key) : [nextRow()])), [setRows]);
  const add = () => { goTo.current = rows.length; setRows((rs) => (rs.length < TABLE_MAX ? [...rs, nextRow(rs[rs.length - 1])] : rs)); };
  // Enter in Jumlah / catatan: the same column's next row, a new one at the end
  const enter = useCallback((i: number) => {
    goTo.current = i + 1;
    setRows((rs) => (i === rs.length - 1 && rs.length < TABLE_MAX ? [...rs, nextRow(rs[i])] : [...rs]));
  }, [setRows]);
  useEffect(() => {
    if (goTo.current === null) return;
    box.current?.querySelector<HTMLElement>(`[data-row="${goTo.current}"][data-field="date"]`)?.focus();
    goTo.current = null;
  }, [rows]);

  const onPaste = (e: ClipboardEvent) => {
    const text = e.clipboardData.getData("text/plain");
    const el = (e.target as HTMLElement).closest<HTMLElement>("[data-field]");
    if (!/[\t\n]/.test(text.trim()) && !(el?.dataset.field === "date" && text.trim())) return;      // one word: as usual
    e.preventDefault();
    const at = Number(el?.dataset.row ?? 0), field = (el?.dataset.field as Field | undefined) ?? FIELDS[0];
    setRows((rs) => paste(o, rs, at, field, text).slice(0, TABLE_MAX));
  };

  return (
    <div>
      <div ref={box} className="table-scroll bulk" onPaste={onPaste}>
        <table style={{ width: "100%", minWidth: WIDTH }}>
          <colgroup><col style={{ width: NO }} />{HEAD.map(([t, w]) => <col key={t} style={{ width: w }} />)}<col style={{ width: SUM }} /><col style={{ width: DEL }} /></colgroup>
          <thead><tr><th>#</th>{HEAD.map(([t]) => <th key={t}>{t}</th>)}<th className="stay sum">Dihitung</th><th className="stay" /></tr></thead>
          <tbody>
            {rows.map((r, i) => <Row key={r.key} r={r} i={i} o={o} max={max} got={got.get(r.key)} error={errors[r.key]}
                                     onChange={change} onRemove={remove} onEnter={enter} />)}
          </tbody>
        </table>
        <datalist id="bulk-tools">{o.tools.map((t) => <option key={t} value={t} />)}</datalist>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 10, flexWrap: "wrap" }}>
        <button type="button" className="btn-ghost" onClick={add} disabled={rows.length >= TABLE_MAX}><Plus size={15} style={{ verticalAlign: "-3px" }} /> Tambah baris</button>
        <span style={{ fontSize: 12.5, color: "var(--steel)" }}>
          {rows.length >= TABLE_MAX ? `Tabel ini paling banyak ${TABLE_MAX} baris. Untuk lebih banyak, pakai Excel.`
            : "Tempel dari Excel: klik selnya, lalu Ctrl+V / ⌘V. Enter di Jumlah = baris berikutnya."}
        </span>
      </div>
    </div>
  );
}
