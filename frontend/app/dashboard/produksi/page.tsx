"use client";
// =============================================================================
// /dashboard/produksi — HR's view of Produksi (G26-2, 3 Des 2026). Mirrors backend/apps/payroll/production.py.
// One payroll period (pick the month it ends in): per jenis, each entitled person's total and rupiah as payroll
// pays it, every entry with who entered it, "Hapus", and HR's own "Tambah catatan" (any past date). A locked
// payroll is read-only. The rates and who enters / receives them: Pengaturan payroll -> Tarif per satuan.
// G43-1b (24 Des 2026): two views. «Per jenis» (this page as before; a «Jadi hari» rate shows what was entered and
// what is paid: 21 trip -> 7,5 hari; a rate that asks the vehicle / machine is entered one by one) and «Per
// karyawan» (components/ProductionPerson.tsx: one person's rekapan, HR's count per date, print and Excel).
// G45-2b (28 Des 2026): a third view, «Isi sekaligus» (components/production/BulkFill.tsx): the whole period from a
// table or an Excel; only for who may change Produksi, on the full width of the page.
// =============================================================================
import ProductionDayGrid from "@/components/ProductionDayGrid";                            // G26-3
import ProductionEntryForm from "@/components/ProductionEntryForm";
import ProductionPerson from "@/components/ProductionPerson";                              // G43-1b
import BulkFill from "@/components/production/BulkFill";                                   // G45-2b
import { readErrors } from "@/lib/api/hr";
import { periodText } from "@/lib/api/leave";
import { DayBody, EntryBody, HrJenis, HrProduction, ProdEntry, productionApi, qtyText, spanOf } from "@/lib/api/production";
import { dateTimeWIB, rupiah, todayISO } from "@/lib/format";
import { Loader2, Lock, X } from "lucide-react";
import { useAreaLevel, useStaffView } from "@/components/StaffReadOnly";                  // G38-3, G39-2
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };

