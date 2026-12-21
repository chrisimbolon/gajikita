"use client";
// =============================================================================
// Pengaturan payroll → "Pengajuan kasbon dari HP" (G29-3, 9 Des 2026). Edits PayrollSettings.kasbon_requests;
// the server checks it (backend kasbon_rules.parse) when the page is saved. Every value has a safe default, so
// the company's answers later are only this form.
// G37-K (21 Des 2026): "Batas pengajuan dari HP" (ask_until_day), next to the cut-off it must not be mixed up with.
// =============================================================================
import { KasbonRulesJson, kasbonRules } from "@/lib/api/kasbon";

const small: React.CSSProperties = { fontSize: 12, color: "var(--steel)", marginTop: 3 };
const onlyDigits = (t: string, max: number) => t.replace(/\D/g, "").slice(0, max);
const dotted = (t: string) => (t ? new Intl.NumberFormat("id-ID").format(Number(t)) : "");

export default function KasbonSettings({ value, onChange }: {
  value: Partial<KasbonRulesJson> | null | undefined; onChange: (v: KasbonRulesJson) => void;
}) {
  const v = kasbonRules(value);
  const set = (patch: Partial<KasbonRulesJson>) => onChange({ ...v, ...patch });
  const limitKind = v.limit?.kind ?? "";
  return (
    <>
      <label style={{ gridColumn: "1 / -1", display: "flex", alignItems: "center", gap: 8, fontWeight: 700 }}>
        <input type="checkbox" checked={v.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
        Karyawan bisa mengajukan kasbon dari HP
      </label>
      {v.enabled && (
        <>
          <label>
            <div className="label">Yang menyetujui</div>
            <select className="input" value={v.approver} style={{ width: "100%" }}
                    onChange={(e) => set({ approver: e.target.value as KasbonRulesJson["approver"] })}>
              <option value="hr">HR saja</option>
              <option value="atasan_hr">Atasan dulu, lalu HR</option>
            </select>
            <div style={small}>Atasan diatur di Karyawan. Yang tidak punya atasan langsung ke HR.</div>
          </label>
          <label>
            <div className="label">Batas kasbon sebulan</div>
            <div style={{ display: "flex", gap: 6 }}>
              <select className="input" value={limitKind} style={{ width: 150 }}
                      onChange={(e) => {
                        const k = e.target.value as "" | "rp" | "pct";
                        set({ limit: k ? { kind: k, value: k === "pct" ? "50" : "500000" } : null });
                      }}>
                <option value="">Tanpa batas</option>
                <option value="rp">Rupiah</option>
                <option value="pct">% gaji pokok</option>
              </select>
              {v.limit && (
                <input className="input" inputMode="numeric" style={{ flex: 1, minWidth: 0 }}
                       value={v.limit.kind === "rp" ? dotted(v.limit.value) : v.limit.value}
                       onChange={(e) => set({ limit: { kind: v.limit!.kind, value: onlyDigits(e.target.value, v.limit!.kind === "pct" ? 3 : 9) } })} />
              )}
            </div>
            <div style={small}>Per orang, untuk kasbon yang dipotong di gaji bulan yang sama. Cicilan tidak dihitung.</div>
            {v.limit && (                                                                                 /* G29-4 */
              <select className="input" value={v.above_limit} style={{ width: "100%", marginTop: 6 }}
                      onChange={(e) => set({ above_limit: e.target.value as KasbonRulesJson["above_limit"] })}>
                <option value="special">Di atas batas: boleh diajukan, perlu persetujuan khusus</option>
                <option value="block">Di atas batas: tidak bisa diajukan</option>
              </select>
            )}
          </label>
          <label>{/* G37-K: the phone's last day; not the same as the cut-off below */}
            <div className="label">Batas pengajuan dari HP</div>
            <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13.5 }}>
              sampai tanggal
              <input className="input" inputMode="numeric" placeholder="kosong" style={{ width: 70 }}
                     value={v.ask_until_day ?? ""}
                     onChange={(e) => { const d = onlyDigits(e.target.value, 2); set({ ask_until_day: d ? Number(d) : null }); }} />
              tiap periode
            </div>
            <div style={small}>Kosong = tidak ada batas. Lewat tanggal ini, hanya HR yang bisa mencatat kasbon / pinjaman.</div>
          </label>
          <label>
            <div className="label">Dicairkan setelah tanggal … masuk gaji bulan berikutnya</div>
            <input className="input" inputMode="numeric" placeholder="kosong = ikut periode" style={{ width: "100%" }}
                   value={v.cutoff_day ?? ""} onChange={(e) => { const d = onlyDigits(e.target.value, 2); set({ cutoff_day: d ? Number(d) : null }); }} />
            <div style={small}>Mis. 20: uang yang diserahkan tanggal 21–25 dipotong di gajian berikutnya.</div>
          </label>
          <label>
            <div className="label">Pinjaman cicilan dari HP</div>
            <select className="input" value={v.installment ? "yes" : "no"} style={{ width: "100%" }}
                    onChange={(e) => set({ installment: e.target.value === "yes" })}>
              <option value="no">Tidak, cicilan lewat HR</option>
              <option value="yes">Boleh diajukan dari HP</option>
            </select>
            {v.installment && (
              <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 6, fontSize: 13 }}>
                paling lama
                <input className="input" inputMode="numeric" style={{ width: 70 }} value={v.max_months}
                       onChange={(e) => set({ max_months: Number(onlyDigits(e.target.value, 2)) || 0 })} /> bulan
              </div>
            )}
          </label>
        </>
      )}
    </>
  );
}
