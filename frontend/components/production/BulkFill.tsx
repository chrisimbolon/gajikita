"use client";
// =============================================================================
// === frontend/components/production/BulkFill.tsx ===
// G45-2b (28 Des 2026): Produksi → «Isi sekaligus»: a whole period of karyawan tidak tetap in a table or with SeeGaji's
// Excel template, one Pratinjau, Simpan, and the history with Urungkan. The rules: backend production_bulk.py.
// What is typed in the table is kept in this browser until it is saved (per user, company and month).
// =============================================================================
import BulkPreview from "@/components/production/BulkPreview";
import BulkTable from "@/components/production/BulkTable";
import HelpLink from "@/components/guide/HelpLink";
import { useAuth } from "@/context/AuthContext";
import { readErrors } from "@/lib/api/hr";
import { bulkApi, BulkChoices, BulkOptions, BulkResult, BulkSource, BulkUpload, refused } from "@/lib/api/productionBulk";
import { Draft, emptyRow, isEmpty, nextRow, otherMonth, shiftMonth, toBody } from "@/lib/bulkRows";
import { dateTimeWIB, dmy, todayISO } from "@/lib/format";
import { CheckCircle2, Download, Loader2, Upload } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };
const spin = { animation: "spin 1s linear infinite" };
type Busy = "" | "preview" | "save" | "errors" | "template" | "undo";

function keep(key: string, rows: Draft[]) {
  try {
    const mine = rows.filter((r) => !isEmpty(r));
    if (mine.length) localStorage.setItem(key, JSON.stringify(mine)); else localStorage.removeItem(key);
  } catch { /* private window: the table still works, it just isn't remembered */ }
}
function kept(key: string): Draft[] {
  try {
    const got = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(got) ? got.filter((r) => r && typeof r.key === "string").map((r) => ({ ...emptyRow(), ...r })) : [];
  } catch { return []; }
}

const monthName = (m: string) => new Intl.DateTimeFormat("id-ID", { month: "long", year: "numeric", timeZone: "UTC" })
  .format(new Date(`${m}-15T00:00:00Z`));

