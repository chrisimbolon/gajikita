"use client";
// =============================================================================
// === frontend/components/PhoneHome.tsx ===
// HR's home on a phone (G34-1, 17 Des 2026): on the laptop HR works, on the phone HR decides. First what waits for HR,
// then the payroll period, who is off today, and what ends soon. No "hadir hari ini" (machine taps come by file, later)
// and no rupiah. Every row opens the page its number comes from (backend attendance/phone_home.py).
// =============================================================================
import HolidayReminder from "@/components/HolidayReminder";                              // G45-5b
import { readErrors } from "@/lib/api/hr";
import { PhoneHomeData, phoneHomeApi } from "@/lib/api/phoneHome";
import { CheckCircle2, ChevronRight, Loader2 } from "lucide-react";
import Link from "next/link";
import { type CSSProperties, type ReactNode, useEffect, useState } from "react";

const MON = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const shortDate = (iso: string) => `${Number(iso.slice(8, 10))} ${MON[Number(iso.slice(5, 7)) - 1]}`;
const longDate = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat("id-ID", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year: "numeric" })
    .format(new Date(Date.UTC(y, m - 1, d)));
};
const closing = (n: number) => (n <= 0 ? "tutup hari ini" : n === 1 ? "tutup besok" : `tutup ${n} hari lagi`);
const LATE_FILE = 7;                                       // days: from here the machine data is worth a warning

const card: CSSProperties = { background: "#FFFFFF", border: "1px solid #D5E0E8", borderRadius: 16, padding: "14px 16px", marginBottom: 12 };
const line: CSSProperties = { display: "flex", alignItems: "center", gap: 12, minHeight: 48, padding: "8px 0", fontSize: 15,
                              borderTop: "1px solid #E6EDF2", textDecoration: "none", color: "var(--ink)" };
const quiet: CSSProperties = { fontSize: 13, color: "var(--steel)" };

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section style={card}>
      <h2 style={{ margin: "0 0 6px", fontSize: 16, fontWeight: 800, color: "var(--midnight)" }}>{title}</h2>
      {children}
    </section>
  );
}

function Waiting({ href, count, title, hint }: { href: string; count: number; title: string; hint?: string }) {
  return (
    <Link href={href} style={line}>
      <span style={{ minWidth: 34, height: 34, padding: "0 6px", borderRadius: 10, background: "var(--marigold)", color: "var(--midnight)",
                     display: "inline-flex", alignItems: "center", justifyContent: "center", fontWeight: 800, flexShrink: 0 }}>{count}</span>
      <span style={{ flexGrow: 1, minWidth: 0 }}>
        <b style={{ display: "block" }}>{title}</b>
        {hint && <span style={quiet}>{hint}</span>}
      </span>
      <ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0 }} />
    </Link>
  );
}

