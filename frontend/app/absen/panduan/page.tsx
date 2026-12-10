"use client";
// =============================================================================
// /absen/panduan — the worker's guide on the phone (G30-2, 10 Des 2026). Short chapters; the kasbon box reads
// this company's kasbon rules from the worker's own kasbon screen. No pay anywhere.
// G30-3: "Untuk atasan" shows only on an atasan's phone (the same is_atasan the Lembur page uses); the two reads
// run side by side and either may fail without hiding the rest. #id jumps after loading.
// =============================================================================
import { ChapterView, visible } from "@/components/guide/Guide";
import { KasbonHome, kasbonApi } from "@/lib/api/kasbon";
import { teamOvertimeApi } from "@/lib/api/teamOvertime";
import { tokenStorage } from "@/lib/auth";
import { WORKER_CHAPTERS, WorkerCtx } from "@/lib/guide/workerChapters";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

export default function WorkerPanduanPage() {
  const [kasbon, setKasbon] = useState<KasbonHome | null>(null);
  const [isAtasan, setIsAtasan] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/absen/masuk"; return; }
    let live = true;
    Promise.allSettled([kasbonApi.home(), teamOvertimeApi.brief()]).then(([k, b]) => {
      if (!live) return;
      setKasbon(k.status === "fulfilled" ? k.value : null);
      setIsAtasan(b.status === "fulfilled" && !!b.value.is_atasan);
      setLoading(false);
    });
    return () => { live = false; };
  }, []);
  useEffect(() => {
    if (loading) return;
    const id = decodeURIComponent(window.location.hash.slice(1));
    if (id) requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView());
  }, [loading]);
  const ctx: WorkerCtx = { kasbon, loading, isAtasan };
  const chapters = visible(WORKER_CHAPTERS, ctx);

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
        {chapters.map((c, i) => (
          <a key={c.id} href={`#${c.id}`} style={{ display: "block", padding: "4px 0", color: "var(--midnight)", textDecoration: "none" }}>
            {i + 1}. {c.title}
          </a>
        ))}
      </div>
      <div className="card" style={{ padding: 16 }}>
        {chapters.map((c, i) => <ChapterView key={c.id} c={c} ctx={ctx} n={i + 1} />)}
      </div>
    </div>
  );
}
