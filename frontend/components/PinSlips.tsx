"use client";
// =============================================================================
// PinSlips — the PINs from "Aktifkan HP" (Karyawan, G25-0, 29 Nov 2026), shown ONCE.
// One slip per person (company, name, No. HP, PIN, how to log in), printed and handed over in person; never sent
// by WhatsApp. "Cetak" opens a clean window holding only the slips (so 30 people print over several pages, cut
// lines dashed) and prints it. Closing before printing asks first: the PINs can't be shown again (HR would make
// new ones with "PIN baru").
// =============================================================================
import { BulkPhoneResult } from "@/lib/api/hr";
import { KeyRound, Printer, X } from "lucide-react";
import { useState } from "react";

const ESC: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (s: string) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);

function sheetHtml(result: BulkPhoneResult, host: string): string {
  const slips = result.done.map((d) => `
    <div class="slip">
      <div class="co">${esc(result.company)} · SeeGaji</div>
      <div class="name">${esc(d.full_name)}</div>
      <div class="no">${esc(d.employee_no)}</div>
      <div class="row">No. HP: <b class="mono">${esc(d.login_phone)}</b></div>
      <div class="row">PIN: <b class="mono pin">${esc(d.pin)}</b></div>
      <div class="how">Buka <b>${esc(host)}/karyawan</b> di HP, login dengan No. HP dan PIN ini, lalu ganti PIN. Jangan berikan PIN ke orang lain.</div>
    </div>`).join("");
  return `<!doctype html><html lang="id"><head><meta charset="utf-8"><title>PIN login HP</title>
<style>
  @page { size: A4; margin: 10mm; }
  body { font-family: Arial, Helvetica, sans-serif; color: #111; margin: 0; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6mm; }
  .slip { border: 1.5px dashed #777; border-radius: 6px; padding: 4mm 5mm; break-inside: avoid; page-break-inside: avoid; }
  .co { font-size: 9pt; text-transform: uppercase; letter-spacing: .04em; color: #555; }
  .name { font-size: 13pt; font-weight: 800; margin-top: 1mm; }
  .no { font-size: 9.5pt; color: #555; }
  .row { font-size: 11pt; margin-top: 1.5mm; }
  .mono { font-family: "Courier New", monospace; }
  .pin { font-size: 17pt; letter-spacing: .12em; }
  .how { font-size: 8.5pt; color: #333; margin-top: 2mm; line-height: 1.4; }
</style></head>
<body><div class="grid">${slips}</div>
<script>window.onload = function () { window.focus(); window.print(); };</script>
</body></html>`;
}

export default function PinSlips({ result, onClose }: { result: BulkPhoneResult; onClose: () => void }) {
  const [printed, setPrinted] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const host = typeof window !== "undefined" ? window.location.host : "seegaji.com";

  const close = () => {
    if (result.done.length > 0 && !printed
        && !window.confirm("PIN tidak bisa dilihat lagi setelah ditutup. Sudah dicetak atau dicatat?")) return;
    onClose();
  };
  const print = () => {
    const w = window.open("", "_blank", "width=900,height=700");
    if (!w) {
      setProblem("Browser memblokir jendela cetak. Izinkan pop-up untuk halaman ini, lalu klik Cetak lagi.");
      return;
    }
    w.document.open();
    w.document.write(sheetHtml(result, host));
    w.document.close();
    setPrinted(true);
    setProblem(null);
  };

  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(1,29,45,0.55)", zIndex: 60, overflowY: "auto", padding: "30px 16px" }}>
      <div className="card" style={{ maxWidth: 860, margin: "0 auto", padding: 20 }}>
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
          <div>
            <div style={{ fontWeight: 800, fontSize: 18, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
              <KeyRound size={18} /> PIN login HP
            </div>
            <div style={{ fontSize: 13.5, color: "var(--steel)", marginTop: 2 }}>{result.message}</div>
          </div>
          <button className="btn-ghost" onClick={close} aria-label="Tutup"><X size={16} /></button>
        </div>

        {result.done.length > 0 && (
          <div style={{ background: "#FFF4E0", color: "#7A4B00", borderRadius: 8, padding: "10px 14px", fontSize: 13.5, margin: "12px 0" }}>
            PIN hanya tampil <b>sekali</b>. Cetak sekarang dan berikan langsung ke karyawan, jangan lewat WhatsApp.
            Saat login pertama karyawan wajib mengganti PIN-nya.
          </div>
        )}

        {result.skipped.length > 0 && (
          <div style={{ fontSize: 13, margin: "10px 0" }}>
            <div style={{ fontWeight: 700, marginBottom: 4 }}>Dilewati ({result.skipped.length})</div>
            {result.skipped.map((s) => (
              <div key={s.id} style={{ color: "var(--steel)" }}>{s.full_name} ({s.employee_no}): {s.reason}</div>
            ))}
          </div>
        )}

        {result.done.length > 0 && (
          <table className="data-table" style={{ marginTop: 6 }}>
            <thead><tr><th>Nama</th><th>No.</th><th>No. HP</th><th>PIN</th></tr></thead>
            <tbody>
              {result.done.map((d) => (
                <tr key={d.id}>
                  <td style={{ fontWeight: 600 }}>{d.full_name}{d.reset ? <span style={{ color: "var(--steel)", fontWeight: 400 }}> · PIN baru</span> : ""}</td>
                  <td className="mono" style={{ fontSize: 13 }}>{d.employee_no}</td>
                  <td className="mono" style={{ fontSize: 13 }}>{d.login_phone}</td>
                  <td className="mono" style={{ fontWeight: 800, letterSpacing: "0.1em" }}>{d.pin}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {problem && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 10 }}>{problem}</div>}
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 14 }}>
          <button className="btn-ghost" onClick={close}>Tutup</button>
          {result.done.length > 0 && (
            <button className="btn-rust" onClick={print} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <Printer size={15} /> Cetak {result.done.length} slip
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
