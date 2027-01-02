"use client";
// =============================================================================
// PeriodCards — Ringkasan for a company whose taps come by machine file (G55, 2 Jan 2027).
//
// "Today" is right for taps that arrive live; a file is about a pay period. So: one card per period HR still works on
// (the previous one until its payroll is locked, then the one running now), and each card says only what is known.
//   empty       no file yet: calm while the period runs, Marigold once it is over
//   incomplete  the period is over and the file doesn't reach its end: import first
//   decide      what waits for a decision, each line opens its step in Perlu Tinjau
//   running     data is in, the period still runs, nothing waits
//   ready       complete and nothing waits: only then "siap dihitung"
//   locked      paid: nothing to do
// Under it, apart: what simply follows the company's rules. The counts are Perlu Tinjau's own (backend
// attendance/period_summary.py); they load after the page, because a whole period is read for them.
// =============================================================================
import FingerprintImport from "@/components/FingerprintImport";
import { useAreaLevel, useStaffView } from "@/components/StaffReadOnly";
import { PeriodCard, PeriodDetail, PeriodLine, dashboardApi } from "@/lib/api/dashboard";
import { readErrors } from "@/lib/api/hr";
import { CheckCircle2, ChevronRight, Loader2 } from "lucide-react";
import Link from "next/link";
import { type CSSProperties, type ReactNode, useEffect, useState } from "react";

const box: CSSProperties = { background: "#FFFFFF", border: "1px solid #D5E0E8", borderRadius: 16, padding: "16px 18px" };
const quiet: CSSProperties = { fontSize: 14, color: "var(--steel)", lineHeight: 1.5 };
const primary: CSSProperties = { textDecoration: "none", padding: "10px 16px", fontSize: 14 };

/** What each count means, in HR's words. people: null = not counted in people. */
const WORDS: Record<string, { title: string; hint: (l: PeriodLine) => string }> = {
  events:    { title: "Banyak yang tidak tap di tanggal yang sama", hint: (l) => `${l.note}. Mati lampu atau mesin rusak?` },
  track:     { title: "Orang yang hampir tidak pernah tap", hint: () => "Tidak perlu absen, atau sudah keluar?" },
  notes:     { title: "Catatan HR belum diterapkan", hint: () => "Cuti, izin atau tugas luar dari Excel" },
  overtime:  { title: "Hari lembur belum diputuskan", hint: (l) => `${l.people} orang. Yang belum diputuskan tidak dibayar` },
  conflicts: { title: "Hari yang datanya tidak cocok", hint: (l) => `${l.people} orang, mis. ada tap di hari cuti` },
  leave:     { title: "Pengajuan cuti / izin belum diputuskan", hint: () => "Sampai diputuskan, harinya dihitung tidak hadir" },
  phone:     { title: "Pengajuan dari HP menunggu atasan", hint: () => "Lupa finger, izin terlambat atau tugas luar" },
  missing:   { title: "Hari dengan tap sekali", hint: (l) => `${l.people} orang, lupa tap masuk atau pulang` },
  late:      { title: "Kali terlambat / pulang cepat", hint: (l) => `${l.people} orang` },
  absent:    { title: "Hari UL / mangkir", hint: (l) => `${l.people} orang` },
  saran:     { title: "Saran SeeGaji", hint: (l) => `${l.people} orang, mis. tap pagi yang sebenarnya jam pulang` },
};

function lineHref(key: string, month: string): { href: string; area: "tinjau" | "absensi" | "cuti" } {
  if (key === "absent") return { href: `/dashboard/absensi/log?month=${month}&tab=absent`, area: "absensi" };
  if (key === "leave") return { href: "/dashboard/cuti", area: "cuti" };
  return { href: `/dashboard/absensi/tinjau?month=${month}&step=${key}`, area: "tinjau" };
}

