"use client";
// =============================================================================
// /absen/panduan — the worker's guide on the phone (G30-2, 10 Des 2026). Short chapters; the kasbon box reads
// this company's kasbon rules from the worker's own kasbon screen. No pay anywhere.
// =============================================================================
import { ChapterView } from "@/components/guide/Guide";
import { KasbonHome, kasbonApi } from "@/lib/api/kasbon";
import { tokenStorage } from "@/lib/auth";
import { WORKER_CHAPTERS } from "@/lib/guide/workerChapters";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

export default function WorkerPanduanPage() {
  const [kasbon, setKasbon] = useState<KasbonHome | null>(null);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/absen/masuk"; return; }
    kasbonApi.home().then(setKasbon).catch(() => setKasbon(null));
  }, []);
  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Panduan</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>Cara memakai SeeGaji di HP</div>
      </div>
      <div className="card" style={{ padding: "12px 16px", marginBottom: 14, fontSize: 14 }}>
        {WORKER_CHAPTERS.map((c, i) => (
          <a key={c.id} href={`#${c.id}`} style={{ display: "block", padding: "4px 0", color: "var(--midnight)", textDecoration: "none" }}>
            {i + 1}. {c.title}
          </a>
        ))}
      </div>
      <div className="card" style={{ padding: 16 }}>
        {WORKER_CHAPTERS.map((c, i) => <ChapterView key={c.id} c={c} ctx={{ kasbon }} n={i + 1} />)}
      </div>
    </div>
  );
}
