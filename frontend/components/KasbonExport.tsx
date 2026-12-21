"use client";
// =============================================================================
// G37-K (21 Des 2026): "Unduh Excel" on Payroll → Pinjaman & kasbon — the list HR hands to finance.
// Pick a payroll period (the current one first); the file holds the kasbon / pinjaman asked in it and approved or
// handed over, plus the loans HR recorded directly. No pay, NIK or bank numbers. Backend: kasbon_export.py.
// =============================================================================
import { KasbonExportPeriod, kasbonExportApi } from "@/lib/api/kasbon";
import { readErrors } from "@/lib/api/hr";
import { Download, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

export default function KasbonExport({ onClose }: { onClose: () => void }) {
  const [periods, setPeriods] = useState<KasbonExportPeriod[] | null>(null);
  const [month, setMonth] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    kasbonExportApi.periods()
      .then((r) => { setPeriods(r.periods); setMonth(r.current); })
      .catch((err) => setError(readErrors(err).summary));
  }, []);

  const picked = periods?.find((p) => p.month === month);
  const download = async () => {
    if (!picked) return;
    setBusy(true); setError(null);
    try { await kasbonExportApi.download(picked.month, `Kasbon_Pinjaman_${picked.label.split(" (")[0].replace(" ", "_")}.xlsx`); }
    catch (err) { setError(readErrors(err).summary || "File gagal dibuat. Coba lagi."); }
    finally { setBusy(false); }
  };

  return (
    <div className="card" style={{ marginBottom: 14, padding: "16px 18px", maxWidth: 560 }}>
      <div style={{ fontWeight: 700, color: "var(--midnight)", fontSize: 15 }}>Unduh daftar kasbon & pinjaman untuk Finance</div>
      <label style={{ display: "block", marginTop: 10 }}>
        <div className="label">Periode</div>
        {periods === null && !error ? (
          <div style={{ fontSize: 13.5, color: "var(--steel)", display: "flex", alignItems: "center", gap: 6 }}>
            <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> Memuat…</div>
        ) : (
          <select className="input" value={month} onChange={(e) => setMonth(e.target.value)} style={{ width: "100%", maxWidth: 360 }}>
            {(periods ?? []).map((p) => (
              <option key={p.month} value={p.month}>{p.label}{p.count ? ` · ${p.count} baris` : " · kosong"}</option>
            ))}
          </select>
        )}
      </label>
      <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5, lineHeight: 1.5 }}>
        Isinya: kasbon dan pinjaman yang <b>diajukan</b> di periode ini dan sudah <b>disetujui</b> atau <b>dicairkan</b>,
        ditambah yang <b>dicatat HR</b> langsung. Yang masih menunggu atau ditolak tidak ikut.
      </div>
      {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 8 }}>{error}</div>}
      <div style={{ display: "flex", gap: 8, marginTop: 12, alignItems: "center", flexWrap: "wrap" }}>
        <button className="btn-rust" disabled={busy || !picked} onClick={download}
                style={{ display: "flex", alignItems: "center", gap: 6 }}>
          {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Download size={15} />} Unduh Excel
        </button>
        <button className="btn-ghost" onClick={onClose}>Tutup</button>
        <span style={{ fontSize: 12.5, color: "var(--steel)" }}>Tanpa gaji, NIK, atau nomor rekening.</span>
      </div>
    </div>
  );
}