function Lines({ rows, month, soft }: { rows: PeriodLine[]; month: string; soft?: boolean }) {
  const may = { tinjau: useAreaLevel("tinjau") !== "none", absensi: useAreaLevel("absensi") !== "none",
                cuti: useAreaLevel("cuti") !== "none" };
  return (
    <div style={{ marginTop: 10 }}>
      {rows.map((l) => {
        const { href, area } = lineHref(l.key, month);
        const words = WORDS[l.key];
        if (!words) return null;
        const inner = (
          <>
            <span style={{ minWidth: 40, height: 34, padding: "0 8px", borderRadius: 10, flexShrink: 0, fontWeight: 800, fontSize: 16,
                           display: "inline-flex", alignItems: "center", justifyContent: "center",
                           background: soft ? "var(--info-soft)" : "var(--marigold-soft)",
                           color: soft ? "var(--midnight)" : "var(--marigold-ink)" }}>{l.count}</span>
            <span style={{ flexGrow: 1, minWidth: 0 }}>
              <span style={{ display: "block", fontWeight: 700 }}>{words.title}</span>
              <span style={{ fontSize: 13, color: "var(--steel)" }}>{words.hint(l)}</span>
            </span>
          </>
        );
        const row: CSSProperties = { display: "flex", alignItems: "center", gap: 12, padding: "9px 0", fontSize: 14.5,
                                     borderTop: "1px solid #E6EDF2", color: "var(--ink)", textDecoration: "none" };
        return may[area]
          ? <Link key={l.key} href={href} style={row}>{inner}<ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0 }} /></Link>
          : <div key={l.key} style={row}>{inner}</div>;
      })}
    </div>
  );
}

function Bar({ filled, left, right }: { filled: number; left: string; right: string }) {
  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ height: 8, borderRadius: 8, background: "var(--paper-2)", overflow: "hidden" }}>
        <div style={{ width: `${filled}%`, height: "100%", background: "var(--workshop)" }} />
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", fontSize: 13, color: "var(--steel)", marginTop: 5 }}>
        <span>{left}</span><span>{right}</span>
      </div>
    </div>
  );
}

/** "2027-01-26T08:15:00+07:00" -> "26/1 08.15" */
const importedAt = (iso: string) => `${Number(iso.slice(8, 10))}/${Number(iso.slice(5, 7))} ${iso.slice(11, 16).replace(":", ".")}`;

interface Shared { lastData: string; onLoaded: (month: string, d: PeriodDetail) => void; onChanged: () => void }

