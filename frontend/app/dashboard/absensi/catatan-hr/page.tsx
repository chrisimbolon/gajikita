"use client";
// =============================================================================
// /dashboard/absensi/catatan-hr — Catatan HR, SeeGaji's own template (G28-4, 8 Des 2026).
// 1. Download the template (dropdowns: No. Karyawan, Apa yang terjadi, Lembur).  2. Fill one row per exception.
// 3. Upload: the preview shows every row's rupiah before → after, per person, and the rows that can't be saved
// (with the same words as the day panel). Nothing is saved until "Simpan".  The same file can be uploaded again
// after a fix: a row replaces the day's previous answer.
// =============================================================================
import { signedRupiah } from "@/lib/api/dayResolve";
import { readErrors } from "@/lib/api/hr";
import { HrNoteRow, HrNotesResult, hrNotesApi } from "@/lib/api/hrNotes";
import { ArrowRight, CheckCircle2, ChevronDown, ChevronRight, Download, Loader2, Upload } from "lucide-react";
import HelpLink from "@/components/guide/HelpLink";                                    // G30-3
import Link from "next/link";
import { useRef, useState } from "react";
import { useAuth } from "@/context/AuthContext";
import { isStaff } from "@/lib/staff";                                                        // G38-2

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const day = (iso: string | null) => {
  if (!iso) return "-";
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
};
const spin = { animation: "spin 1s linear infinite" };
const red = (v: string) => (Number(v) < 0 ? "var(--danger)" : "inherit");

function Money({ before, after }: { before?: string; after?: string }) {
  if (before === undefined || after === undefined) return null;         // G38-2: a Staf HR's answer has no rupiah
  return (
    <span style={{ whiteSpace: "nowrap" }}>
      {signedRupiah(before)} <ArrowRight size={12} style={{ verticalAlign: "-1px" }} />{" "}
      <b style={{ color: red(after) }}>{signedRupiah(after)}</b>
    </span>
  );
}

