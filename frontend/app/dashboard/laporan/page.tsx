"use client";
// =============================================================================
// Laporan (G27-1, 5 Des 2026). Reports of one payroll on the screen, each with the same rows as its Excel:
//   Daftar gaji    (G27-1)  backend daftar_gaji.report()
//   BPJS & PPh 21  (G27-2)  backend bpjs_pph21.report(): what goes to BPJS Ketenagakerjaan and the tax office
// G45-4b: Daftar gaji in a view («tampilan») HR made with «Atur kolom» (components/laporan/ColumnEditor.tsx).
// ?run=<id> picks the payroll, ?report=bpjs-pph21 the report, ?view=<id> the view (else the last one in this browser). A new report = one entry in REPORTS + its table.
// =============================================================================
import ColumnEditor from "@/components/laporan/ColumnEditor";                          // G45-4b
import HelpLink from "@/components/guide/HelpLink";
import { readErrors } from "@/lib/api/hr";
import { BpColumn, BpGroup, BpjsPph21, DaftarGaji, DgColumn, ReportCatalog, STANDARD_VIEW, laporanApi } from "@/lib/api/laporan";
import { RunSummary, payrollApi, periodLabel } from "@/lib/api/payroll";
import { dmy } from "@/lib/format";
import { AlertTriangle, Download, FileSpreadsheet, Info, Landmark, Loader2, Settings2, ShieldCheck, Wallet } from "lucide-react";
import Link from "next/link";
import { type CSSProperties, Fragment, type ReactNode, useCallback, useEffect, useState } from "react";

type ReportKey = "daftar-gaji" | "bpjs-pph21";
const REPORTS: { key: ReportKey; label: string; hint: string }[] = [
  { key: "daftar-gaji", label: "Daftar gaji", hint: "Seperti buku gaji: Karyawan Tetap dan Tidak Tetap, per kolom." },
  { key: "bpjs-pph21", label: "BPJS & PPh 21", hint: "Iuran BPJS Ketenagakerjaan dan PPh 21 per karyawan: yang disetor untuk payroll ini." },
];
const isReport = (v: string | null): v is ReportKey => REPORTS.some((r) => r.key === v);
const pageUrl = (run: string, report: ReportKey, view: string | null) =>
  `/dashboard/laporan?run=${run}${report === "daftar-gaji" ? "" : `&report=${report}`}${view && view !== STANDARD_VIEW ? `&view=${view}` : ""}`;
const VIEW_KEY = "seegaji.laporan.view";                                  // the last view, kept per browser
const lastView = () => { try { return localStorage.getItem(VIEW_KEY); } catch { return null; } };
const keepView = (id: string) => { try { localStorage.setItem(VIEW_KEY, id); } catch { /* only not remembered */ } };
const rp = (v: string | null | undefined) =>
  `Rp ${new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(Number(v ?? 0) || 0)}`;

const num = (v: string | null | undefined) => {
  const n = Number(v ?? 0);
  if (!v || !Number.isFinite(n) || Math.abs(n) < 0.5) return "-";
  return new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(n);
};

// G27-1c: right + bottom borders on a "separate" table, so the pinned cells keep their lines while the rest scrolls under
const line = "1px solid var(--line)";
const th: CSSProperties = { padding: "8px 10px", fontSize: 11.5, fontWeight: 700, color: "var(--midnight)", background: "#DCE6F1",
                            borderRight: line, borderBottom: line, textAlign: "center", verticalAlign: "middle", whiteSpace: "normal",
                            minWidth: 96 };
const td: CSSProperties = { padding: "6px 10px", fontSize: 13, borderRight: line, borderBottom: line, textAlign: "right", whiteSpace: "nowrap" };
const NO_W = 48;                                                          // No. and Karyawan both stay in view (G27-1c)
const pinNo: CSSProperties = { position: "sticky", left: 0, zIndex: 1, minWidth: NO_W, width: NO_W, maxWidth: NO_W, textAlign: "center" };
const sticky: CSSProperties = { position: "sticky", left: NO_W, zIndex: 1, textAlign: "left", minWidth: 220, whiteSpace: "normal" };