function Period({ card, lastData, started, onLoaded, onChanged }: Shared & { card: PeriodCard; started: boolean }) {
  const staff = useStaffView();                                                    // Staf HR never opens Payroll
  const canImport = useAreaLevel("import_mesin") === "edit";
  const canReview = useAreaLevel("tinjau") !== "none";
  const locked = !!card.run?.locked;
  const asks = card.has_data && !locked;                                           // nothing to count otherwise
  const [detail, setDetail] = useState<PeriodDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    if (!asks) return;
    let live = true;
    dashboardApi.period(card.month).then((d) => { if (live) { setDetail(d); setError(null); onLoaded(card.month, d); } })
      .catch((err) => { if (live) setError(readErrors(err).summary); });
    return () => { live = false; };
    // card: a new object after every import, so the counts are read again
  }, [asks, card, onLoaded]);

  const draft = card.run && !locked ? card.run : null;
  const state = locked ? "locked" : !card.has_data ? "empty" : detail?.state ?? "loading";
  const things = detail?.decide.length ?? 0;
  const importButton = (main: boolean) => canImport && (
    <button className={main ? "btn-rust" : "btn-ghost"} onClick={() => setImporting(true)} style={primary}>Import file mesin</button>
  );
  const payrollButton = (main: boolean) => !staff && (draft
    /* G55-1: not "Buka": beside "belum dikunci" it reads like "Buka kunci" (unlock), the opposite of what is asked */
    ? <Link href={`/dashboard/payroll/run?id=${draft.id}`} className={main ? "btn-rust" : "btn-ghost"} style={primary}>{main ? "Periksa & kunci payroll" : "Lihat payroll"} {card.month_name}</Link>
    : <Link href="/dashboard/payroll" className={main ? "btn-rust" : "btn-ghost"} style={primary}>Hitung payroll {card.month_name}</Link>);

  let title = "", text: ReactNode = null, tone = "#D5E0E8", buttons: ReactNode = null;
  if (state === "locked") {
    title = `Payroll ${card.label} sudah dikunci`; tone = "var(--workshop)";
    text = "Tidak ada yang perlu dilakukan untuk periode ini.";
  } else if (state === "empty") {
    title = started ? `Absensi ${card.month_name} belum diimport` : "Belum ada absen yang masuk";
    if (card.over) tone = "var(--marigold)";
    text = started
      ? <>{lastData ? `Data mesin terakhir: ${lastData}. ` : ""}{card.over ? "Periodenya sudah selesai. Import file mesinnya supaya absensi bisa ditinjau dan payroll bisa dihitung."
          : "Kehadiran, keterlambatan dan lembur muncul di sini setelah file mesin diimport."}</>
      : "Kehadiran muncul di sini setelah file mesin fingerprint diimport, atau setelah karyawan mulai absen lewat HP.";
    buttons = <>{importButton(card.over)}{draft && payrollButton(false)}</>;
  } else if (state === "incomplete") {
    tone = "var(--marigold)";
    title = detail!.until_text ? `Data mesin baru sampai ${detail!.until_text}` : "Data mesin belum lengkap";
    const who = detail!.missing?.people ? ` untuk ${detail!.missing.people} orang` : "";
    text = detail!.missing?.after
      ? <>Tidak ada tap di {detail!.missing.text}{who}, padahal file terakhir diimport sesudahnya. Kalau memang libur, catat di{" "}
          {staff ? "Hari libur (oleh HR)" : <Link href="/dashboard/hari-libur">Hari libur</Link>}. Kalau tidak, import file yang lebih baru.</>
      : <>{detail!.missing?.text} belum ada{who}, jadi belum bisa dinilai. Import file terbaru dulu, baru tinjau.</>;
    buttons = <>{importButton(true)}{draft && payrollButton(false)}</>;
  } else if (draft && card.over) {
    tone = "var(--marigold)";
    title = `Payroll ${card.label} belum dikunci`;
    text = state === "loading" ? "Sudah dihitung, masih Draft."
      : things ? `Sudah dihitung, masih Draft. Masih ada ${things} hal yang belum diputuskan. Kalau ada yang diubah, hitung ulang sebelum dikunci.`
      : "Sudah dihitung, masih Draft. Tidak ada absensi yang menunggu keputusan. Periksa, lalu kunci sebelum gajian.";
    buttons = <>{payrollButton(true)}{things > 0 && canReview && <Review month={card.month} />}</>;
  } else if (state === "decide") {
    tone = "var(--marigold)";
    title = `${things} hal belum diputuskan`;
    text = "Setiap baris membuka langkahnya di Perlu Tinjau.";
    buttons = <>{canReview && <Review month={card.month} main />}{!card.over && importButton(false)}</>;
  } else if (state === "ready") {
    tone = "var(--workshop)";
    title = `Absensi ${card.month_name} siap dihitung`;
    text = "Data periode ini lengkap dan tidak ada yang menunggu keputusan.";
    buttons = payrollButton(true);
  } else if (state === "running") {
    title = `Absensi ${card.month_name} sedang berjalan`;
    text = "Dari data yang sudah masuk, tidak ada yang menunggu keputusan.";
    buttons = importButton(false);
  } else {
    title = `Absensi ${card.label}`;
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <section style={{ ...box, borderLeft: `5px solid ${tone}` }} data-period={card.month} data-state={state}>
        <div style={{ fontSize: 12, fontWeight: 800, letterSpacing: "0.06em", textTransform: "uppercase", color: "var(--steel)" }}>
          {card.over ? "Periode" : "Periode berjalan"} {card.month_name} · {card.dates}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 19, fontWeight: 800, color: "var(--midnight)", margin: "4px 0 3px" }}>
          {(state === "ready" || state === "locked") && !(draft && card.over) && <CheckCircle2 size={21} style={{ color: "var(--workshop)", flexShrink: 0 }} />}
          {title}
        </div>
        {text && <div style={quiet}>{text}</div>}
        {state === "loading" && !error && (
          <div style={{ ...quiet, display: "flex", alignItems: "center", gap: 8, marginTop: 8 }}>
            <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> Memeriksa absensi satu periode…
          </div>
        )}
        {error && <div style={{ ...quiet, color: "var(--danger)", marginTop: 8 }}>{error}</div>}
        {state === "empty" && !card.over && <Bar filled={0} left={`Hari ke-${card.day_no} dari ${card.days}`} right="Belum ada data" />}
        {detail && asks && state !== "ready" && (
          <Bar filled={detail.filled} left={detail.missing === null && card.over ? "Data periode ini lengkap" : detail.until_text ? `Data s/d ${detail.until_text}` : "Belum ada data"}
               right={detail.last_import ? `Import terakhir ${importedAt(detail.last_import)}` : card.over ? "" : `Hari ke-${card.day_no} dari ${card.days}`} />
        )}
        {detail && asks && things > 0 && <Lines rows={detail.decide} month={card.month} />}
        {buttons && <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 14 }}>{buttons}</div>}
      </section>

      {detail && asks && detail.rules.length > 0 && (
        <section style={box}>
          <div style={{ fontSize: 15, fontWeight: 800, color: "var(--midnight)" }}>{card.month_name}: mengikuti aturan perusahaan</div>
          <div style={{ ...quiet, fontSize: 13.5 }}>Boleh dibiarkan. Buka kalau ada yang mau dimaafkan atau diperbaiki.</div>
          <Lines rows={detail.rules} month={card.month} soft />
        </section>
      )}
      {importing && <FingerprintImport onClose={() => setImporting(false)} onDone={onChanged} />}
    </div>
  );
}

