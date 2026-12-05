"use client";
// =============================================================================
// Laporan (G27-1, 5 Des 2026). For a start one report: the Daftar gaji of a payroll on the screen, the same rows and
// columns as "Daftar gaji (Excel)" (backend daftar_gaji.report()). More reports are added to REPORTS later.
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { DaftarGaji, DgColumn, laporanApi } from "@/lib/api/laporan";
import { RunSummary, payrollApi, periodLabel } from "@/lib/api/payroll";
import { dmy } from "@/lib/format";
import { AlertTriangle, Download, FileSpreadsheet, Loader2, Wallet } from "lucide-react";
import Link from "next/link";
import { type CSSProperties, Fragment, useCallback, useEffect, useState } from "react";

const REPORTS = [{ key: "daftar-gaji", label: "Daftar gaji", hint: "Seperti buku gaji: Karyawan Tetap dan Tidak Tetap, per kolom." }];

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
  const a = dg.columns.filter((c) => c.group === "A").length + 1;          // + Total (A)
  const b = dg.columns.filter((c) => c.group === "B").length + 1;          // + Total (B)
  const inner = dg.columns.filter((c) => c.group !== "total" || c.key === "A" || c.key === "B");
  const outer = dg.columns.filter((c) => c.group === "total" && c.key !== "A" && c.key !== "B");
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
            <th colSpan={a} style={th}>PENGHASILAN (A)</th>
            <th colSpan={b} style={th}>PENGURANGAN (B)</th>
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
                <td colSpan={dg.columns.length} style={{ ...td, background: "#F4F6F8" }} />
              </tr>
              {s.rows.length === 0 && (
                <tr>
                  <td style={{ ...td, ...pinNo, background: "#FFFFFF" }} />
                  <td style={{ ...td, ...sticky, background: "#FFFFFF", fontStyle: "italic", color: "var(--steel)" }}>Tidak ada karyawan di bagian ini.</td>
                  <td colSpan={dg.columns.length} style={{ ...td, background: "#FFFFFF" }} />
                </tr>
              )}
              {s.rows.map((r) => (
                <tr key={r.employee.id}>
                  <td style={{ ...td, ...pinNo, background: "#FFFFFF" }}>{r.no}</td>
                  <td style={{ ...td, ...sticky, background: "#FFFFFF" }}>
                    <div style={{ fontWeight: 600 }}>{r.employee.full_name}{r.left ? <span style={{ color: "var(--steel)", fontWeight: 400 }}> ({r.left})</span> : null}</div>
                    <div style={{ fontSize: 11.5, color: "var(--steel)" }}>{r.employee.employee_no}{r.employee.position ? ` · ${r.employee.position}` : ""}</div>
                    {r.check && <div style={{ fontSize: 11.5, color: "var(--danger)" }}>Cek: A-B+C beda {num(r.check)} dari Penerimaan</div>}
                  </td>
                  {dg.columns.map((c) => cell(c, r.values[c.key], c.key === "net" ? "#FFF6F0" : "#FFFFFF"))}
                </tr>
              ))}
              <tr>
                <td style={{ ...td, ...pinNo, background: "#D9D9D9" }} />
                <td style={{ ...td, ...sticky, background: "#D9D9D9", fontWeight: 700 }}>Jumlah {s.short}</td>
                {dg.columns.map((c) => cell(c, s.subtotal[c.key], "#D9D9D9", true))}
              </tr>
            </Fragment>
          ))}
          <tr>
            <td style={{ ...td, ...pinNo, background: "#F8CBAD" }} />
            <td style={{ ...td, ...sticky, background: "#F8CBAD", fontWeight: 800, color: "var(--midnight)" }}>TOTAL Tetap + Tidak Tetap</td>
            {dg.columns.map((c) => cell(c, dg.total[c.key], "#F8CBAD", true))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

export default function LaporanPage() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [runId, setRunId] = useState<string>("");
  const [dg, setDg] = useState<DaftarGaji | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [sheetBusy, setSheetBusy] = useState(false);

  useEffect(() => {
    payrollApi.runs().then((list) => {
      const sorted = [...list].sort((x, y) => y.period_end.localeCompare(x.period_end));
      setRuns(sorted);
      const asked = new URLSearchParams(window.location.search).get("run");
      setRunId(asked && sorted.some((r) => r.id === asked) ? asked : sorted[0]?.id ?? "");
    }).catch((err) => setError(readErrors(err).summary));
  }, []);

  const load = useCallback(async (id: string) => {
    if (!id) return;
    setLoading(true); setError(null);
    try { setDg(await laporanApi.daftarGaji(id)); }
    catch (err) { setDg(null); setError(readErrors(err).summary); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(runId); }, [runId, load]);

  const choose = (id: string) => {
    setRunId(id);
    window.history.replaceState(null, "", `/dashboard/laporan?run=${id}`);
  };

  return (
    <div style={{ maxWidth: "100%" }}>
      <h1 style={{ fontSize: 30, fontWeight: 800, color: "var(--midnight)", margin: 0 }}>Laporan</h1>
      <p style={{ color: "var(--steel)", margin: "6px 0 16px", fontSize: 14.5 }}>
        Laporan dari payroll yang sudah dihitung. Angkanya sama dengan file Excel yang bisa diunduh.
      </p>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 14 }}>
        {REPORTS.map((r) => (
          <span key={r.key} className="btn-rust" style={{ padding: "8px 16px", borderRadius: 999, fontSize: 14 }} title={r.hint}>{r.label}</span>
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
            <select id="run" className="input" value={runId} onChange={(e) => choose(e.target.value)} style={{ minWidth: 280 }}>
              {(runs ?? []).map((r) => (
                <option key={r.id} value={r.id}>{r.name} · {periodLabel(r.period_start, r.period_end)}{r.status === "locked" ? " · terkunci" : " · draft"}</option>
              ))}
            </select>
            <button className="btn-ghost" disabled={!dg || sheetBusy} style={{ display: "flex", alignItems: "center", gap: 6 }}
                    onClick={async () => {
                      if (!dg) return;
                      setSheetBusy(true);
                      try { await payrollApi.daftarGaji(dg.run.id, `daftar-gaji-${dg.run.name.replace(/\s+/g, "-").toLowerCase()}.xlsx`); }
                      catch { setError("Daftar gaji gagal dibuat. Coba lagi."); }
                      finally { setSheetBusy(false); }
                    }}>
              {sheetBusy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Download size={15} />} Unduh Excel
            </button>
            {runId && (
              <Link href={`/dashboard/payroll/run?id=${runId}`} className="btn-ghost"
                    style={{ display: "flex", alignItems: "center", gap: 6, textDecoration: "none" }}><Wallet size={15} /> Buka payroll</Link>
            )}
          </div>

          {error && <div className="card" style={{ color: "var(--danger)", marginBottom: 12 }}>{error}</div>}
          {loading && !dg && <div style={{ color: "var(--steel)", padding: 20 }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>}

          {dg && (
            <>
              <div style={{ display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: 10, marginBottom: 10 }}>
                <div>
                  <div style={{ fontSize: 18, fontWeight: 800, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
                    <FileSpreadsheet size={18} /> Rekapan Gaji Karyawan {dg.run.organization}
                  </div>
                  <div style={{ fontSize: 14, marginTop: 2 }}>
                    <b>{dg.run.name}</b>{" "}
                    {dg.run.is_locked
                      ? <span style={{ color: "#2E7D4F", fontWeight: 700 }}>· terkunci</span>
                      : <span style={{ color: "var(--danger)", fontWeight: 700 }}>· DRAFT, belum dikunci</span>}
                  </div>
                </div>
                <div style={{ fontSize: 13.5, color: "var(--steel)", textAlign: "right" }}>
                  Periode {dmy(dg.run.period_start)} - {dmy(dg.run.period_end)}
                  {dg.run.pay_date ? <> · Tgl cair {dmy(dg.run.pay_date)}</> : null}
                </div>
              </div>
              {dg.sections.some((s) => s.rows.some((r) => r.check)) && (
                <div className="card" style={{ padding: "10px 14px", marginBottom: 10, color: "var(--danger)", display: "flex", gap: 8, fontSize: 14 }}>
                  <AlertTriangle size={16} /> Ada baris yang A - B + C tidak sama dengan Penerimaan. Lihat tanda &quot;Cek&quot; di bawah nama.
                </div>
              )}
              <div style={{ opacity: loading ? 0.5 : 1 }}><SheetTable dg={dg} /></div>
              <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 10 }}>{dg.note}</div>
            </>
          )}
        </>
      )}
    </div>
  );
}
