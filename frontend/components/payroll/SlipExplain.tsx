"use client";
// =============================================================================
// === frontend/components/payroll/SlipExplain.tsx ===
// G49b (30 Des 2026): the slip on the phone explains itself. <SlipLines> = the lines of the slip, each with one short
// hint and tappable; <SlipPartView> = one line: how it is calculated, its dates, the dates that did not count and why.
// Everything comes ready made from backend payroll/slip_explain.py (kept when the payroll was locked): nothing is
// calculated here. A slip without it (locked before G49) looks and works as before: `parts` is null.
// =============================================================================
import { rp } from "@/components/payroll/SlipPaper";
import type { SlipPart } from "@/lib/api/phoneSlips";
import { ArrowLeft, ChevronRight } from "lucide-react";

const HIDDEN = "••••";
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)", lineHeight: 1.45 };
const head: React.CSSProperties = { fontSize: 11, fontWeight: 800, letterSpacing: ".08em", color: "var(--steel)" };

/** «Sembunyikan»: rupiah inside a sentence is hidden too ("4 kali × Rp 15.000" -> "4 kali × Rp ••••"). */
export const maskText = (text: string, hide: boolean) => (hide ? text.replace(/Rp [\d.]+/g, `Rp ${HIDDEN}`) : text);

export function SlipLines({ title, rows, parts, minus, hide, onOpen }: {
  title: string; rows: { label: string; amount: string }[]; parts: SlipPart[] | null; minus?: boolean; hide: boolean;
  onOpen: (index: number) => void;
}) {
  return (
    <>
      <div style={{ ...head, marginTop: 12 }}>{title}</div>
      {rows.length === 0 && <div style={small}>-</div>}
      {rows.map((l, i) => {
        const part = parts?.[i];
        const amount = hide ? HIDDEN : `${minus ? "-" : ""}${rp(l.amount)}`;
        const line: React.CSSProperties = { display: "flex", justifyContent: "space-between", gap: 10, fontSize: 14, borderBottom: "1px dashed #E3E9EE" };
        if (!part) return (
          <div key={i} style={{ ...line, padding: "5px 0" }}>
            <span>{l.label}</span><span className="mono" style={{ whiteSpace: "nowrap" }}>{amount}</span>
          </div>
        );
        return (
          <button key={i} onClick={() => onOpen(i)} aria-label={`${l.label}: lihat dasarnya`}
                  style={{ ...line, width: "100%", minHeight: 48, alignItems: "center", padding: "7px 0", background: "none", borderWidth: "0 0 1px",
                           textAlign: "left", color: "inherit", font: "inherit", fontSize: 14, cursor: "pointer" }}>
            <span style={{ flexGrow: 1, minWidth: 0 }}>
              {l.label}
              {part.hint && <span style={{ ...small, display: "block", fontSize: 12.5 }}>{maskText(part.hint, hide)}</span>}
            </span>
            <span className="mono" style={{ whiteSpace: "nowrap" }}>{amount}</span>
            <ChevronRight size={16} style={{ color: "var(--action)", flexShrink: 0 }} />
          </button>
        );
      })}
    </>
  );
}

export function SlipPartView({ part, slipName, period, minus, absent, hide, onBack }: {
  part: SlipPart; slipName: string; period: string; minus: boolean; absent: boolean; hide: boolean; onBack: () => void;
}) {
  const dates = part.rows.length > 0 || part.off.length > 0;
  return (
    <div className="slip-screen">
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <button onClick={onBack} style={{ background: "none", border: "none", padding: 0, color: "#FFFFFF", fontSize: 13.5, fontWeight: 600,
                                          display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
          <ArrowLeft size={16} /> {slipName}
        </button>
        <div style={{ fontSize: 21, fontWeight: 800, marginTop: 10, lineHeight: 1.25 }}>{maskText(part.label, hide)}</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{period}</div>
      </div>
      <div className="card" style={{ padding: 14 }}>
        <div className="mono" style={{ fontSize: 23, fontWeight: 800, color: "var(--midnight)" }}>
          {absent ? "Tidak ada bulan ini" : `${minus ? "-" : ""}Rp ${hide ? "••••••" : rp(part.amount)}`}
        </div>
        {part.calc && (
          <div style={{ background: "#EAF2F8", color: "#123E78", borderRadius: 10, padding: "9px 12px", marginTop: 8, fontSize: 14, fontWeight: 700 }}>
            {maskText(part.calc, hide)}
          </div>
        )}
        {part.rows.map((r, i) => (
          <div key={i} style={{ padding: "10px 0", borderBottom: "1px solid #E3E9EE" }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 10, fontSize: 14, fontWeight: 700 }}>
              <span>{r.day}</span>
              <span style={{ textAlign: "right" }}>{r.value}{r.amount !== null && <> · <span className="mono">{hide ? HIDDEN : rp(r.amount)}</span></>}</span>
            </div>
            {r.text && <div style={small}>{r.text}</div>}
          </div>
        ))}
        {part.off.length > 0 && (
          <>
            <div style={{ ...head, marginTop: 16 }}>TIDAK DIHITUNG</div>
            {part.off.map((r, i) => (
              <div key={i} style={{ padding: "10px 0", borderBottom: "1px solid #E3E9EE" }}>
                <div style={{ fontSize: 14, fontWeight: 700, color: "var(--steel)" }}>{r.day}</div>
                <div style={small}>{r.text}</div>
              </div>
            ))}
          </>
        )}
        {part.rule && (
          <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 12px", marginTop: 12, fontSize: 13, lineHeight: 1.5 }}>
            {maskText(part.rule, hide)}
          </div>
        )}
        {dates && (
          <div style={{ background: "#FDF0D9", color: "#6B3E00", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13, lineHeight: 1.5 }}>
            Ada yang tidak cocok? Sebutkan <b>tanggalnya</b> ke HR, supaya bisa langsung dicek.
          </div>
        )}
      </div>
      <button className="btn-ghost" onClick={onBack} style={{ width: "100%", justifyContent: "center", display: "flex", alignItems: "center", gap: 6, marginTop: 12 }}>
        <ArrowLeft size={15} /> Kembali ke slip
      </button>
    </div>
  );
}