function Review({ month, main }: { month: string; main?: boolean }) {
  return <Link href={`/dashboard/absensi/tinjau?month=${month}`} className={main ? "btn-rust" : "btn-ghost"} style={primary}>Tinjau sekarang</Link>;
}

/** G55-2: older payrolls still Draft, one line each, under the unlocked period. HR only: Staf HR never opens Payroll. */
function OldDrafts({ drafts }: { drafts: { id: string; name: string }[] }) {
  const staff = useStaffView();
  if (staff || drafts.length === 0) return null;
  return (
    <section style={{ ...box, padding: "6px 18px" }}>
      {drafts.map((d, i) => (
        <Link key={d.id} href={`/dashboard/payroll/run?id=${d.id}`}
              style={{ display: "flex", alignItems: "center", gap: 12, padding: "9px 0", color: "var(--ink)", textDecoration: "none",
                       borderTop: i ? "1px solid #E6EDF2" : "none" }}>
          <span style={{ width: 9, height: 9, borderRadius: 9, background: "var(--marigold)", flexShrink: 0 }} />
          <span style={{ flexGrow: 1, minWidth: 0 }}>
            <span style={{ display: "block", fontWeight: 700, fontSize: 14.5 }}>{d.name} belum dikunci</span>
            <span style={{ fontSize: 13, color: "var(--steel)" }}>Masih Draft, angkanya masih bisa berubah. Cocokkan dengan yang sudah dibayar, lalu kunci.</span>
          </span>
          <ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0 }} />
        </Link>
      ))}
    </section>
  );
}

/** onLoaded must be stable (useCallback). onChanged: a file was imported here, read the summary again. */
export default function PeriodCards({ periods, drafts, ...shared }: Shared & { periods: PeriodCard[]; drafts: { id: string; name: string }[] }) {
  const started = !!shared.lastData || periods.some((p) => p.has_data) || periods.length > 1;
  const cards = periods.map((p) => <Period key={p.month} card={p} started={started} {...shared} />);
  const last = cards.pop();                                                        // the period running now comes last
  return <>{cards}<OldDrafts drafts={drafts} />{last}</>;
}
