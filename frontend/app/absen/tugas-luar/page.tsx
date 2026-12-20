"use client";
// =============================================================================
// /absen/tugas-luar — tugas luar (DL) on the phone, its own page (G36-2, 19 Des 2026). It used to sit inside Lembur,
// where a worker who had been shopping for parts never looked. The worker asks (MyDL), his atasan decides (TeamDL).
// ?date=YYYY-MM-DD: opened from a day on the home calendar, with that day filled in.
// Same data as the Lembur page (GET /api/worker/overtime/), backend apps/attendance/team_dl.py.
// =============================================================================
import MyDL from "@/components/MyDL";
import TeamDL from "@/components/TeamDL";
import { OvertimeHome, teamOvertimeApi } from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { ArrowLeft, Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }

export default function TugasLuarPage() {
  const [home, setHome] = useState<OvertimeHome | null>(null);
  const [date, setDate] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);

  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/absen/masuk"; return; }
    const d = new URLSearchParams(window.location.search).get("date");
    teamOvertimeApi.home()
      .then((h) => { setDate(d && /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : null); setHome(h); })
      .catch((err) => setNotice({ tone: "error", text: errorMessage(err, "Data tugas luar tidak bisa dimuat. Periksa sinyal.") }));
  }, []);

  const done = (h: OvertimeHome) => {
    setHome(h);
    if (h.message) setNotice({ tone: "ok", text: h.message });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  if (!home) {
    return (
      <div style={{ paddingTop: 80, textAlign: "center", color: "var(--steel)" }}>
        {notice ? notice.text : <Loader2 size={22} style={{ animation: "spin 1s linear infinite" }} />}
        <div style={{ marginTop: 16 }}><Link href="/absen">Kembali ke absen</Link></div>
      </div>
    );
  }
  const waiting = (home.team?.dl?.waiting ?? []).filter((r) => r.can_decide).length;

  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Tugas luar (DL)</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{home.employee.full_name}{home.atasan ? ` · atasan: ${home.atasan}` : ""}</div>
        {waiting > 0 && (
          <div style={{ marginTop: 12, background: "rgba(255,255,255,0.10)", borderRadius: 10, padding: "10px 12px", fontSize: 14 }}>
            <b style={{ color: "var(--marigold)" }}>{waiting}</b> pengajuan tim menunggu Anda
          </div>
        )}
      </div>

      {notice && (
        <div role="status" style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "var(--danger-light)",
                      color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 6, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {home.team && (
        <div className="card" style={{ padding: 16, marginBottom: 14 }}><TeamDL home={home} onDone={done} /></div>
      )}
      <MyDL home={home} onDone={done} date={date} />
    </div>
  );
}
