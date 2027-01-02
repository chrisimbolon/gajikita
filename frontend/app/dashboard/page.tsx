"use client";
// =============================================================================
// /dashboard — Ringkasan (G6, 28 Oct 2026), the "Arah A" design made real:
// the one thing that needs HR (Marigold), today's counts, today's list with
// problems first, and this month's approved overtime per site (Midnight panel).
// G12f.3.3: "Persiapan awal" (SetupCard) replaces "Mulai di sini": open at the top until the needed steps are
// done, then one folded line. It lives here only, never in the sidebar.
// G55 (2 Jan 2027): "today" and "7 hari terakhir" are only true for taps that arrive live. With a machine file the page
// shows the pay period(s) (PeriodCards); "hari ini" stays for a phone company, and for the phone people of a company
// that has both. SeeGaji sees which from the taps (data.attendance.mode).
// =============================================================================
import { StatusPill } from "@/components/DayPanel";
import HolidayReminder from "@/components/HolidayReminder";                              // G45-5b
import PeriodCards from "@/components/PeriodCards";                                      // G55
import PhoneHome from "@/components/PhoneHome";
import SetupCard from "@/components/SetupCard";
import { ContractsCard } from "@/components/Contracts";                             // G43-3b
import { minutesText } from "@/lib/api/attendance";
import { PeriodDetail, Summary, dashboardApi } from "@/lib/api/dashboard";
import { readErrors } from "@/lib/api/hr";
import { rupiah } from "@/lib/format";
import { useView } from "@/lib/useView";
import { useStaffView } from "@/components/StaffReadOnly";                                  // G38-3
import { CalendarOff, CheckCircle2, ChevronRight, Loader2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

const WIB = "Asia/Jakarta";

function greeting(): string {
  const h = Number(new Intl.DateTimeFormat("en-GB", { timeZone: WIB, hour: "2-digit", hourCycle: "h23" }).format(new Date()));
  if (h < 11) return "Selamat pagi";
  if (h < 15) return "Selamat siang";
  if (h < 18) return "Selamat sore";
  return "Selamat malam";
}

function longDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat("id-ID", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year: "numeric" })
    .format(new Date(Date.UTC(y, m - 1, d)));
}

function monthName(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  return new Intl.DateTimeFormat("id-ID", { timeZone: "UTC", month: "long", year: "numeric" }).format(new Date(Date.UTC(y, m - 1, 1)));
}

function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
}

const card = { background: "#FFFFFF", border: "1px solid #D5E0E8", borderRadius: 16 } as const;

/** G34-1: on a phone HR gets a screen of its own, one that asks for decisions. */
export default function RingkasanPage() {
  const staff = useStaffView();                       // G38-3: Staf HR reads Ringkasan (PhoneHome decides, she doesn't)
  return useView() === "phone" && !staff ? <PhoneHome /> : <RingkasanLaptop staff={staff} />;
}

