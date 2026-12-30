"use client";
// =============================================================================
// === frontend/components/payroll/DailyRateOptions.tsx ===
// G43-1b (24 Des 2026): the «Dicatat per hari» options of one rate on Pengaturan payroll → Tarif per satuan.
// Mirrors backend/apps/payroll/piece_rates.py, which checks everything again and explains a mistake in words:
//   PerDayOptions   «Apa adanya» or «Jadi hari»: entered in trip / jam / rit, from N = 1 day, below = ½ or nothing
//   AskTool         every entry names the vehicle or machine
//   OwnRates        one person paid at another rate (empty = the rate of the row)
//   WorkdaySources  for «Hari kerja dari catatan harian»: which daily rates count a working day
//   PeriodOption    G48: the payroll's own period, or the calendar month (1 - 30/31), e.g. one site's operators
//   ExtraWorkday    G48: a «Hari kerja» date above so many hours counts 2x (a second meal)
// Every option is off by default, so a rate made before G43 looks and pays exactly as before.
// G43-1b-1: «Jadi hari» is offered only for a rate paid per day (satuan hari / shift); a Kubikasi TM per m3 keeps
// «Apa adanya» without a choice. Tarif sendiri stays folded until it is used or opened.
// G43-2b: BagiHasilOptions (share %, fuel price, the route list with fares «berlaku mulai» a date) and DaftarColumn
// (the «Kolom di Daftar gaji» of any rate; empty = automatic, as before).
// =============================================================================
import { PieceRateRow, PieceRoute } from "@/lib/api/payroll";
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

/** G48: which dates this rate pays. Once it has entries the server keeps the period as it is and says what to do. */
export function PeriodOption({ row, onChange }: { row: PieceRateRow; onChange: Change }) {
  const pick = (period: "" | "calendar", words: string, more: string) => (
    <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13.5, marginTop: 4 }}>
      <input type="radio" checked={(row.period ?? "") === period} onChange={() => onChange({ period })} style={{ marginTop: 4 }} />
      <span>{words} <span style={small}>{more}</span></span>
    </label>
  );
  return (
    <div>
      <div style={title}>Periode</div>
      {pick("", "Ikut periode payroll", "(seperti karyawan lain)")}
      {pick("calendar", "Bulan kalender: tanggal 1 s/d akhir bulan", "(mis. operator di satu proyek; payroll Desember membayar 1–31 Des)")}
    </div>
  );
}