export default function BulkFill({ month, staff, onChanged, onMonth }: {
  month: string; staff: boolean; onChanged: () => void; onMonth: (month: string) => void;
}) {
  const { user, organization } = useAuth();
  const storeOf = (m: string) => `seegaji-isi-${organization?.id ?? ""}-${user?.id ?? ""}-${m}`;
  const store = storeOf(month);
  const [o, setO] = useState<BulkOptions | null>(null);
  const [uploads, setUploads] = useState<BulkUpload[]>([]);
  const [mode, setMode] = useState<"table" | "excel">("table");
  const [rows, setRowsRaw] = useState<Draft[]>(() => { const r = kept(store); return r.length ? r : [emptyRow()]; });
  const [src, setSrc] = useState<{ source: BulkSource; keys: string[] } | null>(null);       // what the preview is about
  const [res, setRes] = useState<BulkResult | null>(null);
  const [choices, setChoices] = useState<BulkChoices>({});
  const [busy, setBusy] = useState<Busy>("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ text: string; upload?: BulkUpload } | null>(null);
  const [move, setMove] = useState<string | null>(null);                                      // the month these dates belong to
  const input = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const [opts, ups] = await Promise.all([bulkApi.options(month), bulkApi.uploads()]);
      setO(opts); setUploads(ups);
    } catch (err) { setError(readErrors(err).summary); }
  }, [month]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { keep(store, rows); }, [store, rows]);

  // a message below a long table is brought into sight
  const said = useRef<HTMLDivElement>(null);
  useEffect(() => { if (error || done || move) said.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [error, done, move]);

  const forget = () => { setRes(null); setSrc(null); setChoices({}); };
  // a preview is about the rows as they were: typing makes it old
  const setRows = useCallback((f: (r: Draft[]) => Draft[]) => { setRowsRaw(f); setRes(null); setSrc(null); setChoices({}); setDone(null); setMove(null); }, []);

  const look = async (s: { source: BulkSource; keys: string[] }, c: BulkChoices, show = true) => {
    setBusy("preview"); setError(null); setDone(null);
    try {
      setRes(await bulkApi.preview(month, s.source, c)); setSrc(s); setChoices(c);
      if (show) setTimeout(() => preview.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 60);
    } catch (err) { setError(readErrors(err).summary); if (show) forget(); }
    finally { setBusy(""); }
  };
  const checkTable = () => {
    if (!o) return;
    const mine = rows.filter((r) => !isEmpty(r));
    const lost = mine.filter((r) => Object.keys(r.bad ?? {}).length || !r.jenis);
    if (!mine.length) { setError("Isi paling sedikit satu baris."); return; }
    if (lost.length) {
      setError(`Baris ${lost.slice(0, 8).map((r) => rows.indexOf(r) + 1).join(", ")}: ${lost.some((r) => !r.jenis && !r.bad?.jenis) ? "pilih jenisnya" : "pilih dari daftar untuk sel yang merah"}.`);
      return;
    }
    const by = otherMonth(o, mine);
    if (by) { setError(null); setMove(shiftMonth(month, by)); return; }
    look({ source: { rows: mine.map((r) => toBody(o, r)) }, keys: mine.map((r) => r.key) }, {});
  };
  // The dates are of another period (after the 25th the page opens on the next one): take the rows along to that month.
  const goMonth = (m: string) => {
    const mine = rows.filter((r) => !isEmpty(r));
    keep(storeOf(m), [...kept(storeOf(m)).filter((x) => !mine.some((r) => r.key === x.key)), ...mine]);
    keep(store, []);
    onMonth(m);
  };
  const checkFile = (file: File) => look({ source: { file }, keys: [] }, {});

  const save = async () => {
    if (!src || !res) return;
    setBusy("save"); setError(null);
    try {
      const r = await bulkApi.save(month, src.source, choices, res.checksum);
      if ("rows" in src.source) {                          // rows not saved (wrong, or without a choice) stay to be fixed
        const left = new Set(r.rows.filter((x) => !x.will_save && x.status !== "same").map((x) => src.keys[x.row - 1]));
        setRowsRaw((rs) => { const l = rs.filter((x) => left.has(x.key)); return l.length ? l : [nextRow()]; });
      }
      forget(); setDone({ text: r.message ?? "Tersimpan.", upload: r.upload });
      onChanged(); await load();
    } catch (err) {
      if (refused(err)) {                                  // something changed meanwhile: a fresh preview, and why
        const say = readErrors(err).summary;
        await look(src, choices, false);
        setError(say);
      } else setError(readErrors(err).summary);
    } finally { setBusy(""); }
  };
  const undo = async (u: BulkUpload) => {
    if (!window.confirm(`Urungkan ${u.rows} baris (${u.names.join(", ")})? Semuanya kembali seperti sebelum disimpan.`)) return;
    setBusy("undo"); setError(null); setDone(null);
    try { setDone({ text: (await bulkApi.undo(u.id)).message }); forget(); onChanged(); await load(); }
    catch (err) { setError(readErrors(err).summary); await load(); }
    finally { setBusy(""); }
  };
  const file = async (what: "template" | "errors") => {
    setBusy(what); setError(null);
    try { if (what === "template") await bulkApi.template(month); else if (src) await bulkApi.errorsFile(month, src.source); }
    catch { setError("File tidak bisa diunduh. Coba lagi."); }
    finally { setBusy(""); }
  };

  if (!o) return <div style={{ padding: 20, color: "var(--steel)" }}>{error ?? <Loader2 size={16} style={spin} />}</div>;
  const p = o.period;
  const today = todayISO();
  const max = p.end < today ? p.end : today;
  const errors: Record<string, string> = {};
  if (res && src && "rows" in src.source) for (const r of res.rows) if (r.message) errors[src.keys[r.row - 1]] = r.message;
  const nothing = o.jenis.length === 0 && o.components.length === 0;
  const count = rows.filter((r) => !isEmpty(r)).length;

  return (
    <div>
      {nothing ? (
        <div className="card">Belum ada tarif yang dicatat per hari. {staff ? "HR mengaturnya di Pengaturan payroll."
          : <>Atur di <Link href="/dashboard/payroll/pengaturan">Pengaturan payroll</Link> → Tarif per satuan.</>}</div>
      ) : p.locked ? null : (
        <div className="card" style={{ padding: 18 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 12 }}>
            <div style={{ display: "flex", gap: 6 }}>
              <button className={mode === "table" ? "btn-rust" : "btn-ghost"} onClick={() => { setMode("table"); forget(); setError(null); }}>Isi di tabel</button>
              <button className={mode === "excel" ? "btn-rust" : "btn-ghost"} onClick={() => { setMode("excel"); forget(); setError(null); }}>Upload Excel</button>
            </div>
            <HelpLink to="isi-sekaligus" />
          </div>

          {mode === "table" ? (
            <>
              <p style={{ ...small, fontSize: 13.5, margin: "0 0 10px" }}>
                Satu baris = satu pekerjaan satu orang pada satu tanggal, {dmy(p.start)} s/d {dmy(p.end)}
                {o.jenis.filter((j) => j.calendar && !j.counted).map((j) => `; ${j.label}: ${dmy(j.start ?? p.start)} s/d ${dmy(j.end ?? p.end)}`)}. Isian tersimpan di browser ini sampai Anda menekan Simpan.</p>
              <BulkTable o={o} rows={rows} setRows={setRows} max={max} errors={errors} />
              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 10 }}>
                <button className="btn-marigold" onClick={checkTable} disabled={busy !== "" || count === 0}>
                  {busy === "preview" && <Loader2 size={15} style={spin} />} Periksa {count || ""} baris</button>
              </div>
            </>
          ) : (
            <ol style={{ margin: 0, paddingLeft: 20, fontSize: 14, lineHeight: 2.1, listStyle: "decimal" }}>
              <li>Unduh templatenya: nama, jenis, rute dan kendaraan tinggal dipilih.{" "}
                <button className="btn-ghost tiny" onClick={() => file("template")} disabled={busy !== ""}>
                  {busy === "template" ? <Loader2 size={13} style={spin} /> : <Download size={13} style={{ verticalAlign: "-2px" }} />} Template {p.label}</button></li>
              <li>Isi sheet <b>Catatan harian</b>{o.jenis.some((j) => j.shared) && <>{staff ? " dan " : ", "}<b>Isi solar</b></>}{!staff && <> dan <b>Komponen gaji</b></>}. Yang tidak perlu boleh kosong.</li>
              <li>Unggah. SeeGaji menampilkan pratinjau dulu; belum ada yang tersimpan.{" "}
                <input ref={input} type="file" accept=".xlsx" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) checkFile(f); }} />
                <button className="btn-rust" style={{ padding: "5px 13px", fontSize: 13 }} onClick={() => input.current?.click()} disabled={busy !== ""}>
                  {busy === "preview" ? <Loader2 size={14} style={spin} /> : <Upload size={14} />} Pilih file Excel</button></li>
            </ol>
          )}
          {!staff && !p.run && <div style={{ ...small, marginTop: 8 }}>
            Payroll {p.label} belum dibuat: trip, jam dan solar sudah bisa diisi; Komponen gaji menunggu payrollnya.</div>}
        </div>
      )}

      <div ref={said} style={{ scrollMargin: 16 }}>
      {move && (
        <div role="alert" className="card" style={{ marginTop: 12, padding: "12px 16px", background: "var(--hazard-light)", fontSize: 14,
                                                   display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span>Semua tanggal di tabel {rows.some((r) => r.date && r.date < p.start) ? "sebelum" : "sesudah"} periode <b>{p.label}</b> ({dmy(p.start)} s/d {dmy(p.end)}).</span>
          <button className="btn-rust" style={{ padding: "6px 14px", fontSize: 13 }} onClick={() => goMonth(move)}>
            Pindah ke {monthName(move)}, isian ikut</button>
        </div>
      )}
      {error && <div role="alert" className="card" style={{ color: "var(--danger)", marginTop: 12, padding: "12px 16px" }}>{error}</div>}
      {done && (
        <div role="status" className="card" style={{ marginTop: 12, padding: "12px 16px", background: "var(--workshop-lt)", color: "var(--workshop)", fontWeight: 700,
                                    display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <CheckCircle2 size={16} /> {done.text}
          {done.upload?.can_undo && <button className="btn-ghost tiny" style={{ marginLeft: "auto" }} disabled={busy !== ""} onClick={() => undo(done.upload!)}>Urungkan</button>}
        </div>
      )}
      </div>
      <div ref={preview}>{res && src && (
        <BulkPreview res={res} choices={choices} busy={busy === "template" || busy === "undo" ? "save" : busy}
                     onChoose={(c) => look(src, c, false)} onSave={save} onErrors={() => file("errors")} />)}</div>

      {uploads.length > 0 && (
        <details className="card" style={{ marginTop: 14, padding: "14px 18px" }}>
          <summary style={{ cursor: "pointer", fontWeight: 700, fontSize: 14 }}>Riwayat Isi sekaligus ({uploads.length})</summary>
          {uploads.map((u) => (
            <div key={u.id} style={{ display: "flex", gap: 12, justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", borderTop: "1px solid var(--line)", padding: "9px 0", marginTop: 8, fontSize: 13.5 }}>
              <div><b>{u.rows} baris</b> · {u.names.join(", ")}
                <div style={small}>{dateTimeWIB(u.at)} · {u.by} · {u.source === "excel" ? u.file : "tabel"} · periode {dmy(u.start)} s/d {dmy(u.end)}</div></div>
              {u.undone ? <span style={small}>diurungkan</span>
                : u.can_undo ? <button className="btn-ghost tiny" disabled={busy !== ""} onClick={() => undo(u)}>Urungkan</button>
                : <span style={{ ...small, maxWidth: 320, textAlign: "right" }}>{u.why_not}</span>}
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
