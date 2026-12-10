"use client";
// =============================================================================
// /dashboard/panduan — the office manual (G30-2, 10 Des 2026). One page, all chapters, a contents list on the left;
// "#kasbon" etc. jump to a chapter or sub-heading (the "Panduan" pill on busy pages links here). The "Di perusahaan
// Anda" boxes read this company's settings. Cetak / simpan PDF: the browser's print, sidebar and contents left out.
// G30-3: jump to #id only after the settings have loaded (the yellow boxes change height while loading), and the
// boxes say "Memuat…" until then instead of "belum bisa dimuat".
// =============================================================================
import { ChapterView, visible } from "@/components/guide/Guide";
import { KasbonRulesJson, kasbonRules } from "@/lib/api/kasbon";
import { PayrollSettings, payrollApi } from "@/lib/api/payroll";
import { todayISO } from "@/lib/format";
import { OFFICE_CHAPTERS, OfficeCtx } from "@/lib/guide/officeChapters";
import { Printer } from "lucide-react";
import { useEffect, useState } from "react";

export default function PanduanPage() {
  const [s, setS] = useState<PayrollSettings | null>(null);
  const [kasbon, setKasbon] = useState<KasbonRulesJson | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let live = true;
    payrollApi.settings()
      .then((x) => { if (live) { setS(x); setKasbon(kasbonRules(x.kasbon_requests)); } })
      .catch(() => { if (live) { setS(null); setKasbon(null); } })   // the boxes say "belum bisa dimuat"; the text still reads
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);
  useEffect(() => {                                            // opened with #id: scroll there once the page has its final height
    if (loading) return;
    const id = decodeURIComponent(window.location.hash.slice(1));
    if (id) requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView());
  }, [loading]);
  const ctx: OfficeCtx = { s, kasbon, today: todayISO(), loading };
  const chapters = visible(OFFICE_CHAPTERS, ctx);

  return (
    <div style={{ display: "flex", gap: 32, alignItems: "flex-start" }}>
      <nav aria-label="Daftar isi" className="no-print"
           style={{ position: "sticky", top: 24, width: 210, flexShrink: 0, fontSize: 13.5 }}>
        <div className="label" style={{ marginBottom: 8 }}>Daftar isi</div>
        {chapters.map((c, i) => (
          <a key={c.id} href={`#${c.id}`} style={{ display: "block", padding: "5px 0", color: "var(--midnight)", textDecoration: "none" }}>
            {i + 1}. {c.title}
          </a>
        ))}
        <button className="btn-ghost" onClick={() => window.print()}
                style={{ marginTop: 14, padding: "6px 12px", fontSize: 13, display: "inline-flex", alignItems: "center", gap: 6 }}>
          <Printer size={14} /> Cetak / simpan PDF
        </button>
      </nav>
      <div style={{ flex: 1, minWidth: 0, maxWidth: 760 }}>
        <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Panduan SeeGaji</h1>
        <p style={{ color: "var(--steel)", margin: "0 0 22px", fontSize: 14 }}>
          Untuk HR, finance dan admin. Kotak kuning <b>Di perusahaan Anda</b> berisi aturan perusahaan Anda sendiri, langsung dari Pengaturan.
          Panduan untuk karyawan dan atasan ada di HP mereka (Absen → Panduan).
        </p>
        {chapters.map((c, i) => <ChapterView key={c.id} c={c} ctx={ctx} n={i + 1} />)}
      </div>
    </div>
  );
}
