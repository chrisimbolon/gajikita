"use client";
// =============================================================================
// === frontend/components/production/BulkPreview.tsx ===
// G45-2b (28 Des 2026): the Pratinjau of «Isi sekaligus», the same for the table and the Excel. Everything here comes
// from the server (production_bulk.py), which ran the save and took it back. Nothing is saved until Simpan.
// =============================================================================
import type { BulkChoice, BulkChoices, BulkResult, BulkRow } from "@/lib/api/productionBulk";
import { qtyText } from "@/lib/api/production";
import { dmy, rupiah } from "@/lib/format";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Download, Loader2 } from "lucide-react";
import { useState } from "react";

const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };
const spin = { animation: "spin 1s linear infinite" };
const CHOICE: Record<BulkChoice, string> = { replace: "Ganti", add: "Tambah" };

const amount = (v?: string | null) => (v == null ? "" : `${Number(v) < 0 ? "− " : ""}${rupiah(Math.abs(Number(v)))}`);
const where = (r: BulkRow) => `${r.sheet === "Tabel" ? "Baris" : `${r.sheet}, baris`} ${r.row}`;
const number = (t: string) => (/^\d+(\.\d+)?$/.test(t) ? qtyText(t) : t);
/** "2 trip · Angkut Pasir · Fuso BP 9325 TU" */
function what(r: BulkRow): string {
  if (r.type === "item") return r.item_amount ? amount(r.item_amount.replace(/\.(?=\d{3})/g, "")) : "";
  return [r.quantity && `${number(r.quantity)} ${r.unit}`, r.route_name, r.tool, r.price_rate && `${rupiah(r.price_rate)} / L`,
          r.day && `hitung hari ${r.day}: ${r.reason}`].filter(Boolean).join(" · ");
}