function SheetTable({ dg }: { dg: DaftarGaji }) {
  const a = dg.columns.filter((c) => c.band === "A").length;               // Total (A) and (B) included, when shown
  const b = dg.columns.filter((c) => c.band === "B").length;
  const inner = dg.columns.filter((c) => c.band !== "closing");
  const outer = dg.columns.filter((c) => c.band === "closing");
  const own = new Set(dg.identity.map((c) => c.key));                      // has a column of its own: not under the name too
  const wide = dg.identity.length + dg.columns.length;                     // G45-4b
  const gap = (bg: string) => (dg.identity.length > 0 ? <td colSpan={dg.identity.length} style={{ ...td, background: bg }} /> : null);
  const cell = (c: DgColumn, v: string | null | undefined, bg: string, bold = false) => (
    <td key={c.key} style={{ ...td, background: bg, fontWeight: bold || c.key === "net" || c.key === "A" || c.key === "B" ? 700 : 400 }}>{num(v)}</td>
  );
  return (
    <div style={{ overflowX: "auto", border: "1px solid var(--line)", borderRadius: 10, background: "#FFFFFF" }}>
      <table style={{ borderCollapse: "separate", borderSpacing: 0, width: "max-content", minWidth: "100%" }}>
        <thead>
          <tr>
            <th rowSpan={2} style={{ ...th, ...pinNo, zIndex: 2 }}>No.</th>
            <th rowSpan={2} style={{ ...th, ...sticky, background: "#DCE6F1", zIndex: 2 }}>Karyawan</th>
            {dg.identity.map((c) => <th key={c.key} rowSpan={2} style={th}>{c.title}</th>)}
            {a > 0 && <th colSpan={a} style={th}>PENGHASILAN (A)</th>}
            {b > 0 && <th colSpan={b} style={th}>PENGURANGAN (B)</th>}
            {outer.map((c) => <th key={c.key} rowSpan={2} style={{ ...th, background: c.key === "net" ? "#F8CBAD" : "#DCE6F1" }}>{c.title}</th>)}
          </tr>
          <tr>{inner.map((c) => <th key={c.key} style={th}>{c.title}</th>)}</tr>
        </thead>
        <tbody>
          {dg.sections.map((s) => (
            <Fragment key={s.key}>
              <tr>
                <td style={{ ...td, ...pinNo, background: "#F4F6F8" }} />
                <td style={{ ...td, ...sticky, fontWeight: 800, color: "var(--midnight)", background: "#F4F6F8", fontSize: 14 }}>{s.title}</td>
                <td colSpan={wide} style={{ ...td, background: "#F4F6F8" }} />
              </tr>
              {s.rows.length === 0 && (
                <tr>
                  <td style={{ ...td, ...pinNo, background: "#FFFFFF" }} />
                  <td style={{ ...td, ...sticky, background: "#FFFFFF", fontStyle: "italic", color: "var(--steel)" }}>Tidak ada karyawan di bagian ini.</td>
                  <td colSpan={wide} style={{ ...td, background: "#FFFFFF" }} />
                </tr>
              )}
              {s.rows.map((r) => (
                <tr key={r.employee.id}>
                  <td style={{ ...td, ...pinNo, background: "#FFFFFF" }}>{r.no}</td>
                  <td style={{ ...td, ...sticky, background: "#FFFFFF" }}>
                    <div style={{ fontWeight: 600 }}>{r.employee.full_name}{r.left ? <span style={{ color: "var(--steel)", fontWeight: 400 }}> ({r.left})</span> : null}</div>
                    <div style={{ fontSize: 11.5, color: "var(--steel)" }}>
                      {[!own.has("employee_no") && r.employee.employee_no, !own.has("position") && r.employee.position].filter(Boolean).join(" · ")}</div>
                    {r.check && <div style={{ fontSize: 11.5, color: "var(--danger)" }}>Cek: A-B+C beda {num(r.check)} dari Penerimaan</div>}
                  </td>
                  {dg.identity.map((c) => <td key={c.key} style={{ ...td, background: "#F7FAFC", textAlign: "left" }}>{r.identity[c.key] || "-"}</td>)}
                  {dg.columns.map((c) => cell(c, r.values[c.key], c.key === "net" ? "#FFF6F0" : "#FFFFFF"))}
                </tr>
              ))}
              <tr>
                <td style={{ ...td, ...pinNo, background: "#D9D9D9" }} />
                <td style={{ ...td, ...sticky, background: "#D9D9D9", fontWeight: 700 }}>Jumlah {s.short}</td>
                {gap("#D9D9D9")}
                {dg.columns.map((c) => cell(c, s.subtotal[c.key], "#D9D9D9", true))}
              </tr>
            </Fragment>
          ))}
          <tr>
            <td style={{ ...td, ...pinNo, background: "#F8CBAD" }} />
            <td style={{ ...td, ...sticky, background: "#F8CBAD", fontWeight: 800, color: "var(--midnight)" }}>TOTAL Tetap + Tidak Tetap</td>
            {gap("#F8CBAD")}
            {dg.columns.map((c) => cell(c, dg.total[c.key], "#F8CBAD", true))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}


// ── G27-2: BPJS & PPh 21 ─────────────────────────────────────────────────────────────────────────────────────────
function BpTable({ bp }: { bp: BpjsPph21 }) {
  const spans: { group: BpGroup; cols: BpColumn[] }[] = [];
  for (const c of bp.columns) {
    const last = spans[spans.length - 1];
    if (last && last.group === c.group) last.cols.push(c);
    else spans.push({ group: c.group, cols: [c] });
  }
  const strong = (c: BpColumn) => c.group === "tk_total" || c.group === "pph_total";
  const cell = (c: BpColumn, v: string | null | undefined, bg: string, bold = false) => (
    <td key={c.key} style={{ ...td, background: bg, fontWeight: bold || strong(c) ? 700 : 400 }}>{num(v)}</td>
  );
  return (
    <div style={{ overflowX: "auto", border: "1px solid var(--line)", borderRadius: 10, background: "#FFFFFF" }}>
      <table style={{ borderCollapse: "separate", borderSpacing: 0, width: "max-content", minWidth: "100%" }}>
        <thead>
          <tr>
            <th rowSpan={2} style={{ ...th, ...pinNo, zIndex: 2 }}>No.</th>
            <th rowSpan={2} style={{ ...th, ...sticky, background: "#DCE6F1", zIndex: 2 }}>Karyawan</th>
            {spans.map((s) => bp.groups[s.group]
              ? <th key={s.group} colSpan={s.cols.length} style={th}>{bp.groups[s.group]}</th>
              : s.cols.map((c) => (
                  <th key={c.key} rowSpan={2} style={{ ...th, background: strong(c) ? "#F8CBAD" : "#DCE6F1" }}>{c.title}</th>
                )))}
          </tr>
          <tr>{spans.filter((s) => bp.groups[s.group]).flatMap((s) => s.cols.map((c) => <th key={c.key} style={th}>{c.title}</th>))}</tr>
        </thead>
        <tbody>
          {bp.rows.length === 0 && (
            <tr><td colSpan={2 + bp.columns.length} style={{ ...td, textAlign: "left", fontStyle: "italic", color: "var(--steel)" }}>
              Belum ada karyawan di payroll ini.</td></tr>
          )}
          {bp.rows.map((r) => (
            <tr key={r.employee.id}>
              <td style={{ ...td, ...pinNo, background: "#FFFFFF" }}>{r.no}</td>
              <td style={{ ...td, ...sticky, background: "#FFFFFF" }}>
                <div style={{ fontWeight: 600 }}>{r.employee.full_name}</div>
                <div style={{ fontSize: 11.5, color: "var(--steel)" }}>
                  {r.employee.employee_no} · PTKP {r.ptkp} (TER {r.ter}){r.pph21_how ? ` · PPh ${r.pph21_how}` : ""}
                </div>
                {!r.bpjs_tk && <div style={{ fontSize: 11.5, color: "var(--danger)" }}>Belum terdaftar BPJS Ketenagakerjaan</div>}
              </td>
              {bp.columns.map((c) => cell(c, r.values[c.key], strong(c) ? "#FFF6F0" : "#FFFFFF"))}
            </tr>
          ))}
          <tr>
            <td style={{ ...td, ...pinNo, background: "#F8CBAD" }} />
            <td style={{ ...td, ...sticky, background: "#F8CBAD", fontWeight: 800, color: "var(--midnight)" }}>TOTAL</td>
            {bp.columns.map((c) => cell(c, bp.total[c.key], "#F8CBAD", true))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function Stat({ icon, title, value, sub }: { icon: ReactNode; title: string; value: string; sub: ReactNode }) {
  return (
    <div className="card" style={{ padding: "14px 16px", flex: "1 1 260px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13.5, color: "var(--steel)", fontWeight: 600 }}>{icon} {title}</div>
      <div style={{ fontSize: 24, fontWeight: 800, color: "var(--midnight)", margin: "4px 0 2px" }}>{value}</div>
      <div style={{ fontSize: 12.5, color: "var(--steel)" }}>{sub}</div>
    </div>
  );
}

function BpView({ bp, loading }: { bp: BpjsPph21; loading: boolean }) {
  const s = bp.summary;
  return (
    <>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
        <Stat icon={<ShieldCheck size={16} />} title="Setor ke BPJS Ketenagakerjaan" value={rp(s.tk_total)}
              sub={<>dari gaji {rp(s.tk_from_pay)} + dibayar perusahaan {rp(s.tk_company)}</>} />
        <Stat icon={<Landmark size={16} />} title={`Setor PPh 21 · masa ${bp.masa}`} value={rp(s.pph_total)}
              sub={bp.pph21_enabled ? <>masa pajak {bp.masa}{bp.masa_frozen ? " (terkunci bersama payroll)" : ""}</>
                                    : <span style={{ color: "var(--danger)" }}>PPh 21 belum dihitung di slip (Payroll → Pengaturan → PPh 21)</span>} />
      </div>
      {bp.not_enrolled > 0 && (
        <div className="card" style={{ padding: "10px 14px", marginBottom: 10, color: "var(--danger)", display: "flex", gap: 8, fontSize: 14 }}>
          <AlertTriangle size={16} /> {bp.not_enrolled} karyawan belum terdaftar BPJS Ketenagakerjaan (tidak ada iuran). Cek di data karyawan.
        </div>
      )}
      {bp.missing_wage > 0 && (
        <div className="card" style={{ padding: "10px 14px", marginBottom: 10, color: "var(--steel)", display: "flex", gap: 8, fontSize: 14 }}>
          <Info size={16} />
          {bp.run.is_locked
            ? <>Upah BPJS tidak tersimpan di slip payroll ini (dihitung sebelum laporan ini ada). Iurannya tetap seperti saat dikunci.</>
            : <>Upah BPJS belum tersimpan di {bp.missing_wage} slip. Klik &quot;Hitung ulang&quot; di payroll ini untuk mengisinya.</>}
        </div>
      )}
      <div style={{ opacity: loading ? 0.5 : 1 }}><BpTable bp={bp} /></div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 10 }}>{bp.note}</div>
    </>
  );
}

function RunHead({ run, title }: { run: DaftarGaji["run"]; title: string }) {
  return (
    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: 10, marginBottom: 10 }}>
      <div>
        <div style={{ fontSize: 18, fontWeight: 800, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
          <FileSpreadsheet size={18} /> {title} {run.organization}
        </div>
        <div style={{ fontSize: 14, marginTop: 2 }}>
          <b>{run.name}</b>{" "}
          {run.is_locked
            ? <span style={{ color: "#2E7D4F", fontWeight: 700 }}>· terkunci</span>
            : <span style={{ color: "var(--danger)", fontWeight: 700 }}>· DRAFT, belum dikunci</span>}
        </div>
      </div>
      <div style={{ fontSize: 13.5, color: "var(--steel)", textAlign: "right" }}>
        Periode {dmy(run.period_start)} - {dmy(run.period_end)}
        {run.pay_date ? <> · Tgl cair {dmy(run.pay_date)}</> : null}
      </div>
    </div>
  );
}

export default function LaporanPage() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [runId, setRunId] = useState<string>("");
  const [report, setReport] = useState<ReportKey>("daftar-gaji");
  const [dg, setDg] = useState<DaftarGaji | null>(null);
  const [bp, setBp] = useState<BpjsPph21 | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [sheetBusy, setSheetBusy] = useState(false);
  // G45-4b
  const [catalog, setCatalog] = useState<ReportCatalog | null>(null);
  const [view, setView] = useState<string | null>(null);                   // null = not known yet
  const [editing, setEditing] = useState<"no" | "this" | "new">("no");
  const [said, setSaid] = useState<string | null>(null);
  const [fine, setFine] = useState<string>("");                            // «Biarkan»: this view, this payroll

  useEffect(() => {
    payrollApi.runs().then((list) => {
      const sorted = [...list].sort((x, y) => y.period_end.localeCompare(x.period_end));
      const q = new URLSearchParams(window.location.search);
      const asked = q.get("run"), rep = q.get("report");
      setRuns(sorted);
      if (isReport(rep)) setReport(rep);
      setRunId(asked && sorted.some((r) => r.id === asked) ? asked : sorted[0]?.id ?? "");
    }).catch((err) => setError(readErrors(err).summary));
  }, []);

  useEffect(() => {                                                          // the views, and the items of this payroll
    if (!runId || report !== "daftar-gaji") return;
    let live = true;
    laporanApi.views(runId).then((c) => {
      if (!live) return;
      setCatalog(c);
      setView((now) => {
        const asked = now ?? new URLSearchParams(window.location.search).get("view") ?? lastView();
        return c.views.some((v) => v.id === asked) ? asked : STANDARD_VIEW;
      });
    }).catch(() => { if (live) setView(STANDARD_VIEW); });                   // the standard sheet always works
    return () => { live = false; };
  }, [runId, report]);

  const load = useCallback(async (id: string, rep: ReportKey, look: string | null) => {
    if (!id || (rep === "daftar-gaji" && look === null)) return;
    setLoading(true); setError(null);
    try {
      if (rep === "bpjs-pph21") setBp(await laporanApi.bpjsPph21(id));
      else setDg(await laporanApi.daftarGaji(id, look ?? STANDARD_VIEW));
    }
    catch (err) { setError(readErrors(err).summary); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(runId, report, view); }, [runId, report, view, load]);

  const go = (id: string, rep: ReportKey) => {
    if (editing !== "no" && !window.confirm("Atur kolom masih terbuka. Tutup tanpa menyimpan?")) return;
    setRunId(id); setReport(rep); setEditing("no"); setSaid(null);
    window.history.replaceState(null, "", pageUrl(id, rep, view));
  };
  const look = (id: string) => {                                            // G45-4b
    setView(id); keepView(id); setEditing("no"); setSaid(null);
    window.history.replaceState(null, "", pageUrl(runId, report, id));
  };
  const current = catalog?.views.find((v) => v.id === view) ?? null;
  const showHidden = async () => {                                          // «Tampilkan kolomnya»: into the saved view, before the totals
    if (!current || !dg) return;
    const total = (k: string) => k === "A" || k === "B";
    const columns = [...current.columns.filter((c) => !total(c.key)), ...dg.hidden.map((h) => ({ key: h.key })), ...current.columns.filter((c) => total(c.key))];
    setLoading(true);
    try { const c = await laporanApi.saveView({ id: current.id, name: current.name, columns }, runId); setCatalog(c); await load(runId, report, view); }
    catch (err) { setError(readErrors(err).summary); setLoading(false); }
  };

  // only what belongs to the chosen payroll is shown (never last payroll's numbers under this payroll's name)
  const dgShown = report === "daftar-gaji" && dg && dg.run.id === runId && dg.view.id === view ? dg : null;
  const bpShown = report === "bpjs-pph21" && bp && bp.run.id === runId ? bp : null;
  const shownRun = dgShown?.run ?? bpShown?.run ?? null;

  const download = async () => {
    if (!shownRun) return;
    const slug = shownRun.name.replace(/\s+/g, "-").toLowerCase();
    setSheetBusy(true);
    try {
      if (report === "bpjs-pph21") await laporanApi.bpjsPph21Excel(shownRun.id, `bpjs-pph21-${slug}.xlsx`);
      else await laporanApi.daftarGajiExcel(shownRun.id, view ?? STANDARD_VIEW,
        `daftar-gaji-${slug}${current ? `-${current.name.replace(/[^A-Za-z0-9]+/g, "-").toLowerCase()}` : ""}.xlsx`);
    }
    catch { setError("File Excel gagal dibuat. Coba lagi."); }
    finally { setSheetBusy(false); }
  };

  return (
    <div style={{ maxWidth: "100%" }}>
      <h1 style={{ fontSize: 30, fontWeight: 800, color: "var(--midnight)", margin: 0 }}>Laporan</h1>
      <p style={{ color: "var(--steel)", margin: "6px 0 16px", fontSize: 14.5 }}>
        Laporan dari payroll yang sudah dihitung. Angkanya sama dengan file Excel yang bisa diunduh.
      </p>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 14 }} role="tablist">
        {REPORTS.map((r) => (
          <button key={r.key} type="button" role="tab" aria-selected={report === r.key} title={r.hint}
                  className={report === r.key ? "btn-rust" : "btn-ghost"} onClick={() => go(runId, r.key)}
                  style={{ padding: "8px 16px", borderRadius: 999, fontSize: 14 }}>{r.label}</button>
        ))}
      </div>

      {runs !== null && runs.length === 0 ? (
        <div className="card" style={{ padding: 20 }}>
          Belum ada payroll. Buat dulu di menu <Link href="/dashboard/payroll">Payroll</Link>, lalu laporannya muncul di sini.
        </div>
      ) : (
        <>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, marginBottom: 14 }}>
            <label style={{ fontSize: 13.5, fontWeight: 600 }} htmlFor="run">Payroll</label>
            <select id="run" className="input" value={runId} onChange={(e) => go(e.target.value, report)} style={{ minWidth: 280 }}>
              {(runs ?? []).map((r) => (
                <option key={r.id} value={r.id}>{r.name} · {periodLabel(r.period_start, r.period_end)}{r.status === "locked" ? " · terkunci" : " · draft"}</option>
              ))}
            </select>
            <button className="btn-ghost" disabled={!shownRun || sheetBusy} style={{ display: "flex", alignItems: "center", gap: 6 }}
                    onClick={download}>
              {sheetBusy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Download size={15} />} Unduh Excel
            </button>
            {runId && (
              <Link href={`/dashboard/payroll/run?id=${runId}`} className="btn-ghost"
                    style={{ display: "flex", alignItems: "center", gap: 6, textDecoration: "none" }}><Wallet size={15} /> Buka payroll</Link>
            )}
          </div>

          {report === "daftar-gaji" && catalog && (                                                    /* G45-4b */
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginBottom: 14 }}>
              <span style={{ fontSize: 13.5, fontWeight: 600 }}>Tampilan</span>
              {[{ id: STANDARD_VIEW, name: "Standar SeeGaji" }, ...catalog.views].map((v) => (
                <button key={v.id} type="button" className={v.id === view ? "btn-rust" : "btn-ghost"} aria-pressed={v.id === view} disabled={editing !== "no"}
                        onClick={() => look(v.id)} style={{ padding: "6px 14px", borderRadius: 999, fontSize: 13.5 }}>{v.name}</button>
              ))}
              {editing === "no" && (
                <>
                  <button type="button" className="btn-ghost" onClick={() => { setEditing(current ? "this" : "new"); setSaid(null); }}
                          style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "6px 14px", fontSize: 13.5 }}><Settings2 size={14} /> Atur kolom</button>
                  {current && <button type="button" className="btn-ghost" onClick={() => { setEditing("new"); setSaid(null); }}
                                      style={{ padding: "6px 14px", fontSize: 13.5 }}>+ Tampilan baru</button>}
                </>
              )}
              <HelpLink to="kolom-laporan" />
            </div>
          )}
          {said && <div role="status" style={{ background: "var(--workshop-lt)", color: "var(--workshop)", borderRadius: 10, padding: "9px 14px", fontWeight: 700,
                                               fontSize: 13.5, marginBottom: 12 }}>{said}</div>}
          {error && <div className="card" style={{ color: "var(--danger)", marginBottom: 12 }}>{error}</div>}
          {report === "daftar-gaji" && catalog && editing !== "no" && (
            <ColumnEditor key={`${editing}-${view}`} catalog={catalog} view={editing === "this" ? current : null} onClose={() => setEditing("no")}
                          onDeleted={(c) => { setCatalog(c); look(STANDARD_VIEW); setSaid("Tampilan dihapus."); }}
                          onSaved={(c) => { const same = c.saved === view; setCatalog(c); look(c.saved); setSaid(c.message); if (same) load(runId, report, c.saved); }} />
          )}
          {loading && !shownRun && <div style={{ color: "var(--steel)", padding: 20 }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>}

          {dgShown && editing === "no" && (
            <>
              <RunHead run={dgShown.run} title="Rekapan Gaji Karyawan" />
              {dgShown.sections.some((s) => s.rows.some((r) => r.check)) && (
                <div className="card" style={{ padding: "10px 14px", marginBottom: 10, color: "var(--danger)", display: "flex", gap: 8, fontSize: 14 }}>
                  <AlertTriangle size={16} /> Ada baris yang A - B + C tidak sama dengan Penerimaan. Lihat tanda &quot;Cek&quot; di bawah nama.
                </div>
              )}
              {dgShown.hidden.length > 0 && fine !== `${runId}-${view}` && (                             /* G45-4b */
                <div style={{ background: "var(--hazard-light)", border: "1px solid #E9A83A", borderRadius: 12, padding: "12px 16px", marginBottom: 10, fontSize: 14,
                              display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
                  <div style={{ flex: "1 1 340px" }}>
                    <b><AlertTriangle size={15} style={{ verticalAlign: "-2px", color: "var(--hazard-dark)" }} /> Kolom yang tidak ditampilkan, tetapi ada isinya:{" "}
                      {dgShown.hidden.map((h) => `${h.title} ${rp(h.amount)} (${h.people} karyawan)`).join(", ")}.</b>
                    <div style={{ marginTop: 2 }}>Penerimaan tetap benar, tetapi kolom yang terlihat tidak pas dijumlah.</div>
                  </div>
                  <button type="button" className="btn-rust" disabled={loading} onClick={showHidden} style={{ padding: "7px 14px", fontSize: 13.5 }}>Tampilkan kolomnya</button>
                  <button type="button" className="btn-ghost" onClick={() => setFine(`${runId}-${view}`)} style={{ padding: "7px 14px", fontSize: 13.5 }}>Biarkan</button>
                </div>
              )}
              <div style={{ opacity: loading ? 0.5 : 1 }}><SheetTable dg={dgShown} /></div>
              <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 10 }}>{dgShown.note}</div>
            </>
          )}

          {bpShown && (
            <>
              <RunHead run={bpShown.run} title="BPJS Ketenagakerjaan & PPh 21 ·" />
              <BpView bp={bpShown} loading={loading} />
            </>
          )}
        </>
      )}
    </div>
  );
}
