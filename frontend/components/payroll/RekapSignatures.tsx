"use client";
// =============================================================================
// === frontend/components/payroll/RekapSignatures.tsx ===
// G43-3b (26 Des 2026): «Tanda tangan di Cetak rekapan» on Pengaturan payroll → Tarif per satuan (backend
// payroll/rekap_signatures.py, G43-3a). Up to 4 boxes: judul (required), nama and jabatan (optional; an empty name
// prints a line to write it by hand). Printed under Produksi → Per karyawan and at the bottom of its Excel.
// No boxes = no signatures, as before. Paper only: nothing is calculated from it.
// =============================================================================
export interface SignatureBox { title: string; name: string; role: string }
const MAX = 4;
const DKCB_LIKE: SignatureBox[] = [
  { title: "Dicatat oleh", name: "", role: "Lapangan" },
  { title: "Diperiksa oleh", name: "", role: "Pengawas" },
  { title: "Diketahui oleh", name: "", role: "HR Manager" },
];

export default function RekapSignatures({ value, onChange }: { value: SignatureBox[] | undefined; onChange: (v: SignatureBox[]) => void }) {
  const boxes = value ?? [];
  const put = (i: number, patch: Partial<SignatureBox>) => onChange(boxes.map((b, j) => (j === i ? { ...b, ...patch } : b)));
  const cell = { padding: "5px 8px", fontSize: 13 } as const;
  return (
    <div style={{ borderTop: "1px solid var(--line)", marginTop: 14, paddingTop: 12 }}>
      <div style={{ fontWeight: 700, fontSize: 14 }}>Tanda tangan di «Cetak rekapan»</div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "2px 0 8px", lineHeight: 1.5 }}>
        Kotak tanda tangan di bawah rekapan Produksi → Per karyawan (kertas dan Excel). Nama kosong = garis untuk ditulis tangan.
        Tanpa kotak = tanpa tanda tangan.
      </div>
      {boxes.length === 0 ? (
        <button type="button" className="btn-ghost" onClick={() => onChange(DKCB_LIKE)}>+ Pakai 3 kotak (Dicatat, Diperiksa, Diketahui)</button>
      ) : (<>
        <table style={{ borderCollapse: "collapse", fontSize: 13, width: "100%", maxWidth: 640 }}>
          <thead><tr style={{ color: "var(--steel)", fontSize: 11, textAlign: "left" }}>
            <th style={{ padding: 4 }}>JUDUL</th><th style={{ padding: 4 }}>NAMA (boleh kosong)</th><th style={{ padding: 4 }}>JABATAN</th><th />
          </tr></thead>
          <tbody>
            {boxes.map((b, i) => (
              <tr key={i}>
                <td style={{ padding: 4 }}><input className="input" style={cell} maxLength={40} aria-label={`Judul kotak ${i + 1}`}
                                                  value={b.title} placeholder="Diperiksa oleh" onChange={(e) => put(i, { title: e.target.value })} /></td>
                <td style={{ padding: 4 }}><input className="input" style={cell} maxLength={60} aria-label={`Nama kotak ${i + 1}`}
                                                  value={b.name} placeholder="mis. Joko" onChange={(e) => put(i, { name: e.target.value })} /></td>
                <td style={{ padding: 4 }}><input className="input" style={cell} maxLength={40} aria-label={`Jabatan kotak ${i + 1}`}
                                                  value={b.role} placeholder="Pengawas" onChange={(e) => put(i, { role: e.target.value })} /></td>
                <td style={{ padding: 4 }}><button type="button" className="btn-ghost" style={{ padding: "5px 9px", fontSize: 12.5 }}
                                                   onClick={() => onChange(boxes.filter((_, j) => j !== i))}>Hapus</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        {boxes.length < MAX && (
          <button type="button" className="btn-ghost" style={{ marginTop: 6, padding: "6px 11px", fontSize: 12.5 }}
                  onClick={() => onChange([...boxes, { title: "", name: "", role: "" }])}>+ Tambah kotak</button>
        )}
      </>)}
    </div>
  );
}

/** The boxes under the rekapan. Shown on screen too, so HR sees exactly what «Cetak rekapan» will print. */
export function SignatureRow({ boxes }: { boxes: SignatureBox[] }) {
  if (!boxes.length) return null;
  return (
    <div style={{ display: "flex", gap: 12, marginTop: 22, breakInside: "avoid", pageBreakInside: "avoid" }}>
      {boxes.map((b, i) => (
        <div key={i} style={{ flex: 1, textAlign: "center", fontSize: 12.5 }}>
          <div>{b.title}</div>
          <div style={{ height: 58 }} />
          <div style={{ borderTop: "1px solid #333", margin: "0 14px", paddingTop: 4, fontWeight: b.name ? 700 : 400,
                        color: b.name ? "inherit" : "#999" }}>
            {b.name || "(.................................)"}
          </div>
          <div style={{ color: "#555" }}>{b.role}</div>
        </div>
      ))}
    </div>
  );
}
