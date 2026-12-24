"use client";
// =============================================================================
// === frontend/components/payroll/DailyRateOptions.tsx ===
// G43-1b (24 Des 2026): the «Dicatat per hari» options of one rate on Pengaturan payroll → Tarif per satuan.
// Mirrors backend/apps/payroll/piece_rates.py, which checks everything again and explains a mistake in words:
//   PerDayOptions   «Apa adanya» or «Jadi hari»: entered in trip / jam / rit, from N = 1 day, below = ½ or nothing
//   AskTool         every entry names the vehicle or machine
//   OwnRates        one person paid at another rate (empty = the rate of the row)
//   WorkdaySources  for «Hari kerja dari catatan harian»: which daily rates count a working day
// Every option is off by default, so a rate made before G43 looks and pays exactly as before.
// G43-1b-1: «Jadi hari» is offered only for a rate paid per day (satuan hari / shift); a Kubikasi TM per m3 keeps
// «Apa adanya» without a choice. Tarif sendiri stays folded until it is used or opened.
// =============================================================================
import { PieceRateRow } from "@/lib/api/payroll";
import { useState } from "react";

/** a rate paid per day: only then can trips or hours of a date become 1 / ½ day */
export const paidPerDay = (unit: string) => ["hari", "shift", "hk"].includes(unit.trim().toLowerCase());

type Person = { id: string; full_name: string; employee_no: string };
type Change = (patch: Partial<PieceRateRow>) => void;

const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };
const title: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginTop: 10 };
const NEW_PER_DAY = { unit: "trip", full_from: "2", short: "half" as const };

/** the server's code for a label (piece_rates.code_of): "Jam alat berat" -> "jam_alat_berat" */
export function codeOf(label: string): string {
  return (label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "item").slice(0, 40);
}
export const rateCode = (r: PieceRateRow) => r.code || codeOf(r.label);

const digits = (t: string) => t.replace(/\D/g, "").slice(0, 8);
const money = (t: string) => {
  const d = String(t ?? "").replace(/\.00$/, "").replace(/\D/g, "");
  return d ? Number(d).toLocaleString("id-ID") : "";
};
const qty = (t: string) => t.replace(/[^\d.,]/g, "").slice(0, 8);

export function PerDayOptions({ row, onChange }: { row: PieceRateRow; onChange: Change }) {
  const pd = row.per_day ?? null;
  const paid = row.unit || "hari";
  if (!pd && !paidPerDay(paid)) {                                                     // G43-1b-1
    return (
      <div style={{ ...small, marginTop: 10 }}>
        Dihitung apa adanya: {row.unit || "satuan"} yang dicatat = {row.unit || "satuan"} yang dibayar.
        («Jadi hari», mis. mulai 2 trip = 1 hari, ada bila satuannya <b>hari</b>.)
      </div>
    );
  }
  return (
    <div>
      <div style={title}>Cara hitung per hari</div>
      <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13.5, marginTop: 4 }}>
        <input type="radio" checked={!pd} onChange={() => onChange({ per_day: null })} />
        Apa adanya (jumlah yang dicatat = jumlah yang dibayar, mis. 27 jam = 27 jam)
      </label>
      <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13.5, marginTop: 4 }}>
        <input type="radio" checked={!!pd} onChange={() => onChange({ per_day: pd ?? NEW_PER_DAY })} style={{ marginTop: 4 }} />
        <span>
          <b>Jadi {paid}</b>: dicatat dalam satuan lain, setiap tanggal dihitung 1 {paid} atau kurang
          {pd && (
            <span style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", marginTop: 6 }}>
              dicatat dalam
              <input className="input" value={pd.unit} maxLength={15} style={{ width: 80, padding: "5px 8px" }} aria-label="Satuan yang dicatat"
                     onChange={(e) => onChange({ per_day: { ...pd, unit: e.target.value } })} />
              · mulai
              <input className="input" inputMode="decimal" value={pd.full_from.replace(/\.00$/, "").replace(".", ",")}
                     style={{ width: 60, padding: "5px 8px", textAlign: "center" }} aria-label="Mulai berapa"
                     onChange={(e) => onChange({ per_day: { ...pd, full_from: qty(e.target.value) } })} />
              {pd.unit || "…"} = 1 {paid} · kurang dari itu =
              <select className="input" value={pd.short} style={{ width: 160, padding: "5px 8px" }} aria-label="Kurang dari itu"
                      onChange={(e) => onChange({ per_day: { ...pd, short: e.target.value as "half" | "none" } })}>
                <option value="half">½ {paid}</option>
                <option value="none">tidak dihitung</option>
              </select>
            </span>
          )}
          <span style={{ ...small, display: "block", marginTop: 4 }}>
            Contoh: Hari Fuso «mulai 2 trip = 1 hari, kurang = ½ hari». Perusahaan lain: «mulai 6 jam = 1 hari».
            HR tetap bisa mengubah satu tanggal (alasan wajib) di Produksi → Per karyawan.
          </span>
        </span>
      </label>
    </div>
  );
}

