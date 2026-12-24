"use client";
// =============================================================================
// === frontend/components/payroll/PhoneSlipCard.tsx ===
// G42 (24 Des 2026): on the payroll page, the slip of this payroll on the workers' phones: since when (or why not),
// how many opened it, how many have no phone login (they keep the printed slip).
// =============================================================================
import { HrPhoneSlips, phoneSlipsApi } from "@/lib/api/phoneSlips";
import { Smartphone } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

const when = (iso: string) => new Date(iso).toLocaleString("id-ID", { timeZone: "Asia/Jakarta", day: "numeric", month: "short",
                                                                   year: "numeric", hour: "2-digit", minute: "2-digit" });

export default function PhoneSlipCard({ runId, locked }: { runId: string; locked: boolean }) {
  const [d, setD] = useState<HrPhoneSlips | null>(null);
  useEffect(() => { phoneSlipsApi.hr(runId).then(setD).catch(() => setD(null)); }, [runId, locked]);
  if (!d) return null;
  const box = { borderRadius: 10, padding: "8px 12px", background: "var(--paper)" } as const;
  return (
    <div className="card" style={{ padding: 14, marginBottom: 14, display: "flex", gap: 14, alignItems: "flex-start", flexWrap: "wrap" }}>
      <Smartphone size={20} style={{ color: "var(--midnight)", marginTop: 2 }} />
      <div style={{ flex: "1 1 260px", minWidth: 0 }}>
        <div style={{ fontWeight: 800, color: "var(--midnight)" }}>Slip di HP</div>
        <div style={{ fontSize: 13.5, color: "var(--ink-soft)" }}>
          {!d.enabled ? <>Tidak aktif. Atur di <Link href="/dashboard/payroll/pengaturan">Pengaturan payroll</Link> → Slip gaji di HP.</>
            : !d.listed ? "Payroll ini lebih lama dari bulan mulai slip di HP; slipnya tidak tampil."
            : !d.locked ? "Muncul di HP setelah payroll ini dikunci."
            : d.visible ? <>Tampil di HP sejak <b>{d.opens_at ? when(d.opens_at) : "-"}</b>.</>
            : <>Muncul di HP pada <b>{d.opens_at ? when(d.opens_at) : "-"}</b>.</>}
        </div>
        {d.enabled && <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 2 }}>{d.rules}</div>}
      </div>
      {d.enabled && d.listed && d.locked && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <div style={{ ...box, background: "var(--workshop-lt)", color: "#1E6B44" }}>
            <div style={{ fontSize: 11.5, fontWeight: 700 }}>SUDAH MEMBUKA</div><b style={{ fontSize: 18 }}>{d.opened}</b>
          </div>
          <div style={box}>
            <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--steel)" }}>BELUM PUNYA LOGIN HP</div>
            <b style={{ fontSize: 18 }}>{d.people - d.with_login}</b>
            <div style={{ fontSize: 11.5, color: "var(--steel)" }}>tetap dapat slip cetak</div>
          </div>
        </div>
      )}
    </div>
  );
}