function RingkasanLaptop({ staff }: { staff: boolean }) {
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [loaded, setLoaded] = useState<Record<string, PeriodDetail>>({});                       // G55: per period
  const onPeriod = useCallback((month: string, d: PeriodDetail) => setLoaded((cur) => ({ ...cur, [month]: d })), []);

  const load = () => { dashboardApi.summary().then(setData).catch((err) => setError(readErrors(err).summary)); };
  useEffect(() => { load(); }, []);

  if (error) return <div className="card" style={{ color: "var(--danger)" }}>{error}</div>;
  if (!data) return <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>;

  const firstName = data.user_name.split(" ")[0] || data.user_name;
  const c = data.counters;
  const stats = [
    { label: "Hadir", value: data.present, dot: "var(--workshop)" },
    { label: "Terlambat", value: c.late ?? 0, dot: "#C77700" },
    { label: "Tidak absen pulang", value: c.no_clock_out ?? 0, dot: "var(--danger)" },
    { label: "Tidak hadir", value: c.absent ?? 0, dot: "var(--danger)" },
    { label: "Cuti / izin", value: c.leave ?? 0, dot: "var(--midnight)" },
  ];

  const att = data.attendance;
  const byPeriod = !!att && att.mode !== "phone";                                               // G55
  const today = !byPeriod || att.mode === "mixed";
  const hasOvertime = data.overtime.minutes > 0;
  // by period, the leave requests inside a period already stand in its card
  const inCards = byPeriod ? att.periods.reduce((n, p) => n + (loaded[p.month]?.decide.find((l) => l.key === "leave")?.count ?? 0), 0) : 0;
  const counting = byPeriod && att.periods.some((p) => p.has_data && !p.run?.locked && !loaded[p.month]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18, maxWidth: 1180 }}>
      <div>
        <h1 className="display" style={{ fontSize: 30, margin: 0 }}>{greeting()}, {firstName}</h1>
        <div style={{ color: "var(--steel)", fontSize: 14.5, marginTop: 4 }}>
          {longDate(data.date)} · {data.employees_active} karyawan aktif di {data.sites_active} lokasi
        </div>
      </div>

      {!staff && <SetupCard sitesActive={data.sites_active} employeesActive={data.employees_active} onChanged={load} />}

      {data.employees_active === 0 ? null : (
        <>
          <HolidayReminder key={att?.last_data ?? ""} onChanged={load} />
          {byPeriod && <PeriodCards periods={att.periods} drafts={att.old_drafts ?? []} lastData={att.last_data_text} onLoaded={onPeriod} onChanged={load} />}
          {/* the one thing that needs attention: the Marigold tile */}
          {!byPeriod && <div style={{ ...card, display: "flex", alignItems: "center", gap: 18, padding: "16px 18px" }}>
            {data.review.count > 0 ? (
              <div style={{ width: 64, height: 64, borderRadius: 14, background: "var(--marigold)", color: "var(--midnight)", flexShrink: 0,
                            display: "flex", alignItems: "center", justifyContent: "center", fontSize: 30, fontWeight: 800 }}>
                {data.review.count}
              </div>
            ) : (
              <div style={{ width: 64, height: 64, borderRadius: 14, background: "var(--workshop-lt)", flexShrink: 0,
                            display: "flex", alignItems: "center", justifyContent: "center" }}>
                <CheckCircle2 size={30} style={{ color: "var(--workshop)" }} />
              </div>
            )}
            <div style={{ flexGrow: 1 }}>
              <div style={{ fontSize: 17, fontWeight: 800, color: "var(--midnight)" }}>
                {data.review.count > 0 ? "Perlu tindakan" : "Semua beres"}
              </div>
              <div style={{ fontSize: 14, color: "var(--steel)", marginTop: 2 }}>
                {data.review.count > 0
                  ? data.review.summary.map((s) => `${s.count} ${s.label.toLowerCase()}`).join(" · ") + " · 7 hari terakhir"
                  : "Tidak ada absen yang perlu ditinjau dalam 7 hari terakhir."}
              </div>
            </div>
            {data.review.count > 0 && (
              <Link href="/dashboard/absensi/tinjau" className="btn-rust" style={{ textDecoration: "none", padding: "11px 18px" }}>Tinjau sekarang</Link>
            )}
          </div>}

          {data.leave.pending > inCards && !counting && (
            <Link href="/dashboard/cuti" style={{ ...card, display: "flex", alignItems: "center", gap: 12, padding: "12px 18px",
                                                  textDecoration: "none", color: "var(--ink)" }}>
              <CalendarOff size={20} style={{ color: "var(--midnight)" }} />
              <div style={{ flexGrow: 1, fontSize: 14 }}>
                <b>{data.leave.pending} pengajuan cuti / izin</b> menunggu persetujuan atasan atau HR
              </div>
              <ChevronRight size={18} style={{ color: "var(--steel)" }} />
            </Link>
          )}

          <ContractsCard />                                                {/* G43-3b: only when switched on */}

          {att?.mode === "mixed" && (
            <div>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 800, color: "var(--midnight)" }}>Hari ini: {att.phone_people} orang yang absen lewat HP</h2>
              <div style={{ fontSize: 13.5, color: "var(--steel)", marginTop: 2 }}>Yang memakai mesin finger tidak dihitung di sini; datanya masuk lewat file.</div>
            </div>
          )}

          {today && <div style={{ display: "grid", gridTemplateColumns: "repeat(5, minmax(0, 1fr))", gap: 12 }}>
            {stats.map((s) => (
              <Link key={s.label} href="/dashboard/absensi" style={{ ...card, padding: "14px 16px", textDecoration: "none", color: "var(--ink)" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 7, fontSize: 13, color: "var(--steel)" }}>
                  <span style={{ width: 8, height: 8, borderRadius: "50%", background: s.dot }} />{s.label}
                </div>
                <div style={{ fontSize: 30, fontWeight: 800, letterSpacing: "-0.02em", marginTop: 4 }}>{s.value}</div>
              </Link>
            ))}
          </div>}

          {(today || hasOvertime) && <div style={{ display: "grid", gap: 14, alignItems: "start",
                         gridTemplateColumns: today && (!byPeriod || hasOvertime) ? "minmax(0, 1.75fr) minmax(0, 1fr)" : "minmax(0, 1fr)" }}>
            {today && <div style={{ ...card, overflow: "hidden" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "14px 18px 10px" }}>
                <div style={{ fontSize: 15, fontWeight: 800, color: "var(--midnight)" }}>Absensi hari ini</div>
                <Link href="/dashboard/absensi" style={{ fontSize: 13, fontWeight: 600 }}>
                  Lihat semua{data.today_total > data.today.length ? ` (${data.today_total})` : ""}
                </Link>
              </div>
              {data.today.map((r) => (
                <div key={r.employee.id} style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.6fr) minmax(0, 1.3fr) 60px 60px",
                                                  gap: 10, alignItems: "center", padding: "11px 18px", borderTop: "1px solid #E6EDF2", fontSize: 13.5 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                    <div style={{ width: 32, height: 32, borderRadius: "50%", background: "var(--midnight-soft)", color: "var(--midnight)", flexShrink: 0,
                                  fontSize: 11.5, fontWeight: 800, display: "flex", alignItems: "center", justifyContent: "center" }}>
                      {initials(r.employee.full_name)}
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 700, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{r.employee.full_name}</div>
                      <div style={{ fontSize: 12, color: "var(--steel)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                        {Object.keys(r.site_minutes)[0] ?? r.employee.employee_no}
                      </div>
                    </div>
                  </div>
                  <div><StatusPill status={r.status} label={r.status === "late" ? `Terlambat ${r.late_minutes} mnt` : r.status_label} /></div>
                  <div className="mono">{r.first_in ?? "-"}</div>
                  <div className="mono" style={{ color: "var(--steel)" }}>{r.last_out ?? "-"}</div>
                </div>
              ))}
            </div>}

            {/* this month's approved overtime: the Midnight panel (by period only when there is any: no "Rp 0") */}
            {(!byPeriod || hasOvertime) && <Link href="/dashboard/lembur" style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 16, padding: 18, textDecoration: "none",
                                                   display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ fontSize: 13, color: "var(--on-dark-muted)", fontWeight: 600 }}>
                Lembur disetujui · periode gaji {monthName(data.overtime.month)}
                {data.overtime.start && data.overtime.end && (
                  <span style={{ fontWeight: 400 }}> ({Number(data.overtime.start.slice(8, 10))}/{Number(data.overtime.start.slice(5, 7))} – {Number(data.overtime.end.slice(8, 10))}/{Number(data.overtime.end.slice(5, 7))})</span>
                )}
              </div>
              {data.overtime.amount !== undefined ? (
                <>
                  <div style={{ fontSize: 30, fontWeight: 800, letterSpacing: "-0.02em" }}>{rupiah(data.overtime.amount)}</div>
                  <div style={{ fontSize: 13, color: "var(--on-dark-muted)" }}>
                    {minutesText(data.overtime.minutes)} · {data.overtime.people} karyawan · sesuai PP 35/2021
                  </div>
                </>
              ) : (                                                                            /* G38-3: Staf HR, no rupiah */
                <>
                  <div style={{ fontSize: 30, fontWeight: 800, letterSpacing: "-0.02em" }}>{minutesText(data.overtime.minutes)}</div>
                  <div style={{ fontSize: 13, color: "var(--on-dark-muted)" }}>{data.overtime.people} karyawan</div>
                </>
              )}
              {data.overtime.sites.length === 0 ? (
                <div style={{ fontSize: 13, color: "var(--on-dark-muted)" }}>Belum ada lembur yang disetujui di periode ini.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 2 }}>
                  {data.overtime.sites.map((s) => (
                    <div key={s.site}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4, gap: 8 }}>
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.site}</span>
                        <span style={{ fontWeight: 700, whiteSpace: "nowrap" }}>{s.amount !== undefined ? rupiah(s.amount) : minutesText(s.minutes)}</span>
                      </div>
                      <div style={{ height: 8, borderRadius: 999, background: "rgba(255,255,255,0.14)" }}>
                        <div style={{ height: 8, borderRadius: 999, width: `${Math.max(4, s.share)}%`, background: "var(--marigold)" }} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Link>}
          </div>}
        </>
      )}
    </div>
  );
}