export default function PhoneHome() {
  const [data, setData] = useState<PhoneHomeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const load = () => phoneHomeApi.get().then((d) => { if (live) { setData(d); setError(null); } })
      .catch((err) => { if (live) setError(readErrors(err).summary); });
    load();
    // back from another app or a locked screen: fresh numbers, without a reload
    const seen = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", seen);
    return () => { live = false; document.removeEventListener("visibilitychange", seen); };
  }, []);

  if (!data) {
    return error ? <div className="card" style={{ color: "var(--danger)" }}>{error}</div>
                 : <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>;
  }

  const { waiting: w, with_atasan: a, payroll: p } = data;
  const kasbon = w.kasbon.decide + w.kasbon.pay;
  const nothing = w.leave.count + kasbon + w.overtime.count === 0;
  const atasan = [a.forgot && `${a.forgot} lupa finger`, a.late_permit && `${a.late_permit} izin terlambat`,
                  a.duty && `${a.duty} tugas luar`].filter(Boolean).join(" · ");
  const behind = (p.machine_behind ?? 0) >= LATE_FILE;

  return (
    <div>
      <div style={{ margin: "2px 2px 14px" }}>
        <div style={quiet}>{longDate(data.date)}</div>
        <h1 className="display" style={{ fontSize: 24, margin: "2px 0 0" }}>Halo, {data.user_name.split(" ")[0] || data.user_name}</h1>
      </div>
      {error && <div style={{ ...card, color: "var(--danger)", fontSize: 14 }}>{error}</div>}

      <HolidayReminder />

      <Card title="Menunggu keputusan Anda">
        {nothing && (
          <div style={{ ...line, color: "var(--workshop)", fontWeight: 700 }}>
            <CheckCircle2 size={22} /> Semua beres, tidak ada yang menunggu.
          </div>
        )}
        {w.leave.count > 0 && (
          <Waiting href="/dashboard/cuti" count={w.leave.count} title="Cuti & izin"
                   hint={w.leave.urgent > 0 ? `${w.leave.urgent} mulai paling lambat besok` : "menunggu atasan atau Anda"} />
        )}
        {kasbon > 0 && (
          <Waiting href="/dashboard/payroll/pinjaman" count={kasbon} title="Kasbon"
                   hint={[w.kasbon.decide && `${w.kasbon.decide} perlu diputuskan`, w.kasbon.pay && `${w.kasbon.pay} belum dicairkan`]
                     .filter(Boolean).join(" · ")} />
        )}
        {w.overtime.count > 0 && (
          <Waiting href="/dashboard/absensi/tinjau/lembur" count={w.overtime.count} title="Lembur"
                   hint="hari di periode gaji ini" />
        )}
        {atasan && <div style={{ ...quiet, borderTop: "1px solid #E6EDF2", paddingTop: 9, marginTop: 2 }}>Menunggu atasan: {atasan}</div>}
      </Card>

      <Card title={`Payroll ${p.name}`}>
        <div style={quiet}>{p.label} · <b style={{ color: p.days_left <= 7 ? "var(--marigold-ink)" : "var(--steel)" }}>{closing(p.days_left)}</b></div>
        <div style={{ height: 8, borderRadius: 999, background: "#E6EDF2", margin: "10px 0 6px" }}>
          <div style={{ height: 8, borderRadius: 999, background: "var(--marigold)", width: `${Math.min(100, Math.round((p.day_no * 100) / p.days))}%` }} />
        </div>
        {p.earlier_draft && (
          <Link href="/dashboard/payroll" style={{ ...line, borderTop: "none" }}>
            <span style={{ flexGrow: 1 }}>{p.earlier_draft}</span>
            <b style={{ color: "var(--marigold-ink)", whiteSpace: "nowrap" }}>belum dikunci</b>
            <ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0 }} />
          </Link>
        )}
        <Link href="/dashboard/absensi/tinjau/periode" style={line}>
          <span style={{ flexGrow: 1 }}>Hari yang belum ditinjau</span>
          <b style={{ color: p.to_review > 0 ? "var(--danger)" : "var(--workshop)" }}>{p.to_review}</b>
          <ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0 }} />
        </Link>
        {p.machine_until && (
          <div style={line}>
            <span style={{ flexGrow: 1 }}>Data mesin finger sampai</span>
            <b style={{ color: behind ? "var(--danger)" : "var(--ink)" }}>{shortDate(p.machine_until)}</b>
          </div>
        )}
      </Card>

      <Card title="Cuti & izin hari ini">
        {data.off_today.total === 0 && <div style={{ ...quiet, fontSize: 14 }}>Tidak ada yang cuti atau izin hari ini.</div>}
        {data.off_today.rows.map((r, i) => (
          <div key={`${r.name}-${i}`} style={{ ...line, minHeight: 42 }}>
            <span style={{ flexGrow: 1, fontWeight: 600 }}>{r.name}</span><span style={{ ...quiet, textAlign: "right" }}>{r.label}</span>
          </div>
        ))}
        {data.off_today.total > data.off_today.rows.length && (
          <div style={{ ...quiet, paddingTop: 6 }}>dan {data.off_today.total - data.off_today.rows.length} orang lagi</div>
        )}
      </Card>

      {data.soon.length > 0 && (
        <Card title="Segera">
          {data.soon.map((s) => (
            <div key={`${s.kind}-${s.name}-${s.date}`} style={{ ...line, minHeight: 42 }}>
              <span style={{ flexGrow: 1 }}>
                <b style={{ display: "block", fontWeight: 600 }}>{s.name}</b>
                <span style={quiet}>{s.kind === "probation" ? "masa percobaan selesai" : s.kind === "contract" ? "kontrak habis" : "hari terakhir bekerja"}</span>
              </span>
              <b>{shortDate(s.date)}</b>
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}