export function AskTool({ row, onChange }: { row: PieceRateRow; onChange: Change }) {
  return (
    <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13.5, marginTop: 10 }}>
      <input type="checkbox" checked={!!row.ask_tool} onChange={(e) => onChange({ ask_tool: e.target.checked })} style={{ marginTop: 3 }} />
      <span>Tanya alat / kendaraan di setiap catatan
        <span style={{ ...small, display: "block" }}>Mis. Fuso BP 8850 BU, XCMG XE75DA. Dicatat satu per satu (tanpa «Isi per hari»).</span>
      </span>
    </label>
  );
}

export function OwnRates({ row, people, onChange }: { row: PieceRateRow; people: Person[]; onChange: Change }) {
  const ids = row.eligible ?? [];
  const own = row.own_rates ?? {};
  const used = ids.filter((id) => own[id]);
  const [open, setOpen] = useState(false);                                            // G43-1b-1: folded
  if (!ids.length) return null;
  if (!open && !used.length) {
    return (
      <div style={{ fontSize: 13.5, marginTop: 10 }}>
        <b style={{ fontWeight: 600 }}>Tarif sendiri</b>: semua memakai Rp {money(row.rate) || "…"} per {row.unit || "satuan"}.{" "}
        <button type="button" className="btn-ghost" style={{ padding: "2px 10px", fontSize: 12.5 }} onClick={() => setOpen(true)}>Atur</button>
      </div>
    );
  }
  const set = (id: string, v: string) => {
    const next = { ...own };
    if (v) next[id] = v; else delete next[id];
    onChange({ own_rates: next });
  };
  return (
    <div>
      <div style={title}>Tarif sendiri (boleh kosong)</div>
      <div style={small}>Kosong = Rp {money(row.rate) || "…"} per {row.unit || "satuan"}. Isi bila satu orang dibayar beda, mis. Rp 20.000/jam.</div>
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 140px", gap: 6, marginTop: 6, maxWidth: 460, alignItems: "center" }}>
        {ids.map((id) => {
          const p = people.find((x) => x.id === id);
          return [
            <span key={`n-${id}`} style={{ fontSize: 13.5 }}>{p ? p.full_name : "(karyawan)"}</span>,
            <input key={`r-${id}`} className="input" inputMode="numeric" value={money(own[id] ?? "")} placeholder={money(row.rate)}
                   style={{ padding: "5px 9px" }} aria-label={`Tarif sendiri ${p?.full_name ?? ""}`}
                   onChange={(e) => set(id, digits(e.target.value))} />,
          ];
        })}
      </div>
    </div>
  );
}

export function WorkdaySources({ row, rates, onChange }: { row: PieceRateRow; rates: PieceRateRow[]; onChange: Change }) {
  const daily = rates.filter((r) => r !== row && r.source === "produksi" && r.label.trim());
  const chosen = row.from_codes ?? [];
  const toggle = (code: string) =>
    onChange({ from_codes: chosen.includes(code) ? chosen.filter((c) => c !== code) : [...chosen, code] });
  return (
    <div>
      <div style={title}>Dihitung dari catatan harian</div>
      <div style={small}>Jumlahnya = tanggal yang punya catatan di tarif ini (satu tanggal dihitung sekali). Tidak perlu diketik.</div>
      {daily.length === 0
        ? <div style={{ ...small, marginTop: 4 }}>Belum ada tarif «Dicatat per hari». Buat dulu, mis. Jam alat berat.</div>
        : daily.map((r) => (
          <label key={rateCode(r)} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13.5, marginTop: 4 }}>
            <input type="checkbox" checked={chosen.includes(rateCode(r))} onChange={() => toggle(rateCode(r))} /> {r.label}
          </label>
        ))}
    </div>
  );
}
