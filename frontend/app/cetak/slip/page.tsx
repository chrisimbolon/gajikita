"use client";
// =============================================================================
// /cetak/slip?run=<id>[&line=<id>] — printable pay slips (G8b part 2, 1 Nov 2026).
//
//   The layout follows the slip HR already uses (PT DKCB's): company and period at the top,
//   PENERIMAAN, PENGURANGAN, TOTAL DITERIMA KARYAWAN, then SISA PINJAMAN / SISA CUTI and
//   the two signatures. One slip per A5 page. "Cetak / Simpan PDF" uses the browser's print
//   dialog, where "Save as PDF" makes the PDF. A draft run prints a DRAFT mark on every slip.
//   No sidebar on purpose: this page is made to be printed.
//   G33-1 (16 Des 2026): the top (logo, company, period) is components/payroll/SlipTop.tsx, shared with the example
//   in Profil perusahaan, so what that page shows is what prints.
// =============================================================================
import SlipPaper, { SLIP_PAPER_CSS } from "@/components/payroll/SlipPaper";                        // G42: shared with the phone
import { readErrors } from "@/lib/api/hr";
import { SlipBook, payrollApi } from "@/lib/api/payroll";
import { tokenStorage } from "@/lib/auth";
import { Loader2, Printer } from "lucide-react";
import { useEffect, useState } from "react";

// G33-1: 2 mm less margin above and below, which is the height a logo adds: a slip that fitted on its page still fits.
// G9b: A5 = one slip per page (as before); A4 = two slips side by side on A4 landscape, cut in the middle.
const PAGE_CSS = {
  a5: "@page { size: A5 portrait; margin: 7mm 9mm; }",
  a4: "@page { size: A4 landscape; margin: 6mm 8mm; } .sheet { gap: 10mm; } .slip { width: 133mm; }",
};
type Layout = keyof typeof PAGE_CSS;
const LAYOUT_KEY = "gajikita.slip.layout";

export default function SlipPrintPage() {
  const [book, setBook] = useState<SlipBook | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [layout, setLayoutState] = useState<Layout>("a5");
  useEffect(() => {
    try { if (localStorage.getItem(LAYOUT_KEY) === "a4") setLayoutState("a4"); } catch { /* no storage: keep A5 */ }
  }, []);
  const setLayout = (l: Layout) => {
    setLayoutState(l);
    try { localStorage.setItem(LAYOUT_KEY, l); } catch { /* fine */ }
  };

  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/login"; return; }
    const q = new URLSearchParams(window.location.search);
    const run = q.get("run");
    if (!run) { setError("Payroll tidak ditemukan."); return; }
    payrollApi.slips(run, q.get("line") ?? undefined).then(setBook).catch((err) => setError(readErrors(err).summary));
  }, []);

  if (error) return <div style={{ padding: 24, color: "var(--danger)" }}>{error}</div>;
  if (!book) return <div style={{ padding: 24 }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>;

  const per = layout === "a4" ? 2 : 1;
  const sheets: SlipBook["slips"][] = [];
  for (let i = 0; i < book.slips.length; i += per) sheets.push(book.slips.slice(i, i + per));

  return (
    <div className="slip-page" style={{ background: "var(--paper)", minHeight: "100vh", padding: "16px 0" }}>
      <style>{SLIP_PAPER_CSS + PAGE_CSS[layout]}</style>
      <div className="no-print" style={{ maxWidth: 640, margin: "0 auto 14px", display: "flex", alignItems: "center", gap: 10, padding: "0 12px" }}>
        <div style={{ flexGrow: 1 }}>
          <div style={{ fontWeight: 800, color: "var(--midnight)" }}>Slip gaji · {book.run.name}</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>
            {book.slips.length} slip{book.run.draft ? " · DRAFT (payroll belum dikunci)" : ""}. Pilih "Save as PDF" di dialog cetak untuk membuat PDF.
          </div>
        </div>
        <div style={{ display: "inline-flex", border: "1px solid var(--line)", borderRadius: 8, overflow: "hidden" }}>
          {([["a5", "A5 · 1 slip"], ["a4", "A4 · 2 slip"]] as const).map(([k, label]) => (
            <button key={k} onClick={() => setLayout(k)} style={{ padding: "6px 10px", fontSize: 13, fontWeight: 700, border: "none",
                    whiteSpace: "nowrap", background: layout === k ? "var(--midnight-soft)" : "#fff",
                    color: layout === k ? "var(--midnight)" : "var(--steel)" }}>{label}</button>
          ))}
        </div>
        <button className="btn-rust" onClick={() => window.print()} style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <Printer size={15} /> Cetak / Simpan PDF
        </button>
      </div>

      {sheets.map((group, gi) => (
        <div key={gi} className="sheet">
      {group.map((s) => <SlipPaper key={s.line_id} book={book} slip={s} />)}
        </div>
      ))}
    </div>
  );
}