export default function ProduksiHrPage() {
  const staff = useStaffView();                       // G38-3: no rupiah for any staff role (the server strips it)
  const ro = useAreaLevel("produksi") !== "edit";     // G39-2: adding by the role's level
  const [month, setMonth] = useState("");
  const [data, setData] = useState<HrProduction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);         // "<code>|day" or "<code>|one": the form open
  const [view, setView] = useState<"jenis" | "person" | "bulk">("jenis");     // G43-1b, G45-2b

  const load = useCallback(async (m: string) => {
    try {
      const d = await productionApi.period(m);
      setData(d); setError(null);
      if (!m) setMonth(d.period.end.slice(0, 7));
    } catch (err) { setError(readErrors(err).summary); }
  }, []);
  useEffect(() => { load(""); }, [load]);

  const save = async (body: EntryBody): Promise<boolean> => {
    setError(null); setDone(null);
    try { setDone((await productionApi.hrAdd(body)).message); await load(month); return true; }
    catch (err) { setError(readErrors(err).summary); return false; }
  };
  const saveDay = async (body: DayBody): Promise<boolean> => {                             // G26-3
    setError(null); setDone(null);
    try { setDone((await productionApi.hrSaveDay(body)).message); await load(month); return true; }
    catch (err) { setError(readErrors(err).summary); return false; }
  };
  const remove = async (x: ProdEntry) => {
    if (!window.confirm(`Hapus ${x.employee.full_name}, ${periodText(x.date, x.date)}, ${qtyText(x.quantity)} ${x.unit}?`)) return;
    setError(null); setDone(null);
    try { setDone((await productionApi.hrRemove(x.id)).message); await load(month); }
    catch (err) { setError(readErrors(err).summary); }
  };

  if (!data) {
    return <div style={{ padding: 24, color: "var(--steel)" }}>{error ?? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />}</div>;
  }
  const p = data.period;
  const today = todayISO();

  const jenisCard = (j: HrJenis) => {
    const paidUnit = j.paid_unit ?? j.unit;                                                   // G43-1a: hari (paid) vs trip (entered)
    const byDay = paidUnit !== j.unit;
    const span = spanOf(j, p);                                                                // G48: this rate's own dates
    const maxDate = span.end < today ? span.end : today;
    const routeName = (code?: string) => j.routes?.find((r) => r.code === code)?.name ?? code ?? "";   // G43-2b
    const tools = Array.from(new Set(j.entries.map((x) => x.tool).filter((t): t is string => !!t)));
    return (
    <div key={j.code} className="card" style={{ marginBottom: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "baseline" }}>
        <div>
          <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)" }}>{j.label}
            {j.calendar && <span className="pill" style={{ marginLeft: 8, background: "var(--info-soft)", color: "var(--action)", verticalAlign: "2px" }}>
              {periodText(span.start, span.end)}</span>}</div>                                {/* G48 */}
          <div style={small}>{j.shared ? `bagi hasil ${qtyText(j.share ?? 0)}% dari (ongkos − solar) · isi solar di Per karyawan · `
            : j.rate !== undefined ? `${rupiah(j.rate)} per ${paidUnit} · ` : `per ${paidUnit} · `}
            {byDay && `dicatat dalam ${j.unit}: ${j.rule} · `}
            operator: {j.operators.length ? j.operators.join(", ") : "belum ada (hanya HR)"}</div>
        </div>
        <div style={{ textAlign: "right" }}>
          <div style={{ fontWeight: 800 }}>{qtyText(j.total_quantity)} {j.unit}</div>
          {j.total_amount !== undefined && <div style={small}>{rupiah(j.total_amount)}</div>}
        </div>
      </div>

      <table className="data-table" style={{ marginTop: 10 }}>
        <thead><tr><th>Karyawan</th><th style={{ textAlign: "right" }}>Jumlah</th>
          {byDay && <th style={{ textAlign: "right" }}>Dihitung</th>}
          {!staff && <th style={{ textAlign: "right" }}>Dibayar</th>}
          <th style={{ textAlign: "right" }}>Catatan</th></tr></thead>
        <tbody>
          {j.people.map((r) => (
            <tr key={r.employee.id}>
              <td>{r.employee.full_name} <span className="mono" style={small}>{r.employee.employee_no}</span>
                {!r.eligible && <span style={{ ...small, color: "var(--danger)" }}> · tidak lagi berhak</span>}</td>
              <td style={{ textAlign: "right" }}>{Number(r.quantity) ? `${qtyText(r.quantity)} ${j.unit}` : "-"}</td>
              {byDay && <td style={{ textAlign: "right", fontWeight: 700 }}>{Number(r.paid_quantity) ? `${qtyText(r.paid_quantity ?? 0)} ${paidUnit}` : "-"}</td>}
              {!staff && <td style={{ textAlign: "right" }}>{Number(r.amount) ? rupiah(r.amount ?? 0) : "-"}</td>}
              <td style={{ textAlign: "right" }}>{r.entries || "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {!p.locked && !ro && (adding?.startsWith(`${j.code}|`) ? (
        <div style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, marginTop: 12, maxWidth: 520 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
            <b>{adding === `${j.code}|day` ? "Isi per hari" : "Tambah catatan"} {j.label}</b>
            <button onClick={() => setAdding(null)} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
          </div>
          {adding === `${j.code}|day`                                                                   /* G26-3 */
            ? <ProductionDayGrid key={`${j.code}-${span.start}`} code={j.code} unit={j.unit} people={j.eligible} entries={j.entries}
                                 today={maxDate} earliest={span.start} onSave={saveDay} />
            : <ProductionEntryForm key={`${j.code}-${span.start}`} code={j.code} unit={j.unit} people={j.eligible} today={maxDate}
                                   earliest={span.start} onSave={save} askTool={!!j.ask_tool} tools={tools}
                                   routes={j.shared ? j.routes ?? [] : []} />}
        </div>
      ) : (
        <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          {!j.ask_tool && !j.shared && <button className="btn-ghost" onClick={() => setAdding(`${j.code}|day`)}>Isi per hari</button>}
          <button className="btn-ghost" onClick={() => setAdding(`${j.code}|one`)}>+ Satu catatan</button>
        </div>
      ))}

      <details style={{ marginTop: 12 }}>
        <summary style={{ cursor: "pointer", fontWeight: 600, fontSize: 14 }}>Semua catatan ({j.entries.length})</summary>
        {j.entries.length === 0 ? <div style={{ ...small, marginTop: 6 }}>Belum ada.</div> : (
          <table className="data-table" style={{ marginTop: 8 }}>
            <thead><tr><th>Tanggal</th><th>Karyawan</th><th style={{ textAlign: "right" }}>Jumlah</th><th>No. DO / catatan</th>
              {j.shared && <th>Rute</th>}{j.ask_tool && <th>Alat / kendaraan</th>}<th>Dicatat</th><th /></tr></thead>
            <tbody>
              {j.entries.map((x) => (
                <tr key={x.id}>
                  <td style={{ whiteSpace: "nowrap" }}>{periodText(x.date, x.date)}</td>
                  <td>{x.employee.full_name}</td>
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>{qtyText(x.quantity)} {x.unit}</td>
                  <td>{[x.ref && `No. ${x.ref}`, x.note].filter(Boolean).join(" · ") || "-"}</td>
                  {j.shared && <td>{routeName(x.route) || "-"}</td>}
                  {j.ask_tool && <td>{x.tool || "-"}</td>}
                  <td style={small}>{x.entered_by}{x.source === "hr" ? " (HR)" : ""} · {dateTimeWIB(x.entered_at)}</td>
                  <td>{x.can_delete && <button className="btn-ghost" style={{ padding: "4px 10px", fontSize: 12.5 }} onClick={() => remove(x)}>Hapus</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </details>
    </div>
    );
  };

  return (
    <div className={view === "bulk" ? "page-wide" : undefined} style={{ maxWidth: view === "bulk" ? undefined : 980 }}>
      <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginBottom: 12 }}>
        <div>
          <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Produksi</h1>
          <p style={{ color: "var(--steel)", margin: 0, fontSize: 14, maxWidth: 680 }}>
            Yang dicatat per hari: kubikasi, bongkar semen, trip, jam alat berat. Payroll menghitung sendiri per periode;
            slip menampilkan jumlahnya. Tarif, operator dan yang berhak diatur di{" "}
            {staff ? "Pengaturan payroll (HR)" : <Link href="/dashboard/payroll/pengaturan">Pengaturan payroll</Link>}.
          </p>
        </div>
        <label className="no-print" style={{ fontSize: 13.5 }}>
          <div className="label">Periode gaji bulan</div>
          <input className="input" type="month" value={month}
                 onChange={(e) => { setMonth(e.target.value); if (e.target.value) load(e.target.value); }} />
        </label>
      </div>

      <div style={{ ...small, fontSize: 13.5, marginBottom: 12 }}>
        Periode {periodText(p.start, p.end)}{p.run ? <> · {staff ? p.run.name : <Link href={`/dashboard/payroll/run?id=${p.run.id}`}>{p.run.name}</Link>}</> : " · payroll belum dibuat"}
      </div>
      {p.locked && (
        <div style={{ background: "var(--workshop-lt)", color: "var(--workshop)", borderRadius: 8, padding: "10px 14px", fontSize: 13.5, marginBottom: 12 }}>
          <Lock size={14} style={{ verticalAlign: "-2px" }} /> Payroll periode ini sudah dikunci: hanya bisa dilihat.
        </div>
      )}
      {error && <div className="card" style={{ color: "var(--danger)", marginBottom: 12 }}>{error}</div>}
      {done && <div className="card" style={{ padding: "10px 14px", marginBottom: 12, color: "var(--workshop)", fontWeight: 700 }}>{done}</div>}

      <div className="no-print" style={{ display: "flex", gap: 6, marginBottom: 12 }}>                {/* G43-1b */}
        <button className={view === "jenis" ? "btn-rust" : "btn-ghost"} onClick={() => setView("jenis")}>Per jenis</button>
        <button className={view === "person" ? "btn-rust" : "btn-ghost"} onClick={() => setView("person")}>Per karyawan</button>
        {!ro && <button className={view === "bulk" ? "btn-rust" : "btn-ghost"} onClick={() => setView("bulk")}>Isi sekaligus</button>}   {/* G45-2b */}
      </div>

      {view === "bulk" && !ro ? (
        <BulkFill key={month} month={month} staff={staff} onChanged={() => load(month)} onMonth={setMonth} />
      ) : view === "person" ? (
        <ProductionPerson key={month} month={month} ro={ro} onChanged={() => load(month)} />
      ) : data.jenis.length === 0 ? (
        <div className="card">
          {staff ? "Belum ada jenis yang diisi lewat Produksi. HR mengaturnya di Pengaturan payroll." : <>
          Belum ada tarif yang diisi lewat Produksi. Buka <Link href="/dashboard/payroll/pengaturan">Pengaturan payroll</Link> →
          Tarif per satuan, lalu pilih <b>Diisi lewat: Dicatat per hari</b> dan siapa yang berhak.</>}
        </div>
      ) : data.jenis.map(jenisCard)}
    </div>
  );
}
