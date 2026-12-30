"use client";
// =============================================================================
// /dashboard/payroll/run/item?id=... — manual items for everyone, in one table (G13 part 1, 15 Nov 2026).
// One row per employee, one column per item (Insentif BPJS Kesehatan, Kubikasi, Pinjaman / kasbon ...).
// Type or paste a column straight from Excel (a pasted list fills down, tabs fill right), tick "tiap bulan"
// for items that repeat (copied into next month's run), then "Simpan". Only the changed people are recalculated.
// G26-1 (3 Des 2026): a column with a "Tarif per satuan" (Pengaturan payroll) takes the quantity (84,8), not
// rupiah; SeeGaji multiplies and the slip shows "84,8 m3". Mirrors backend/apps/payroll/piece_rates.py.
// G47 (30 Des 2026): the columns in tabs (components/payroll/ItemTabs.tsx), one line per person, Karyawan always on
// the left and Bersih always on the right, "Hanya yang ada isinya", Enter / arrow keys down a column. Screen only.
// =============================================================================
import { fromProduksi, ItemTabs, rememberedTab, rememberTab, tabLabel, tabOf, TABS, type ItemTab } from "@/components/payroll/ItemTabs";
import { readErrors } from "@/lib/api/hr";
import { GridColumn, ItemGrid, payrollApi } from "@/lib/api/payroll";
import { rupiah } from "@/lib/format";
import { ArrowLeft, Loader2, Lock, Plus, Save, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";

const LOAN = "__loan_balance";                      // the "Sisa pinjaman" column (on the slip, not an item)

/** "35000.00" -> "35.000"; "" stays "". */
function show(v: string | null | undefined): string {
  if (v == null || v === "") return "";
  const n = Number(v);
  return Number.isFinite(n) && n !== 0 ? new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(n) : "";
}
/** what HR typed -> digits only ("Rp 35.000" -> "35000"); "" = empty. */
function clean(text: string): string {
  return text.replace(/[^\d]/g, "");
}
const key = (line: string, code: string) => `${line}|${code}`;

// G26-1: quantities ("84,8 m3" -> 84.8). The server checks again (piece_rates.parse_quantity), with the same rules.
const QTY = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2, useGrouping: false });
/** what HR typed or pasted -> only what a quantity can hold (the unit pasted after it is dropped) */
function cleanQty(text: string, unit: string): string {
  let t = text.trim();
  if (unit && t.toLowerCase().endsWith(unit.toLowerCase())) t = t.slice(0, -unit.length);
  return t.replace(/[^\d.,]/g, "");
}
/** "84,8" / "84.8" / "1.234,5" -> number; "" -> 0; "1.234" (a thousand or a decimal?) and anything else -> NaN */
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