export default function BulkPreview({ res, choices, busy, onChoose, onSave, onErrors }: {
  res: BulkResult; choices: BulkChoices; busy: "" | "preview" | "save" | "errors";
  onChoose: (next: BulkChoices) => void; onSave: () => void; onErrors: () => void;
}) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const c = res.counts;
  const money = res.total_after_amount !== undefined;                       // not sent to a staff role
  const errors = res.rows.filter((r) => r.status === "error");
  const changed = res.rows.filter((r) => r.status === "changed");
  const doubts = res.rows.filter((r) => r.status !== "error" && r.status !== "same" && r.warnings.length > 0);
  const net = res.people.some((p) => p.after_net != null);
  const choose = (rows: BulkRow[], v: BulkChoice | null) => {
    const next = { ...choices };
    for (const r of rows) { if (v && r.choices.includes(v)) next[r.id] = v; else if (!v) delete next[r.id]; }
    onChoose(next);
  };
  const toggle = (id: string) => setOpen((s) => { const x = new Set(s); if (x.has(id)) x.delete(id); else x.add(id); return x; });

  return (
    <div className="card" style={{ padding: 18, marginTop: 14 }} aria-busy={busy !== ""}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
        <div>
          <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)" }}>Pratinjau {res.file && <span style={{ fontWeight: 600 }}>· {res.file}</span>}</div>
          <div style={small}>Belum ada yang disimpan. {res.period.label}, {c.rows} baris.</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
            {c.new > 0 && <span className="pill ok">{c.new} baru</span>}
            {c.same > 0 && <span className="pill" style={{ background: "var(--info-soft)", color: "var(--action)" }}>{c.same} sudah ada, dilewati</span>}
            {c.changed > 0 && <span className="pill soon">{c.changed} berubah</span>}
            {c.error > 0 && <span className="pill due">{c.error} perlu diperbaiki</span>}
          </div>
        </div>
        <button className="btn-marigold" onClick={onSave} disabled={busy !== "" || c.will_save === 0}>
          {busy === "save" || busy === "preview" ? <Loader2 size={15} style={spin} /> : <CheckCircle2 size={15} />}
          {c.will_save ? `Simpan ${c.will_save} baris` : "Tidak ada yang disimpan"}
        </button>
      </div>

      {changed.length > 0 && (
        <div style={{ background: "var(--hazard-light)", borderRadius: 10, padding: "12px 14px", marginTop: 14 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <div style={{ fontSize: 14 }}><b>{changed.length} baris berbeda dari yang sudah ada di SeeGaji.</b>{" "}
              <span style={small}>Tanpa pilihan, baris itu tidak disimpan.</span></div>
            {changed.length > 1 && <span style={{ display: "flex", gap: 6 }}>
              <button className="btn-ghost tiny" disabled={busy !== ""} onClick={() => choose(changed, "replace")}>Ganti semua</button>
              <button className="btn-ghost tiny" disabled={busy !== ""} onClick={() => choose(changed, null)}>Lewati semua</button></span>}
          </div>
          <div style={{ overflowX: "auto" }}><table className="data-table slim" style={{ marginTop: 6 }}>
            <thead><tr><th>Baris</th><th>Karyawan</th><th>Tanggal</th><th>Di SeeGaji</th><th>Yang baru</th><th /></tr></thead>
            <tbody>{changed.map((r) => (
              <tr key={r.id}>
                <td style={small}>{where(r)}</td><td>{r.name}</td><td style={{ whiteSpace: "nowrap" }}>{r.date ? dmy(r.date) : "sebulan"}</td>
                <td><div style={small}>{r.label}</div>{[r.was, r.was_amount && `${amount(r.was_amount)}${r.type === "fuel" ? " / L" : ""}`].filter(Boolean).join(" · ")}</td>
                <td><div style={small}>&nbsp;</div><b>{what(r)}</b></td>
                <td style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                  {[...r.choices, null].map((v) => (
                    <button key={v ?? "skip"} className="btn-ghost tiny" aria-pressed={r.choice === v} disabled={busy !== ""} onClick={() => choose([r], v)}
                            title={v === "replace" ? "Yang ada di SeeGaji memakai isi yang baru" : v === "add" ? "Dicatat sebagai baris tambahan di hari itu" : "Tidak disimpan"}>
                      {v ? CHOICE[v] : "Lewati"}</button>))}
                </td>
              </tr>))}</tbody>
          </table></div>
        </div>
      )}

      {errors.length > 0 && (
        <div style={{ background: "var(--danger-light)", borderRadius: 10, padding: "12px 14px", marginTop: 14 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <b style={{ fontSize: 14 }}>{errors.length} baris perlu diperbaiki <span style={{ ...small, fontWeight: 400 }}>(baris lain tetap bisa disimpan)</span></b>
            <button className="btn-ghost tiny" onClick={onErrors} disabled={busy !== ""}>
              {busy === "errors" ? <Loader2 size={13} style={spin} /> : <Download size={13} style={{ verticalAlign: "-2px" }} />} Unduh baris yang salah</button>
          </div>
          <ul style={{ margin: "8px 0 0", padding: 0, listStyle: "none", fontSize: 13.5, lineHeight: 1.6, maxHeight: 260, overflowY: "auto" }}>
            {errors.map((r) => <li key={r.id}><b>{where(r)}</b>{r.name && ` · ${r.name}`}{r.date && ` ${dmy(r.date)}`}: {r.message}</li>)}
          </ul>
        </div>
      )}

      {doubts.length > 0 && (
        <div style={{ border: "1px solid var(--hazard)", borderRadius: 10, padding: "10px 14px", marginTop: 14, fontSize: 13.5, lineHeight: 1.6 }}>
          <AlertTriangle size={14} style={{ color: "var(--hazard-dark)", verticalAlign: "-2px" }} /> <b>Coba dicek dulu</b> (tetap bisa disimpan):
          {doubts.slice(0, 8).map((r) => <div key={r.id}>{where(r)} · {r.name}{r.date && ` ${dmy(r.date)}`}: {r.warnings.join(" ")}</div>)}
          {doubts.length > 8 && <div style={small}>dan {doubts.length - 8} baris lain dengan catatan serupa.</div>}
        </div>
      )}

      {res.people.length > 0 && <div style={{ overflowX: "auto" }}><table className="data-table slim" style={{ marginTop: 14 }}>
        <thead><tr><th>Karyawan</th><th>Baris disimpan</th>
          {money && <><th style={{ textAlign: "right" }}>Hitungan sekarang</th><th style={{ textAlign: "right" }}>Sesudah disimpan</th></>}
          {money && net && <th style={{ textAlign: "right" }}>Gaji bersih di payroll</th>}</tr></thead>
        <tbody>
          {res.people.map((p) => {
            const isOpen = open.has(p.employee.id);
            const rows = res.rows.filter((r) => r.employee?.id === p.employee.id && r.status !== "error");
            return [
              <tr key={p.employee.id}>
                <td><button onClick={() => toggle(p.employee.id)} aria-expanded={isOpen} style={{ background: "none", border: "none", padding: 0, fontWeight: 700, color: "var(--ink)" }}>
                  {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />} {p.employee.full_name}</button> <span style={small}>{p.employee.employee_no}</span></td>
                <td>{p.will_save} dari {p.rows}</td>
                {money && <><td style={{ textAlign: "right" }}>{rupiah(p.before_amount ?? 0)}</td><td style={{ textAlign: "right", fontWeight: 800 }}>{rupiah(p.after_amount ?? 0)}</td></>}
                {money && net && <td style={{ textAlign: "right" }}>{p.after_net != null ? rupiah(p.after_net) : <span style={small}>belum di payroll ini</span>}</td>}
              </tr>,
              (p.amount_warnings ?? []).length > 0 && <tr key={`${p.employee.id}w`}><td colSpan={5} style={{ color: "var(--hazard-dark)", fontSize: 13 }}>⚠ {p.amount_warnings!.join(" ")}</td></tr>,
              isOpen && <tr key={`${p.employee.id}r`}><td colSpan={5} style={{ background: "var(--paper)" }}>
                {rows.map((r) => (
                  <div key={r.id} style={{ display: "flex", gap: 10, fontSize: 13, padding: "3px 0", opacity: r.will_save ? 1 : 0.6 }}>
                    <span style={{ width: 84, flexShrink: 0 }}>{r.date ? dmy(r.date) : "sebulan"}</span>
                    <span style={{ flexGrow: 1 }}>{r.label} · {what(r)}{r.note && ` · ${r.note}`}</span>
                    <span style={{ whiteSpace: "nowrap" }}>{r.will_save ? <>{r.counted}{r.worth_amount != null && ` · ${amount(r.worth_amount)}`}</> : r.status === "same" ? "sudah ada" : "dilewati"}</span>
                  </div>))}
              </td></tr>,
            ];
          })}
        </tbody>
        {money && res.people.length > 1 && <tfoot><tr><td colSpan={2}><b>Total</b></td>
          <td style={{ textAlign: "right" }}>{rupiah(res.total_before_amount ?? 0)}</td><td style={{ textAlign: "right", fontWeight: 800 }}>{rupiah(res.total_after_amount ?? 0)}</td>{net && <td />}</tr></tfoot>}
      </table></div>}
      {money && <div style={{ ...small, marginTop: 8 }}>
        «Hitungan» = trip, jam, bagi hasil, uang makan harian{res.rows.some((r) => r.type === "item") ? " dan komponen gaji yang diisi di sini" : ""}, sebelum kasbon dan potongan lain.</div>}
    </div>
  );
}