function PersonRows({ rows }: { rows: HrNoteRow[] }) {
  const staff = isStaff(useAuth().orgRole);                                                 // G38-2
  return (
    <table className="data-table" style={{ marginTop: 6 }}>
      <thead>
        <tr><th>Baris</th><th>Tanggal</th><th>Apa yang terjadi</th><th>Alasan</th>{!staff && <th>Rupiah hari itu</th>}<th>Akibatnya</th></tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.row}>
            <td className="mono" style={{ fontSize: 12.5 }}>{r.row}</td>
            <td style={{ whiteSpace: "nowrap", fontSize: 13.5 }}>{day(r.date)}</td>
            <td style={{ fontSize: 13.5 }}>{r.what}</td>
            <td style={{ fontSize: 13.5 }}>{r.reason}</td>
            {!staff && <td style={{ fontSize: 13.5 }}><Money before={r.before ?? "0"} after={r.after ?? "0"} /></td>}
            <td style={{ fontSize: 12.5, color: "var(--steel)" }}>{(r.consequences ?? []).join(" ")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function CatatanHrPage() {
  const staff = isStaff(useAuth().orgRole);                                                 // G38-2
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<HrNotesResult | null>(null);
  const [savedResult, setSavedResult] = useState<HrNotesResult | null>(null);
  const [busy, setBusy] = useState<"" | "template" | "preview" | "save">("");
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const input = useRef<HTMLInputElement>(null);

  const template = async () => {
    setBusy("template"); setError(null);
    try { await hrNotesApi.downloadTemplate(); } catch (err) { setError(readErrors(err).summary); } finally { setBusy(""); }
  };

  const preview = async (f: File) => {
    setFile(f); setResult(null); setSavedResult(null); setError(null); setOpen(new Set()); setBusy("preview");
    try { setResult(await hrNotesApi.upload(f, false)); } catch (err) { setError(readErrors(err).summary); } finally { setBusy(""); }
  };

  const save = async () => {
    if (!file || !result) return;
    setBusy("save"); setError(null);
    try {
      setSavedResult(await hrNotesApi.upload(file, true, result.checksum));
      setResult(null); setFile(null);
      if (input.current) input.current.value = "";
    } catch (err) { setError(readErrors(err).summary); } finally { setBusy(""); }
  };

  const toggle = (no: string) => setOpen((s) => { const n = new Set(s); if (n.has(no)) n.delete(no); else n.add(no); return n; });
  const refused = result?.rows.filter((r) => !r.ok) ?? [];

  return (
    <div>
      <div style={{ marginBottom: 14 }}>
        <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Catatan HR<HelpLink to="catatan-hr" /></h1>
        <p style={{ color: "var(--steel)", margin: 0, fontSize: 14, maxWidth: 780 }}>
          Hari-hari yang punya alasan (tugas luar, cuti, izin, sakit, lupa finger, terlambat karena tugas) sekaligus dari
          satu file, bukan satu per satu. Hari yang biasa tidak perlu ditulis.{" "}
          <Link href="/dashboard/absensi/tinjau" style={{ color: "var(--rust)" }}>← Siap gajian?</Link>
        </p>
      </div>

      <div className="card" style={{ padding: 18, marginBottom: 14 }}>
        <ol style={{ margin: 0, paddingLeft: 20, fontSize: 14, lineHeight: 1.8 }}>
          <li>
            Unduh templatenya.{" "}
            <button className="btn-ghost" onClick={template} disabled={busy === "template"} style={{ padding: "4px 10px", fontSize: 13 }}>
              {busy === "template" ? <Loader2 size={14} style={spin} /> : <Download size={14} />} Template Catatan HR (.xlsx)
            </button>
          </li>
          <li>Isi satu baris per orang per tanggal. No. Karyawan, «Apa yang terjadi» dan Lembur dipilih dari daftar.</li>
          <li>
            Unggah. SeeGaji menampilkan rupiah tiap baris sebelum → sesudah; belum ada yang tersimpan.{" "}
            <input ref={input} type="file" accept=".xlsx,.csv" style={{ display: "none" }}
                   onChange={(e) => { const f = e.target.files?.[0]; if (f) preview(f); }} />
            <button className="btn-rust" onClick={() => input.current?.click()} disabled={busy === "preview" || busy === "save"}
                    style={{ padding: "4px 12px", fontSize: 13 }}>
              {busy === "preview" ? <Loader2 size={14} style={spin} /> : <Upload size={14} />} Unggah file
            </button>
          </li>
        </ol>
        {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 10 }}>{error}</div>}
      </div>

      {savedResult && (
        <div className="card" style={{ padding: 16, marginBottom: 14, background: "var(--workshop-light, #e8f3ec)" }}>
          <CheckCircle2 size={16} style={{ verticalAlign: "-3px", color: "var(--workshop)" }} />{" "}
          <b>{savedResult.counts.saved} baris disimpan</b> untuk {savedResult.counts.people} orang
          {!staff && <> · rupiah hari-hari itu{" "}<Money before={savedResult.total_before} after={savedResult.total_after} /></>}
          {savedResult.counts.refused > 0 && <> · {savedResult.counts.refused} baris dilewati</>}.
          <span style={{ color: "var(--steel)" }}>{staff ? " Beri tahu HR: payroll perlu dihitung ulang."
                                                         : " Payroll periode yang belum dikunci: tekan Hitung ulang di Payroll."}</span>
        </div>
      )}

      {result && (
        <>
          <div className="card" style={{ padding: 16, marginBottom: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
              <div style={{ fontSize: 14 }}>
                <b>Pratinjau {result.file}</b> · {result.counts.rows} baris · {result.counts.people} orang
                {!staff && <>{" · "}rupiah hari-hari itu <Money before={result.total_before} after={result.total_after} />{" "}
                <span style={{ color: "var(--steel)" }}>(selisih {signedRupiah(result.delta)})</span></>}
              </div>
              <button className="btn-rust" onClick={save} disabled={busy !== "" || result.counts.saved === 0}>
                {busy === "save" ? <Loader2 size={15} style={spin} /> : <CheckCircle2 size={15} />} Simpan {result.counts.saved} baris
              </button>
            </div>
          </div>

          {refused.length > 0 && (
            <div className="card" style={{ padding: 16, marginBottom: 14, background: "var(--hazard-light)" }}>
              <b>{refused.length} baris tidak bisa disimpan</b> (dilewati saat Simpan; betulkan di file lalu unggah lagi):
              <table className="data-table" style={{ marginTop: 8 }}>
                <thead><tr><th>Baris</th><th>Tanggal</th><th>No. Karyawan</th><th>Apa yang terjadi</th><th>Kenapa</th></tr></thead>
                <tbody>
                  {refused.map((r) => (
                    <tr key={r.row}>
                      <td className="mono" style={{ fontSize: 12.5 }}>{r.row}</td>
                      <td style={{ fontSize: 13.5, whiteSpace: "nowrap" }}>{day(r.date)}</td>
                      <td style={{ fontSize: 13.5 }}>{r.employee_no} {r.name && <span style={{ color: "var(--steel)" }}>{r.name}</span>}</td>
                      <td style={{ fontSize: 13.5 }}>{r.what}</td>
                      <td style={{ fontSize: 13.5 }}>{r.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="card" style={{ padding: 0 }}>
            {result.people.map((p) => {
              const isOpen = open.has(p.employee_no);
              const rows = result.rows.filter((r) => r.ok && r.employee_no.toLowerCase() === p.employee_no.toLowerCase());
              return (
                <div key={p.employee_no} style={{ borderTop: "1px solid var(--line)" }}>
                  <button onClick={() => toggle(p.employee_no)} aria-expanded={isOpen}
                          style={{ width: "100%", background: "none", border: 0, padding: "12px 18px", cursor: "pointer",
                                   display: "flex", alignItems: "center", gap: 10, textAlign: "left", fontSize: 14 }}>
                    {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                    <b>{p.name}</b> <span style={{ color: "var(--steel)", fontSize: 12.5 }}>{p.employee_no}</span>
                    <span style={{ color: "var(--steel)" }}>· {p.rows} baris</span>
                    <span style={{ marginLeft: "auto" }}><Money before={p.before} after={p.after} /></span>
                  </button>
                  {isOpen && <div style={{ padding: "0 18px 14px" }}><PersonRows rows={rows} /></div>}
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
