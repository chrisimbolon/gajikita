"use client";
// =============================================================================
// G36-8 (21 Des 2026) — Siap gajian?: "Pengajuan dari HP karyawan", one card for what workers asked from their phones in
// this period: lupa finger (G25-5b-2), izin terlambat (G25-5b-3) and tugas luar (G25-3b), from checklist.build().
//
// Colour rule of the page: Marigold = HR must act, red = a problem, BLUE = information that is already settled (the
// atasan decided, SeeGaji counted it). So this card is blue; inside it green = approved, amber = still waiting for the
// atasan (not counted yet). One row per kind with its counts; "Lihat" opens that kind's list and its rule sentence.
// No row for a kind without requests; no card at all when the period has none. Reading only: nothing is decided here.
// =============================================================================
import type { Checklist } from "@/lib/api/checklist";
import { dmy } from "@/lib/format";
import { ChevronDown, ChevronUp, Smartphone } from "lucide-react";
import { useState, type ReactNode } from "react";

type Kind = "forgot" | "late" | "duty";
interface Row { key: string; name: string; when: string; what: string; reason: string; status: string; text: string }

const td: React.CSSProperties = { padding: "6px 8px", borderTop: "1px solid var(--info-line)", verticalAlign: "top" };
const chip = (tone: "ok" | "wait", text: string) => (
  <span style={{ borderRadius: 99, padding: "2px 10px", fontSize: 12.5, fontWeight: 700, whiteSpace: "nowrap",
                 background: tone === "ok" ? "var(--workshop-lt)" : "var(--hazard-light)",
                 color: tone === "ok" ? "var(--workshop)" : "var(--marigold-ink)" }}>{text}</span>
);
const statusText = (status: string, text: string, atasan?: string) => (
  <span style={{ color: status === "approved" ? "var(--workshop)" : "var(--hazard-dark)" }}>{text}{atasan ? ` · ${atasan}` : ""}</span>
);

export default function PhoneRequestsCard({ data }: { data: Checklist }) {
  const [open, setOpen] = useState<Kind | null>(null);
  const f = data.forgot, l = data.late_permits, d = data.duty;
  const kinds: { kind: Kind; label: string; chips: ReactNode[]; rule: string; rows: Row[] }[] = [];

  if (f && f.rows.length) kinds.push({
    kind: "forgot", label: "Lupa finger",
    chips: [f.approved ? chip("ok", `${f.approved} disetujui`) : null, f.waiting ? chip("wait", `${f.waiting} menunggu atasan`) : null],
    rule: "Disetujui = tap ditambahkan dengan sumber \"Lupa finger\"; HR tetap bisa mengoreksi jamnya di Absensi. "
        + "Sampai disetujui, hari itu dihitung tap sekali.",
    rows: f.rows.map((r) => ({ key: r.id, name: r.employee.full_name, when: dmy(r.date),
                               what: `${r.kind_label} ${r.time}${r.next_day ? ` (besok, ${r.tap_day})` : ""}`, reason: r.reason,
                               status: r.status, text: r.status_text + (r.atasan ? ` · ${r.atasan}` : "") })),
  });
  if (l && l.rows.length) kinds.push({
    kind: "late", label: "Izin terlambat",
    chips: [l.approved ? chip("ok", `${l.approved} disetujui`) : null, l.waiting ? chip("wait", `${l.waiting} menunggu atasan`) : null],
    rule: "Datang sampai jam izin = tanpa potongan ½ / 1 hari"
        + (data.rules.late_permit_fine === false ? " dan tanpa denda per menit." : "; denda per menit tetap.")
        + " Yang menunggu atasan belum dihitung.",
    rows: l.rows.map((r) => ({ key: r.id, name: r.employee.full_name, when: dmy(r.date), what: `s/d ${r.until}`,
                               reason: r.reason, status: r.status, text: r.status_text + (r.atasan ? ` · ${r.atasan}` : "") })),
  });
  if (d && d.rows.length) kinds.push({
    kind: "duty", label: "Tugas luar",
    chips: [d.approved_days ? chip("ok", `${d.approved_days} hari disetujui`) : null,
            d.waiting_days ? chip("wait", `${d.waiting_days} hari menunggu atasan`) : null],
    rule: "Disetujui = hari itu dihitung hadir, tanpa lembur. Sampai disetujui, hari itu dihitung seperti tapnya.",
    rows: d.rows.map((r) => ({ key: r.id, name: r.employee.full_name,
                               when: r.end !== r.start ? `${dmy(r.start)} s/d ${dmy(r.end)}` : dmy(r.start),
                               what: `${r.days} hari`, reason: r.task, status: r.status,
                               text: r.status_text + (r.atasan ? ` · ${r.atasan}` : "") })),
  });
  if (!kinds.length) return null;

  return (
    <section aria-label="Pengajuan dari HP karyawan"
             style={{ background: "var(--info-soft)", border: "1px solid var(--info-line)", borderLeft: "4px solid var(--action)",
                      borderRadius: 14, padding: "12px 16px 6px", marginBottom: 12 }}>
      <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 6 }}>
        <span aria-hidden="true" style={{ width: 30, height: 30, borderRadius: 8, background: "var(--action)", color: "#FFFFFF",
                                          display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
          <Smartphone size={17} /></span>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 700, fontSize: 15.5 }}>Pengajuan dari HP karyawan</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Sudah dihitung di langkah di bawah. Yang menunggu atasan belum dihitung.</div>
        </div>
      </div>
      {kinds.map((k) => {
        const isOpen = open === k.kind;
        return (
          <div key={k.kind} style={{ borderTop: "1px solid var(--info-line)" }}>
            <button type="button" onClick={() => setOpen(isOpen ? null : k.kind)} aria-expanded={isOpen}
                    aria-controls={`hp-${k.kind}`}
                    style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, width: "100%", background: "none",
                             border: "none", padding: "9px 2px", font: "inherit", color: "inherit", textAlign: "left", cursor: "pointer" }}>
              <b style={{ fontSize: 14, minWidth: 118 }}>{k.label}</b>
              {k.chips.filter(Boolean).map((c, i) => <span key={i}>{c}</span>)}
              <span style={{ marginLeft: "auto", color: "var(--action)", fontWeight: 700, fontSize: 13.5, display: "inline-flex",
                             alignItems: "center", gap: 2 }}>
                {isOpen ? <>Tutup <ChevronUp size={15} /></> : <>Lihat <ChevronDown size={15} /></>}
              </span>
            </button>
            <div id={`hp-${k.kind}`} hidden={!isOpen}>
              <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "0 2px 6px" }}>{k.rule}</div>
              <div className="table-scroll" style={{ marginBottom: 8 }}>
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13.5 }}>
                  <tbody>
                    {k.rows.map((r) => (
                      <tr key={r.key}>
                        <td style={{ ...td, paddingLeft: 2, fontWeight: 600 }}>{r.name}</td>
                        <td style={{ ...td, whiteSpace: "nowrap" }}>{r.when}</td>
                        <td style={{ ...td, whiteSpace: "nowrap" }}>{r.what}</td>
                        <td style={{ ...td, color: "var(--steel)" }}>{r.reason}</td>
                        <td style={{ ...td, paddingRight: 2 }}>{statusText(r.status, r.text)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        );
      })}
    </section>
  );
}