/** G48: «Hari kerja»: a second one on a very long day */
export function ExtraWorkday({ row, onChange }: { row: PieceRateRow; onChange: Change }) {
  const on = row.extra_over !== undefined && row.extra_over !== null && row.extra_over !== "";
  const [open, setOpen] = useState(on);
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", fontSize: 13.5, marginTop: 10 }}>
      <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <input type="checkbox" checked={open} onChange={(e) => { setOpen(e.target.checked); onChange({ extra_over: e.target.checked ? "18" : "" }); }} />
        Tambah 1× bila lebih dari
      </label>
      <input className="input" inputMode="decimal" value={open ? String(row.extra_over ?? "").replace(/\.00$/, "").replace(".", ",") : ""} disabled={!open}
             style={{ width: 64, padding: "5px 8px", textAlign: "center" }} aria-label="Lebih dari berapa jam sehari"
             onChange={(e) => onChange({ extra_over: qty(e.target.value) })} />
      jam sehari <span style={small}>(mis. makan kedua; tepat di angka itu tetap 1×)</span>
    </div>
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
  const daily = rates.filter((r) => r !== row && (r.source === "produksi" || r.source === "bagi_hasil") && r.label.trim());
  const chosen = row.from_codes ?? [];
  const toggle = (code: string) =>
    onChange({ from_codes: chosen.includes(code) ? chosen.filter((c) => c !== code) : [...chosen, code] });
  return (
    <div>
      <div style={title}>Dihitung dari catatan harian</div>
      <div style={small}>Jumlahnya = tanggal yang punya catatan di tarif ini (satu tanggal dihitung sekali). Tidak perlu diketik.
        HR bisa menambah hari tanpa catatan (mis. klaim uang makan) di Produksi → Per karyawan, dengan alasan.</div>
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

// ── G43-2b: «Bagi hasil kendaraan» ──────────────────────────────────────────────────────────────────────────────
const NEW_ROUTE: PieceRoute = { name: "", fare: "", liters: "", from: "" };
const plain = (t: string) => String(t ?? "").replace(/\.00$/, "");

export function BagiHasilOptions({ row, onChange }: { row: PieceRateRow; onChange: Change }) {
  const routes = row.routes ?? [];
  const setRoute = (i: number, patch: Partial<PieceRoute>) =>
    onChange({ routes: routes.map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  const cell: React.CSSProperties = { padding: "5px 8px" };
  return (
    <div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 18, marginTop: 10, alignItems: "flex-end" }}>
        <label style={{ fontSize: 13.5 }}><div style={title}>Bagian karyawan</div>
          <span style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 4 }}>
            <input className="input" inputMode="decimal" value={plain(row.share ?? "").replace(".", ",")} style={{ width: 70, ...cell, textAlign: "center" }}
                   aria-label="Bagian karyawan (persen)" onChange={(e) => onChange({ share: qty(e.target.value) })} />
            % dari (ongkos − solar)</span></label>
        <label style={{ fontSize: 13.5 }}><div style={title}>Harga solar (bawaan)</div>
          <span style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 4 }}>Rp
            <input className="input" inputMode="numeric" value={money(row.fuel_price ?? "")} style={{ width: 110, ...cell }}
                   aria-label="Harga solar per liter" onChange={(e) => onChange({ fuel_price: digits(e.target.value) })} /> / liter</span></label>
      </div>
      <div style={{ ...small, marginTop: 4 }}>Harga ini muncul saat «Isi solar»; setiap pengisian boleh beda harga. Sparepart dan servis tidak dipotong.</div>
      <div style={title}>Rute &amp; ongkos per trip</div>
      <div style={{ overflowX: "auto" }}>
        <table style={{ borderCollapse: "collapse", fontSize: 13.5, marginTop: 4 }}>
          <thead><tr style={{ ...small, textAlign: "left" }}>
            <th style={cell}>Rute</th><th style={cell}>Ongkos / trip (Rp)</th><th style={cell}>Solar / trip (L)</th>
            <th style={cell}>Berlaku mulai</th><th /></tr></thead>
          <tbody>
            {routes.map((r, i) => (
              <tr key={i}>
                <td style={cell}><input className="input" value={r.name} maxLength={80} style={{ width: 260, ...cell }} placeholder="mis. Angkut Pasir (PT TNI - DKCB)"
                                        aria-label="Nama rute" onChange={(e) => setRoute(i, { name: e.target.value })} /></td>
                <td style={cell}><input className="input" inputMode="numeric" value={money(r.fare)} style={{ width: 120, ...cell }}
                                        aria-label="Ongkos per trip" onChange={(e) => setRoute(i, { fare: digits(e.target.value) })} /></td>
                <td style={cell}><input className="input" inputMode="decimal" value={plain(r.liters).replace(".", ",")} style={{ width: 70, ...cell }}
                                        aria-label="Solar per trip" onChange={(e) => setRoute(i, { liters: qty(e.target.value) })} /></td>
                <td style={cell}><input className="input" type="date" value={r.from} style={{ width: 150, ...cell }}
                                        aria-label="Berlaku mulai" onChange={(e) => setRoute(i, { from: e.target.value })} /></td>
                <td style={cell}><button type="button" className="btn-ghost" style={{ padding: "3px 10px", fontSize: 12.5 }}
                                         onClick={() => onChange({ routes: routes.filter((_, j) => j !== i) })}>Hapus</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 6 }}>
        <button type="button" className="btn-ghost" style={{ padding: "4px 12px", fontSize: 13 }}
                onClick={() => onChange({ routes: [...routes, NEW_ROUTE] })}>+ Tambah rute</button>
      </div>
      <div style={{ ...small, marginTop: 4 }}>
        Ongkos berubah? Jangan ubah baris lama: tambah baris dengan nama rute yang sama, ongkos baru, dan «berlaku mulai».
        Trip sebelum tanggal itu tetap memakai ongkos lama. «Berlaku mulai» kosong = sejak awal. Solar per trip hanya untuk cek solar.
      </div>
    </div>
  );
}

export const DAFTAR_COLUMNS: [string, string][] = [
  ["", "Otomatis"],
  ["base", "Gaji Pokok"], ["piece", "Kubikasi / Insentif Kubikasi"], ["meal", "Uang Makan"], ["other_earning", "Insentif / Lainnya"],
];

/** G43-2b-1: where «Otomatis» puts this rate — the same words test as the server (r1_compare.item_component) */
export function autoColumn(row: PieceRateRow): string {
  const text = `${rateCode(row).replace(/_/g, " ")} ${row.label}`.toLowerCase().trim();
  if (text.includes("kubikasi") || text.includes("semen") || text.startsWith("cp") || text.startsWith("tm")) return "Kubikasi / Insentif Kubikasi";
  if (text.includes("bpjs")) return "Insentif BPJS Kesehatan";
  if (text.includes("thr")) return "THR";
  return "Insentif / Lainnya";
}

export function DaftarColumn({ row, onChange }: { row: PieceRateRow; onChange: Change }) {
  return (
    <label style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", fontSize: 13.5, marginTop: 10 }}>
      <span style={{ fontWeight: 600 }}>Kolom di Daftar gaji</span>
      <select className="input" value={row.column ?? ""} style={{ width: 260, padding: "5px 9px" }} aria-label="Kolom di Daftar gaji"
              onChange={(e) => onChange({ column: e.target.value as PieceRateRow["column"] })}>
        {DAFTAR_COLUMNS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
      <span style={small}>
        {!row.column && <>Otomatis sekarang: <b>{autoColumn(row)}</b>. </>}
        Hanya letak di Daftar gaji / Laporan; slip dan gaji bersih tidak berubah.
      </span>
    </label>
  );
}