export default function ItemGridPage() {
  const [id, setId] = useState<string | null>(null);
  const [data, setData] = useState<ItemGrid | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});          // key -> digits ("" = remove)
  const [extra, setExtra] = useState<GridColumn[]>([]);                     // columns added here, not saved yet
  const [recurring, setRecurring] = useState<Record<string, boolean>>({});  // code -> tiap bulan (changed)
  const [adding, setAdding] = useState(false);
  const [newLabel, setNewLabel] = useState("");
  const [newKind, setNewKind] = useState<"earning" | "deduction">("earning");
  const [showLoan, setShowLoan] = useState(false);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<ItemTab>("earning");                       // G47
  const [filledOnly, setFilledOnly] = useState(false);
  const [pasted, setPasted] = useState<string | null>(null);                // what a paste could not place
  const table = useRef<HTMLTableElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const load = useCallback(async (runId: string) => {
    try {
      const g = await payrollApi.itemGrid(runId);
      setData(g); setError(null);
      if (g.rows.some((r) => r.loan_balance != null)) setShowLoan(true);
    } catch (err) { setError(readErrors(err).summary); }
  }, []);

  useEffect(() => {
    const runId = new URLSearchParams(window.location.search).get("id");
    setId(runId); setTab(rememberedTab());
    if (runId) load(runId); else setError("Payroll tidak ditemukan.");
  }, [load]);

  const dirty = Object.keys(edits).length + Object.keys(recurring).length;
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const columns: GridColumn[] = useMemo(() => {
    const all = [...(data?.columns ?? []), ...extra.filter((c) => !(data?.columns ?? []).some((d) => d.code === c.code))];
    return [...all.filter((c) => c.kind === "earning"), ...all.filter((c) => c.kind === "deduction")];
  }, [data, extra]);
  const has = (t: ItemTab) => t !== "produksi" || columns.some(fromProduksi);                       // G47: the open tab
  const view: ItemTab = has(tab) ? tab : "earning";
  const pick = (t: ItemTab) => { setTab(t); rememberTab(t); setPasted(null); };
  const inTab = (c: GridColumn, t: ItemTab) => t === "all" || tabOf(c) === t;
  const shown = columns.filter((c) => inTab(c, view));
  const loanShown = showLoan && (view === "deduction" || view === "all");
  const codes = [...shown.map((c) => c.code), ...(loanShown ? [LOAN] : [])];
  const pieceOf: Record<string, GridColumn> = Object.fromEntries(columns.filter((c) => c.rate).map((c) => [c.code, c]));
  // G47: "Hanya yang ada isinya" looks at what is saved and what is being typed, so a row never leaves while HR empties it
  const filled = (r: ItemGrid["rows"][number]) =>
    codes.some((c) => key(r.line, c) in edits || Number((c === LOAN ? r.loan_balance : r.cells[c]) ?? 0) !== 0 || !!r.qty?.[c]);
  const rows = (data?.rows ?? []).filter((r) => (!q.trim() || r.employee.full_name.toLowerCase().includes(q.trim().toLowerCase())
                                             || r.employee.employee_no.toLowerCase().includes(q.trim().toLowerCase()))
                                             && (!filledOnly || filled(r)));
  const locked = !!data?.run.locked;

  const saved = (line: string, code: string): string => {
    const r = data?.rows.find((x) => x.line === line);
    if (!r) return "";
    if (pieceOf[code]) {                                                         // G26-1: the quantity
      const q = r.qty?.[code];
      return q == null ? "" : QTY.format(Number(q));
    }
    const v = code === LOAN ? r.loan_balance : r.cells[code];
    return v == null ? "" : clean(String(Math.round(Number(v))));
  };
  const value = (line: string, code: string) => key(line, code) in edits ? edits[key(line, code)] : saved(line, code).replace(/^0$/, "");
  const setCell = (line: string, code: string, digits: string) =>
    setEdits((cur) => {
      const n = { ...cur };
      if (digits === saved(line, code).replace(/^0$/, "")) delete n[key(line, code)]; else n[key(line, code)] = digits;
      return n;
    });

  /** A paste from Excel: lines fill down from this row, tabs fill right from this column. */
  const paste = (e: ClipboardEvent<HTMLInputElement>, rowIndex: number, colIndex: number) => {
    const text = e.clipboardData.getData("text");
    if (!/[\t\n]/.test(text.trim())) return;                // one value: normal paste
    e.preventDefault();
    const lines = text.replace(/\r/g, "").replace(/\n$/, "").split("\n");
    let wide = 0;                                            // G47: filled cells with no column in this tab
    lines.forEach((ln, i) => {
      const row = rows[rowIndex + i];
      if (!row) return;
      ln.split("\t").forEach((cell, j) => {
        const code = codes[colIndex + j];
        if (!code && cell.trim()) wide += 1;
        if (code && !row.multi.includes(code) && !fromProduksi(pieceOf[code]))                        // G26-2, G43-1a: read-only
          setCell(row.line, code, pieceOf[code] ? cleanQty(cell, pieceOf[code].unit ?? "") : clean(cell));
      });
    });
    const over = Math.max(0, lines.length - (rows.length - rowIndex));
    setPasted([                                              // G47: a paste never loses anything in silence
      rows.length < (data?.rows.length ?? 0) && lines.length > 1
        ? "Daftar sedang disaring: tempelan mengisi nama yang tampil saja, urut dari atas. Periksa namanya sebelum Simpan." : "",
      over ? `${over} baris tidak ditempel: nama yang tampil sudah habis.` : "",
      wide ? `${wide} isian tidak ditempel: kolomnya tidak ada di tab «${tabLabel(view)}».${view === "all" ? "" : " Menempel banyak kolom? Pakai tab «Semua»."}` : "",
    ].filter(Boolean).join(" ") || null);
  };

  /** G47: Enter / arrow down = the same column, next person; arrow up = the one before (as in Excel) */
  const move = (e: KeyboardEvent<HTMLInputElement>, rowIndex: number, code: string) => {
    const step = e.key === "Enter" || e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    for (let i = rowIndex + step; i >= 0 && i < rows.length; i += step) {              // over cells that cannot be typed
      const next = table.current?.querySelector<HTMLInputElement>(`input[data-cell="${i}|${code}"]`);
      if (next) { next.focus(); next.select(); return; }
    }
  };

  /** G26-1: a quantity cell's rupiah: what is typed x the rate, or what is saved */
  const pieceAmount = (r: { line: string; cells: Record<string, string> }, code: string): number => {
    const c = pieceOf[code];
    if (!(key(r.line, code) in edits)) return Number(r.cells[code] ?? 0);
    const n = qtyNumber(edits[key(r.line, code)]);
    return Number.isFinite(n) ? Math.round(n * Number(c.rate)) : 0;
  };
  const total = (code: string) => (data?.rows ?? []).reduce((s, r) =>
    s + (pieceOf[code] ? pieceAmount(r, code) : Number(value(r.line, code) || 0)), 0);
  const totalQty = (code: string) => (data?.rows ?? []).reduce((s, r) => {
    const n = qtyNumber(value(r.line, code));
    return s + (Number.isFinite(n) ? n : 0);
  }, 0);

  const tabs = TABS.filter(has).map((t) => {                                                        // G47
    const mine = columns.filter((c) => inTab(c, t));
    const known = new Set([...mine.map((c) => c.code), ...(t === "deduction" || t === "all" ? [LOAN] : [])]);
    const amount = t === "all" ? 0 : mine.reduce((s, c) => s + total(c.code), 0);
    return { key: t, label: tabLabel(t), columns: mine.length, amount: amount ? rupiah(amount) : "",
             dirty: t !== "all" && [...Object.keys(edits).map((k) => k.slice(k.indexOf("|") + 1)), ...Object.keys(recurring)].some((c) => known.has(c)) };
  });

  const addColumn = () => {
    const label = newLabel.trim();
    if (!label) return;
    const code = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "item";
    if (columns.some((c) => c.code === code)) { setError(`Kolom "${label}" sudah ada.`); return; }
    setExtra([...extra, { code, label, kind: newKind, standard: false, recurring: false, count: 0 }]);
    setNewLabel(""); setAdding(false); setError(null);
    if (view !== "all") pick(newKind);                                                                // G47: show it
  };

  const save = async () => {
    if (!id || !data) return;
    setBusy(true); setError(null); setDone(null); setPasted(null);
    try {
      const typed: [string, string][] = Object.entries(edits as Record<string, string>);
      const cells = typed.filter(([k]) => !k.endsWith(`|${LOAN}`))
        .map(([k, v]) => {
          const [line, code] = k.split("|");
          return pieceOf[code] ? { line, code, quantity: v || "0" } : { line, code, amount: v || "0" };   // G26-1
        });
      const loan_balance = typed.filter(([k]) => k.endsWith(`|${LOAN}`))
        .map(([k, v]) => ({ line: k.split("|")[0], value: v === "" ? null : v }));
      const cols = [
        ...extra.map((c) => ({ code: c.code, label: c.label, kind: c.kind, ...(c.code in recurring ? { recurring: recurring[c.code] } : {}) })),
        ...Object.entries(recurring).filter(([code]) => !extra.some((c) => c.code === code))
          .map(([code, r]) => ({ code, recurring: r })),
      ];
      const g = await payrollApi.saveItemGrid(id, { cells, columns: cols, loan_balance });
      setData(g); setEdits({}); setRecurring({});
      setExtra(extra.filter((c) => !g.columns.some((d) => d.code === c.code)));
      setDone(`Tersimpan: ${g.changed ?? 0} perubahan, ${g.recalculated ?? 0} karyawan dihitung ulang.`);
    } catch (err) {
      setError(readErrors(err).summary);
    } finally {
      setBusy(false);
    }
  };

  if (error && !data) return <div className="card" style={{ color: "var(--danger)" }}>{error}</div>;
  if (!data || !id) return <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /></div>;

  const isRecurring = (c: GridColumn) => (c.code in recurring ? recurring[c.code] : c.recurring);
  const head = (c: GridColumn) => (
    <th key={c.code} style={{ color: c.kind === "deduction" ? "var(--danger)" : undefined }}>
      <div>{c.label}</div>
      {c.rate ? (
        <div className="hint"
             title="Diisi jumlah, bukan rupiah. Tarif diubah di Pengaturan payroll.">
          {c.source === "bagi_hasil" ? "ongkos − solar" : <>{c.unit} × {rupiah(c.rate)}</>}
          {c.source === "produksi" && <div><Link href="/dashboard/produksi">dari Produksi</Link></div>}
        </div>
      ) : (
      <label className="hint" style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
             title="Item di kolom ini disalin ke payroll bulan depan">
        <input type="checkbox" disabled={locked} checked={isRecurring(c)}
               onChange={(e) => setRecurring({ ...recurring, [c.code]: e.target.checked })} /> tiap bulan
      </label>
      )}
    </th>
  );

  return (
    <div>
      <Link href={`/dashboard/payroll/run?id=${id}`} style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 6, marginBottom: 8 }}
            onClick={(e) => { if (dirty && !window.confirm("Ada perubahan yang belum disimpan. Tinggalkan halaman?")) e.preventDefault(); }}>
        <ArrowLeft size={14} /> {data.run.name}
      </Link>
      <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginBottom: 12 }}>
        <div>
          <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Item manual</h1>
          <p style={{ color: "var(--steel)", margin: 0, fontSize: 14, maxWidth: 780 }}>
            Insentif, kubikasi, pinjaman dan potongan lain untuk semua karyawan sekaligus. Ketik, atau tempel satu kolom
            langsung dari Excel. Kosongkan sel untuk menghapus. Centang <b>tiap bulan</b> untuk item yang berulang
            (disalin ke payroll bulan depan).
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <input className="input" placeholder="Cari nama" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 180 }} />
          {!locked && (
            <button className="btn-rust" disabled={busy || dirty === 0} onClick={save} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={15} />}
              {dirty ? `Simpan ${dirty} perubahan` : "Tidak ada perubahan"}
            </button>
          )}
        </div>
      </div>

      {locked && (
        <div style={{ background: "var(--workshop-lt)", color: "var(--workshop)", borderRadius: 8, padding: "10px 14px", fontSize: 13.5, marginBottom: 12 }}>
          <Lock size={14} style={{ verticalAlign: "-2px" }} /> Payroll ini sudah dikunci: hanya bisa dilihat.
        </div>
      )}
      {error && <div className="card" style={{ color: "var(--danger)", marginBottom: 12 }}>{error}</div>}
      {done && (
        <div className="card" style={{ padding: "10px 14px", marginBottom: 12, background: "var(--workshop-lt)", color: "var(--workshop)", fontWeight: 700, display: "flex", gap: 8 }}>
          {done}<button onClick={() => setDone(null)} aria-label="Tutup" style={{ marginLeft: "auto", background: "none", border: "none", color: "inherit" }}><X size={15} /></button>
        </div>
      )}

      {pasted && (
        <div role="status" className="card" style={{ padding: "10px 14px", marginBottom: 12, background: "var(--hazard-light)", color: "var(--hazard-dark)", fontSize: 13.5, display: "flex", gap: 8 }}>
          <span>{pasted}</span><button onClick={() => setPasted(null)} aria-label="Tutup" style={{ marginLeft: "auto", background: "none", border: "none", color: "inherit" }}><X size={15} /></button>
        </div>
      )}

      {/* G47: which columns, which people */}
      <ItemTabs tabs={tabs} current={view} onPick={pick} />
      <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap", marginBottom: 10, fontSize: 13.5 }}>
        <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <input type="checkbox" checked={filledOnly} onChange={(e) => setFilledOnly(e.target.checked)} /> Hanya yang ada isinya
        </label>
        {!locked && (view === "deduction" || view === "all") && (
          <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <input type="checkbox" checked={showLoan} onChange={(e) => setShowLoan(e.target.checked)} /> Tampilkan kolom <b>Sisa pinjaman</b> (dicetak di slip)
          </label>
        )}
        {rows.length < data.rows.length && <span style={{ color: "var(--steel)" }}>{rows.length} dari {data.rows.length} karyawan tampil</span>}
        {!locked && (
          <span style={{ marginLeft: "auto", display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            {adding ? (
              <>
                <input className="input" autoFocus placeholder="Nama kolom, mis. Bongkar semen" value={newLabel} onChange={(e) => setNewLabel(e.target.value)}
                       onKeyDown={(e) => { if (e.key === "Enter") addColumn(); }} style={{ width: 240 }} />
                <select className="input" value={newKind} aria-label="Jenis kolom" onChange={(e) => setNewKind(e.target.value as "earning" | "deduction")} style={{ width: 150 }}>
                  <option value="earning">Penghasilan</option>
                  <option value="deduction">Potongan</option>
                </select>
                <button className="btn-ghost" onClick={addColumn} disabled={!newLabel.trim()}>Tambah</button>
                <button className="btn-ghost" onClick={() => setAdding(false)}>Batal</button>
              </>
            ) : (
              <button className="btn-ghost" onClick={() => { setNewKind(view === "deduction" ? "deduction" : "earning"); setAdding(true); }}
                      style={{ display: "flex", alignItems: "center", gap: 6 }}><Plus size={15} /> Kolom</button>
            )}
          </span>
        )}
      </div>

      {/* G28-3c, G47: column names, Total, Karyawan and Bersih stay in view while scrolling (.item-grid in globals.css) */}
      <div className="card table-scroll item-grid" style={{ padding: 0 }}>
        <table className="data-table" ref={table}>
          <thead>
            <tr>
              <th className="who">Karyawan</th>
              {shown.map(head)}
              {loanShown && <th>Sisa pinjaman<div className="hint">di slip</div></th>}
              <th className="net">Bersih{!locked && <div className="hint">sesudah disimpan</div>}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, ri) => (
              <tr key={r.line}>
                <td className="who" title={`${r.employee.full_name} · ${r.employee.employee_no}`}>
                  <div><b>{r.employee.full_name}</b> <span className="mono">{r.employee.employee_no}</span></div>
                </td>
                {codes.map((code, ci) => {
                  const multi = r.multi.includes(code);
                  const changed = key(r.line, code) in edits;
                  const v = value(r.line, code);
                  const pc = pieceOf[code];
                  if (pc && fromProduksi(pc)) {                                           // G26-2, G43-1a: read-only
                    return (
                      <td key={code}
                          title={pc.source === "hari_kerja" ? "Dihitung dari catatan harian" : "Dicatat per hari di Produksi"}>
                        <div>{v ? `${v} ${pc.unit}` : "-"}</div>
                        {r.cells[code] && <div style={{ fontSize: 11.5, color: "var(--steel)" }}>{rupiah(r.cells[code])}</div>}
                      </td>
                    );
                  }
                  if (pc) {                                                                 // G26-1: a quantity cell
                    const n = qtyNumber(v);
                    const old = !changed && r.rate_used?.[code] && Number(r.rate_used[code]) !== Number(pc.rate);
                    const note = changed
                      ? (Number.isFinite(n) ? (n ? rupiah(Math.round(n * Number(pc.rate))) : "dihapus") : `bukan jumlah ${pc.unit}`)
                      : v ? rupiah(r.cells[code] ?? 0) + (old ? ` · tarif lama ${rupiah(r.rate_used![code])}` : "")
                        : r.cells[code] ? `${rupiah(r.cells[code])} tanpa ${pc.unit}` : "";
                    return (
                      <td key={code}>
                        {multi || locked ? (
                          <span style={{ color: multi ? "var(--steel)" : undefined }}>{v ? `${v} ${pc.unit}` : (show(r.cells[code]) || "-")}{multi ? " *" : ""}</span>
                        ) : (
                          <input className="input" inputMode="decimal" value={v} placeholder={pc.unit ?? ""}
                                 aria-label={`${r.employee.full_name} ${code} ${pc.unit}`}
                                 onChange={(e) => setCell(r.line, code, cleanQty(e.target.value, pc.unit ?? ""))}
                                 onPaste={(e) => paste(e, ri, ci)} onKeyDown={(e) => move(e, ri, code)} data-cell={`${ri}|${code}`}
                                 style={changed ? { background: "var(--hazard-light)", borderColor: "var(--hazard-dark)" } : undefined} />
                        )}
                        {note && !multi && (
                          <div style={{ fontSize: 11.5, marginTop: 2, color: changed && !Number.isFinite(n) ? "var(--danger)" : "var(--steel)" }}>{note}</div>
                        )}
                      </td>
                    );
                  }
                  return (
                    <td key={code}>
                      {multi || locked ? (
                        <span title={multi ? "Lebih dari satu item: ubah di rincian karyawan (klik barisnya di payroll)" : undefined}
                              style={{ color: multi ? "var(--steel)" : undefined }}>{show(v) || "-"}{multi ? " *" : ""}</span>
                      ) : (
                        <input className="input" inputMode="numeric" value={show(v)} aria-label={`${r.employee.full_name} ${code}`}
                               onChange={(e) => setCell(r.line, code, clean(e.target.value))}
                               onPaste={(e) => paste(e, ri, ci)} onKeyDown={(e) => move(e, ri, code)} data-cell={`${ri}|${code}`}
                               style={changed ? { background: "var(--hazard-light)", borderColor: "var(--hazard-dark)" } : undefined} />
                      )}
                    </td>
                  );
                })}
                <td className="net">{rupiah(r.net)}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr><td className="none" colSpan={codes.length + 2}>
                {filledOnly && !q.trim() ? `Belum ada isian di tab «${tabLabel(view)}».` : "Tidak ada karyawan yang cocok."}</td></tr>
            )}
          </tbody>
          <tfoot>
            <tr>
              <td className="who"><div><b>Total</b> <span>{data.rows.length} karyawan</span></div></td>
              {codes.map((code) => (
                <td key={code}>
                  {show(String(total(code))) || "-"}
                  {pieceOf[code] && totalQty(code) > 0 && (
                    <div style={{ fontSize: 11.5, fontWeight: 500, color: "var(--steel)" }}>{QTY.format(totalQty(code))} {pieceOf[code].unit}</div>
                  )}
                </td>
              ))}
              <td className="net">{rupiah(data.rows.reduce((s, r) => s + Number(r.net), 0))}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 8 }}>
        Sel kuning = belum disimpan; <b>Simpan</b> menyimpan semua tab sekaligus. Enter = karyawan berikutnya. Total selalu untuk semua karyawan. * = karyawan punya lebih dari satu item di kolom itu: ubah di rincian karyawan.
        Kolom baru muncul tetap setelah ada isinya dan disimpan. Kolom dengan tarif per satuan (Pengaturan payroll)
        diisi jumlahnya, mis. 84,8; rupiahnya dihitung SeeGaji dan jumlahnya tampil di slip.
      </div>
    </div>
  );
}
