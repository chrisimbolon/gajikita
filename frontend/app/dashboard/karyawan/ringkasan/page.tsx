"use client";
// =============================================================================
// /dashboard/karyawan/ringkasan?employee=<id>&month=YYYY-MM — Ringkasan Karyawan (G21-1, 25 Nov 2026).
// One person, one period, one page (design G21 v0.1, D66-D68):
//   Uang            what the slip pays and whether it still matches the attendance
//   Ritme bulan ini one coloured tile per day (dots: lembur, makan, perlu dilihat)
//   Perlu dilihat   suggestions and problems first; days only "belum ditinjau" in one quiet line of dates (G21-3c)
//   Hari demi hari  a time bar per day, chips and the day's rupiah
//   Hari terpilih   the facts, "Kenapa begini" (each rule in one sentence) and the day's rupiah; "Ubah / setujui"
//                   opens the same day panel as Harian and Rekap (same endpoints, same audit).
// Every number is the payroll's own decision for that day (payrun.collect_numbers), like the Log.
// G21-2: after HR changes a day here, this person's payroll line is read again from attendance (only theirs,
// audited) and the page says what happened to the net; "Hitung ulang slip ini" does the same for changes made
// elsewhere. A locked payroll is never touched.
// =============================================================================
import MealBox from "@/components/MealBox";                                            // G46b
import DayPanel from "@/components/DayPanel";
import type { DayRow } from "@/lib/api/attendance";
import { readErrors } from "@/lib/api/hr";
import { payrollApi } from "@/lib/api/payroll";
import { checklistApi } from "@/lib/api/checklist";
import { ChipTone, DayKind, RkDay, RkSuggestion, Ringkasan, SaranDone, SaranPreview, ringkasanApi, ringkasanHref,
         saranApi } from "@/lib/api/ringkasan";
import { dmy, rupiah } from "@/lib/format";
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Info, Loader2, Pencil, RefreshCw, Sparkles, Undo2 } from "lucide-react";
import HelpLink from "@/components/guide/HelpLink";                                    // G30-3
import Link from "next/link";
import { CSSProperties, ReactNode, useCallback, useEffect, useMemo, useState } from "react";

const INK = "#14273A";
const MUTED = "#5B6B7B";
const LINE = "#E3E8EE";
const NAVY = "#173A57";

const KIND_STYLE: Record<DayKind, { bg: string; fg: string; ring?: string }> = {
  present: { bg: "#DDF2E6", fg: "#14532D" },
  late:    { bg: "#FDF1D8", fg: "#6A4400" },
  absent:  { bg: "#FDE7E5", fg: "#8A1A11", ring: "#E8A39C" },
  unpaid:  { bg: "#FBEDEB", fg: "#8A1A11" },
  leave:   { bg: "#D6F0EF", fg: "#0F4F4C" },
  sick:    { bg: "#E4EEFB", fg: "#123E78" },
  event:   { bg: "#E5E9EF", fg: "#36424F" },
  exempt:  { bg: "#E7F1FB", fg: "#173A57" },
  off:     { bg: "#F7F8FA", fg: "#8A97A5" },
  pending: { bg: "#FFFFFF", fg: "#A3AFBB" },
  nodata:  { bg: "#ECEFF3", fg: "#5B6B7B" },                                              // G36-3
  outside: { bg: "#FFFFFF", fg: "#C3CBD4" },
};
const KIND_ORDER: DayKind[] = ["present", "late", "absent", "unpaid", "leave", "sick", "event", "exempt", "nodata", "off"];

const TONE: Record<ChipTone, { bg: string; fg: string }> = {
  blue:   { bg: "#E4EEFB", fg: "#123E78" },
  green:  { bg: "#DDF2E6", fg: "#14532D" },
  amber:  { bg: "#FDF1D8", fg: "#6A4400" },
  red:    { bg: "#FDE7E5", fg: "#8A1A11" },
  violet: { bg: "#F1E8FD", fg: "#5A2E99" },
  indigo: { bg: "#D6F0EF", fg: "#0F4F4C" },
  sky:    { bg: "#E7F1FB", fg: "#173A57" },
  slate:  { bg: "#EEF1F5", fg: "#3E4C5A" },
};
const WHY_DOT: Record<string, string> = { Lembur: "#2F6FC8", "Uang": "#D08700", Terlambat: "#D08700", Pulang: "#D08700",
  Tidak: "#C2410C", Hari: "#C2410C", Catatan: "#7B3FC4", Aturan: "#2F6FC8" };

const MON = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const dayText = (iso: string) => `${Number(iso.slice(8, 10))} ${MON[Number(iso.slice(5, 7)) - 1]}`;
const hoursText = (m: number) => {
  const h = Math.floor(m / 60), r = m % 60;
  return h && r ? `${h} j ${r} mnt` : h ? `${h} j` : `${r} mnt`;
};
// G27-3: overtime as the payroll counts it, the tapped time in brackets when it differs
const otText = (raw: number, counted: number) => (counted === raw ? hoursText(counted) : `${hoursText(counted)} (tap ${hoursText(raw)})`);
const signed = (v: string) => (Number(v) > 0 ? `+${rupiah(v)}` : Number(v) < 0 ? `−${rupiah(String(-Number(v)))}` : "Rp 0");

// the time bar: 05:00 to 05:00 the next day
const BAR_FROM = 5 * 60, BAR_SPAN = 24 * 60;
const pct = (m: number) => Math.max(0, Math.min(100, ((m - BAR_FROM) / BAR_SPAN) * 100));

const card: CSSProperties = { background: "#FFFFFF", border: `1px solid ${LINE}`, borderRadius: 18, padding: "16px 18px" };
const h2: CSSProperties = { margin: 0, fontSize: 16, fontWeight: 800, color: INK };

/** G27-4: `text` with its first `strong` part bigger and bolder (Perlu dilihat). Without `strong`: plain text. */
function Emph({ text, strong, scale = 1.18 }: { text: string; strong?: string; scale?: number }) {
  const i = strong ? text.indexOf(strong) : -1;
  if (!strong || i < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <span style={{ fontSize: `${scale}em`, fontWeight: 800 }}>{strong}</span>
      {text.slice(i + strong.length)}
    </>
  );
}

function Chip({ label, tone, size = 11.5, wrap, strong }: { label: string; tone: ChipTone; size?: number; wrap?: boolean;
                                                            strong?: string }) {
  const t = TONE[tone] ?? TONE.slate;
  // wrap (G21-3b.2): long evidence ("catatan HR: ...") breaks inside the card instead of running past its edge
  const i = strong && !wrap ? label.indexOf(strong) : -1;
  if (strong && i >= 0) {
    // G27-4: the pieces sit on one baseline, so the chip keeps the height of its neighbours
    const parts = [label.slice(0, i).trim(), strong, label.slice(i + strong.length).trim()];
    return <span style={{ padding: "3px 8px", borderRadius: 999, fontSize: size, fontWeight: 700, background: t.bg, color: t.fg,
                          whiteSpace: "nowrap", display: "inline-flex", alignItems: "baseline", gap: "0.28em",
                          lineHeight: `${Math.round(size * 1.4)}px` }}>
      {parts.map((p, k) => p && <span key={k} style={k === 1 ? { fontSize: "1.18em", fontWeight: 800 } : undefined}>{p}</span>)}
    </span>;
  }
  return <span style={{ padding: "3px 8px", borderRadius: wrap ? 10 : 999, fontSize: size, fontWeight: 700, background: t.bg,
                        color: t.fg, whiteSpace: wrap ? "normal" : "nowrap", maxWidth: "100%", overflowWrap: "anywhere",
                        lineHeight: wrap ? 1.35 : undefined }}>{label}</span>;
}

function Tile({ title, value, sub, tone }: { title: string; value: string; sub?: ReactNode;
                                             tone: "plain" | "blue" | "amber" | "red" | "dark" | "green" }) {
  const s = {
    plain: { bg: "#FFFFFF", bd: LINE, t: MUTED, v: INK },
    blue:  { bg: "#E4EEFB", bd: "#C7DAF5", t: "#1D4F94", v: "#123E78" },
    amber: { bg: "#FDF1D8", bd: "#F4D9A3", t: "#7A4F00", v: "#6A4400" },
    red:   { bg: "#FDE7E5", bd: "#F6C4BF", t: "#9B1C12", v: "#8A1A11" },
    green: { bg: "#DDF2E6", bd: "#B9E2C9", t: "#1F6B43", v: "#14532D" },
    dark:  { bg: NAVY, bd: NAVY, t: "#C9D8E6", v: "#FFFFFF" },
  }[tone];
  return (
    <div style={{ flex: tone === "dark" ? "1.3 1 200px" : tone === "red" ? "1.6 1 250px" : "1 1 150px", background: s.bg, border: `1px solid ${s.bd}`,
                  borderRadius: 16, padding: "12px 16px", minWidth: 0 }}>
      <div style={{ fontSize: 12.5, color: s.t, fontWeight: 700 }}>{title}</div>
      <div style={{ fontSize: tone === "dark" ? 24 : 19, fontWeight: 800, marginTop: 3, color: s.v, whiteSpace: "nowrap" }}>{value}</div>
      {sub && <div style={{ fontSize: 11.5, color: s.t, marginTop: 3, lineHeight: 1.4 }}>{sub}</div>}
    </div>
  );
}

/** "Potongan keterlambatan" -> "Keterlambatan"; "Potongan lainnya" stays whole (G21-3a). */
function shortLabel(label: string) {
  const rest = label.replace(/^Potongan /, "");
  if (rest === label || rest.toLowerCase() === "lainnya") return label;
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}

function qty(q: string | null, unit: string) {
  if (!q || !Number(q)) return "";
  const n = Number(q);
  return ` · ${String(Math.round(n * 100) / 100).replace(".", ",")} ${unit}`;
}

/** The money row: the slip (or, before payroll, what attendance moves). */
function Money({ data }: { data: Ringkasan }) {
  const m = data.money;
  if (m.source === "attendance") {
    return (
      <div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
          {m.parts.length === 0 && <Tile title="Dari absensi" value="Rp 0" tone="plain" sub="Tidak ada lembur, uang makan atau potongan." />}
          {m.parts.map((p) => (
            <Tile key={p.group} title={p.label} value={signed(p.amount)}
                  tone={p.group === "overtime" ? "blue" : p.group === "meal" ? "amber" : p.group === "wage" ? "green" : "red"} />
          ))}
        </div>
        <div style={{ fontSize: 12.5, color: MUTED, marginTop: 8 }}>
          <Info size={12} style={{ verticalAlign: "-1px" }} /> Belum ada payroll untuk periode ini: yang tampil hanya bagian dari absensi.
          Gaji pokok, BPJS dan potongan lain muncul setelah payroll dibuat.
        </div>
      </div>
    );
  }
  const find = (code: string) => m.earnings.filter((e) => e.code === code);
  const base = find("base");
  const ot = [...find("overtime"), ...find("overtime_rest_day")];
  const meal = [...find("meal"), ...find("breakfast")];
  const other = m.earnings.filter((e) => !["base", "overtime", "overtime_rest_day", "meal", "breakfast"].includes(e.code));
  const sum = (xs: { amount: string }[]) => String(xs.reduce((a, x) => a + Number(x.amount), 0));
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
      {base.map((e) => <Tile key={e.code} title={e.label + qty(e.quantity, e.unit)} value={rupiah(e.amount)} tone="plain" />)}
      {ot.length > 0 && <Tile title={`+ Lembur${qty(ot[0].quantity, ot[0].unit)}`} value={rupiah(sum(ot))} tone="blue" />}
      {meal.length > 0 && <Tile title={`+ Uang makan · ${data.totals.meals}×${data.totals.breakfasts ? ` · sarapan ${data.totals.breakfasts}×` : ""}`}
                                value={rupiah(sum(meal))} tone="amber" />}
      {other.map((e, i) => <Tile key={`${e.code}-${i}`} title={`+ ${e.label}${qty(e.quantity, e.unit)}`} value={rupiah(e.amount)} tone="plain" />)}
      <Tile title="− Potongan" value={rupiah(m.deductions_total)} tone="red"
            sub={m.deductions.length === 0 ? "Tidak ada" : (
              <span style={{ display: "flex", flexDirection: "column", gap: 2, marginTop: 2 }}>
                {m.deductions.map((d, i) => (
                  <span key={i} style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                    <span>{shortLabel(d.label)}{qty(d.quantity, d.unit)}</span>
                    <span style={{ whiteSpace: "nowrap", fontWeight: 700 }}>{rupiah(d.amount)}</span>
                  </span>
                ))}
              </span>)} />
      <Tile title="= Diterima" value={rupiah(m.net)} tone="dark"
            sub={<>Bruto {rupiah(m.gross)}{data.run ? ` · ${data.run.name}${data.run.locked ? " (dikunci)" : ""}` : ""}</>} />
    </div>
  );
}

type Notice = { tone: "ok" | "info" | "error"; text: string } | null;

function NoticeBar({ notice }: { notice: Notice }) {
  if (!notice) return null;
  const s = { ok: { bg: "#DDF2E6", bd: "#B9E2C9", fg: "#14532D" }, info: { bg: "#EEF1F5", bd: LINE, fg: "#3E4C5A" },
              error: { bg: "#FDE7E5", bd: "#F6C4BF", fg: "#8A1A11" } }[notice.tone];
  return (
    <div role="status" style={{ marginTop: 10, background: s.bg, border: `1px solid ${s.bd}`, color: s.fg, borderRadius: 12,
                                padding: "9px 12px", fontSize: 13.5, display: "flex", gap: 8, alignItems: "flex-start" }}>
      {notice.tone === "error" ? <AlertTriangle size={16} style={{ flex: "0 0 auto", marginTop: 1 }} />
                               : <CheckCircle2 size={16} style={{ flex: "0 0 auto", marginTop: 1 }} />}
      <span>{notice.text}</span>
    </div>
  );
}

function SlipCheck({ data, busy, onRecalc }: { data: Ringkasan; busy: boolean; onRecalc: () => void }) {
  const c = data.money.check;
  if (c.state === "none" || c.state === "same") return null;
  const run = data.run;
  const link = run ? <Link href={`/dashboard/payroll/run?id=${run.id}`} style={{ fontWeight: 800 }}>Buka payroll</Link> : null;
  if (c.state === "missing") {                                                      // G21-2
    return (
      <div style={{ marginTop: 10, background: "#FDF1D8", border: "1px solid #F4D9A3", color: "#6A4400", borderRadius: 12,
                    padding: "9px 12px", fontSize: 13.5 }}>
        <Info size={14} style={{ verticalAlign: "-2px" }} /> {data.employee.full_name} belum ada di {run?.name ?? "payroll"} (mis. baru
        masuk setelah payroll dibuat). <b>Hitung ulang</b> payroll menambahkannya. {link}
      </div>
    );
  }
  if (c.state === "stale") {
    const can = run && !run.locked && data.money.source === "slip";
    return (
      <div style={{ marginTop: 10, background: "#FDE7E5", border: "1px solid #F6C4BF", color: "#8A1A11", borderRadius: 12,
                    padding: "9px 12px", fontSize: 13.5, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <AlertTriangle size={16} style={{ flex: "0 0 auto" }} />
        <span style={{ flex: "1 1 260px" }}>Absensi berubah sejak payroll dihitung ({c.changed.join(", ")}). Slip di atas masih angka lama.
          {run?.locked ? <> Payroll sudah dikunci: buka kunci dulu di payroll. {link}</> : null}</span>
        {can && (
          <button className="btn-ghost" onClick={onRecalc} disabled={busy}
                  style={{ display: "flex", alignItems: "center", gap: 6, minHeight: 38, background: "#FFFFFF" }}>
            {busy ? <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> : <RefreshCw size={14} />}
            Hitung ulang slip ini
          </button>
        )}
      </div>
    );
  }
  return (
    <div style={{ marginTop: 10, background: "#E4EEFB", border: "1px solid #C7DAF5", color: "#123E78", borderRadius: 12,
                  padding: "9px 12px", fontSize: 13.5 }}>
      <Info size={14} style={{ verticalAlign: "-2px" }} /> HR mengoreksi angka di payroll ({c.fixed.join(", ")}): slip memakai angka HR,
      bukan hitungan absensi. {link}
    </div>
  );
}

function TimeBar({ d, mealAt }: { d: RkDay; mealAt: number | null }) {
  const s = d.shift;
  const parts: ReactNode[] = [];
  if (d.in_min !== null && d.out_min !== null) {
    const workEnd = s && d.overtime_minutes ? Math.min(d.out_min, Math.max(s.end, d.in_min)) : d.out_min;
    parts.push(<span key="w" style={{ position: "absolute", top: 0, bottom: 0, left: `${pct(d.in_min)}%`,
      width: `${Math.max(0.8, pct(workEnd) - pct(d.in_min))}%`, background: "#2E9E63",
      borderRadius: 7 }} />);
    if (d.overtime_minutes && workEnd < d.out_min) {
      parts.push(<span key="o" style={{ position: "absolute", top: 0, bottom: 0, left: `${pct(workEnd)}%`,
        width: `${pct(d.out_min) - pct(workEnd)}%`, background: "#2F6FC8", borderRadius: "0 7px 7px 0" }} />);
    }
  } else {
    for (const [k, m] of [["i", d.in_min], ["o", d.out_min]] as const) {
      if (m !== null) parts.push(<span key={k} style={{ position: "absolute", top: 2, bottom: 2, left: `calc(${pct(m)}% - 5px)`,
                                                        width: 10, borderRadius: 5, background: "#C2410C" }} />);
    }
  }
  return (
    <span style={{ position: "relative", height: 14, borderRadius: 7, background: "#F1F3F6", overflow: "hidden", display: "block" }}>
      {s && <span style={{ position: "absolute", top: 0, bottom: 0, left: `${pct(s.start)}%`, width: `${pct(s.end) - pct(s.start)}%`,
                           background: "#E4E8EE" }} />}
      {parts}
      {mealAt !== null && <span style={{ position: "absolute", top: 0, bottom: 0, left: `${pct(mealAt)}%`, width: 2, background: "#D08700" }} />}
      <span style={{ position: "absolute", top: 0, bottom: 0, left: `${pct(1440)}%`, width: 2, background: NAVY }} />
    </span>
  );
}

function timeText(d: RkDay) {
  if (d.in || d.out) {
    const next = d.out_min !== null && d.out_min >= 1440 ? " (+1)" : "";
    return `${d.in ?? "–"} → ${d.out ?? "–"}${next}${d.worked_minutes ? ` · ${hoursText(d.worked_minutes)}` : ""}`;
  }
  return d.status_label;
}

/** A DayRow the shared day panel can open (it then loads the full day by its id). */
function toDayRow(data: Ringkasan, d: RkDay): DayRow {
  const e = data.employee;
  return {
    employee: { id: e.id, employee_no: e.employee_no, full_name: e.full_name, overtime_eligible: e.overtime_eligible },
    date: d.date, day_id: d.day_id, status: d.status as DayRow["status"], status_label: d.status_label, tags: [],
    first_in: d.in, last_out: d.out, late_minutes: d.late_minutes, early_minutes: 0, worked_minutes: d.worked_minutes,
    overtime_proposed_minutes: d.overtime_open_minutes, overtime_approved_minutes: d.overtime_minutes || null,
    site_minutes: {}, review_reasons: [], needs_review: d.review, decision: d.decision as DayRow["decision"],
    is_locked: d.locked, hr_fixed: d.hr_fixed, hr_note: d.hr_note,
  };
}

/** One preview: what changes, day by day, and the slip (G21-3b). */
function PreviewBox({ p }: { p: SaranPreview }) {
  const days = Array.from(new Set(p.changes.map((c) => c.date)));
  const same = p.net_before !== null && p.net_before === p.net_after;
  return (
    <div style={{ background: "#F8F5FE", border: "1px solid #E6DAF8", borderRadius: 12, padding: "9px 11px",
                  display: "flex", flexDirection: "column", gap: 5, fontSize: 12.5, color: "#2B3A49" }}>
      <div style={{ fontWeight: 800, color: "#3E1F6B" }}>Kalau diterapkan:</div>
      {days.length === 0 && <div>Tidak ada yang berubah di hari-harinya.</div>}
      {days.map((iso) => (
        <div key={iso}><b>{dayText(iso)}:</b>{" "}
          {p.changes.filter((c) => c.date === iso).map((c, i) => (
            <span key={i}>{i > 0 && " · "}{c.label} {c.before} → <b>{c.after}</b></span>
          ))}
        </div>
      ))}
      {p.net_before !== null && p.net_after !== null && (
        <div><b>{p.run ?? "Slip"}:</b> {same ? <>bersih tetap {rupiah(p.net_after)}</>
          : <>bersih {rupiah(p.net_before)} → <b>{rupiah(p.net_after)}</b></>}</div>
      )}
      {p.waiting && <div style={{ fontWeight: 700 }}>{p.waiting}</div>}
      {p.net_before === null && <div style={{ color: MUTED }}>Belum ada payroll (atau dikunci) untuk periode ini: slip tidak diubah.</div>}
    </div>
  );
}

/**
 * One Saran SeeGaji (G21-3a/3b). kuat = a statement with its evidence, lemah = a question (D74).
 * s1/s3: Pindahkan / Ya, pindahkan -> the preview -> Terapkan. s2: a form prefilled, its preview follows the time,
 * Simpan keeps the approved lembur (D70). G33-6: s5 works as s3, s6/s7 as s2 but empty until HR types the hour from the
 * form. Bukan closes it for good. s4: Cuti & Izin or Sudah benar (G20-2).
 */
function SaranCard({ s, employee, month, onPick, onDone, compact }: {
  s: RkSuggestion; employee: string; month: string; onPick?: (iso: string) => void;
  onDone: (done: SaranDone) => void; compact?: boolean;
}) {
  const cost = s.kind === "s3" && s.cost.includes("tidak hadir");
  const days = [s.to_date, s.date].filter((x): x is string => !!x && (!s.day || x <= s.day));      // G33-6: not the 26th
  const [open, setOpen] = useState(false);
  const [times, setTimes] = useState({ clock_in: s.prefill?.clock_in ?? "", clock_out: s.prefill?.clock_out ?? "" });
  const [prev, setPrev] = useState<SaranPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const isForm = s.kind === "s2" || s.kind === "s6" || s.kind === "s7";                 // G33-6
  const ready = !isForm || !!times.clock_out;

  // the preview follows the form (s2) or opens once (s1/s3)
  useEffect(() => {
    if (!open) return;
    if (!ready) { setPrev(null); setErr(null); return; }                                // G33-6: nothing typed yet
    let alive = true;
    const t = window.setTimeout(async () => {
      setErr(null);
      try {
        const p = await saranApi.preview(employee, month, s.id, isForm ? times : {});
        if (alive) setPrev(p);
      } catch (e) { if (alive) { setPrev(null); setErr(readErrors(e).summary); } }
    }, isForm ? 450 : 0);
    return () => { alive = false; window.clearTimeout(t); };
  }, [open, isForm, ready, times, employee, month, s.id]);

  const run = async (fn: () => Promise<SaranDone>) => {
    setBusy(true); setErr(null);
    try { onDone(await fn()); setOpen(false); }
    catch (e) { setErr(readErrors(e).summary); }
    finally { setBusy(false); }
  };
  const small: CSSProperties = { padding: "5px 12px", fontSize: 12.5, minHeight: 34 };
  const yes = isForm ? "Isi jam pulang" : s.kind === "s5" ? "Ya, jam pulang" : s.question ? "Ya, pindahkan" : "Pindahkan";

  return (
    <div style={{ background: "#FFFFFF", border: `1px solid ${s.strength === "kuat" ? "#C9A8F5" : "#E6DAF8"}`, borderRadius: 14,
                  padding: compact ? "10px 12px" : "12px 14px", display: "flex", flexDirection: "column", gap: 7,
                  boxShadow: s.strength === "kuat" ? "inset 3px 0 0 #7B3FC4" : undefined }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <Sparkles size={14} style={{ color: "#7B3FC4" }} />
        <span style={{ fontSize: 12, fontWeight: 800, color: "#5A2E99" }}>Saran SeeGaji · {s.kind_label}</span>
        {s.question && <span style={{ fontSize: 11.5, color: "#5A3D86" }}>perlu dipastikan HR</span>}
      </div>
      <div style={{ fontSize: compact ? 13 : 14, fontWeight: 700, color: INK, lineHeight: 1.4 }}>{s.text}</div>
      {s.evidence.length > 0 && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {s.evidence.map((e, i) => <Chip key={i} label={e} tone="violet" wrap />)}
        </div>
      )}
      {s.cost && <div style={{ fontSize: 12.5, color: cost ? "#8A1A11" : MUTED, fontWeight: cost ? 700 : 400 }}>{s.cost}</div>}

      {open && isForm && (
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
          {s.prefill?.clock_in && (
            <label style={{ fontSize: 12, color: MUTED, display: "flex", flexDirection: "column", gap: 3 }}>
              Masuk ({s.prefill.clock_in_source})
              <input type="time" value={times.clock_in} onChange={(e) => setTimes({ ...times, clock_in: e.target.value })}
                     style={{ minHeight: 36, borderRadius: 8, border: `1px solid ${LINE}`, padding: "0 8px" }} />
            </label>
          )}
          <label style={{ fontSize: 12, color: MUTED, display: "flex", flexDirection: "column", gap: 3 }}>
            Pulang ({s.prefill?.source})
            <input type="time" value={times.clock_out} onChange={(e) => setTimes({ ...times, clock_out: e.target.value })}
                   style={{ minHeight: 36, borderRadius: 8, border: `1px solid ${LINE}`, padding: "0 8px" }} />
          </label>
        </div>
      )}
      {open && (prev ? <PreviewBox p={prev} />
                     : ready && !err && <div style={{ fontSize: 12.5, color: MUTED }}><Loader2 size={12} style={{ animation: "spin 1s linear infinite", verticalAlign: "-2px" }} /> Menghitung akibatnya…</div>)}
      {err && <div style={{ fontSize: 12.5, color: "#8A1A11" }}>{err}</div>}

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        {s.kind === "s4" ? (
          <>
            <Link href="/dashboard/cuti" className="btn-ghost" style={{ ...small, display: "inline-flex", alignItems: "center" }}>Buka Cuti & Izin</Link>
            <button type="button" className="btn-ghost" disabled={busy} style={small}
                    onClick={() => run(async () => {
                      await checklistApi.conflictOk(employee, s.date, s.conflict_kind ?? "");
                      return { message: `${dayText(s.date)}: ditandai sudah benar.`, payroll: null };
                    })}>Sudah benar</button>
          </>
        ) : !open ? (
          <>
            <button type="button" className="btn-rust" style={small} onClick={() => setOpen(true)}>{yes}</button>
            <button type="button" className="btn-ghost" disabled={busy} style={small}
                    onClick={() => run(() => saranApi.dismiss(employee, month, s.id))}>
              {s.kind === "s6" || s.kind === "s7" ? "Tidak lembur" : "Bukan"}</button>
          </>
        ) : (
          <>
            <button type="button" className="btn-rust" disabled={busy || !prev || (isForm && !times.clock_out)} style={small}
                    onClick={() => run(() => saranApi.apply(employee, month, s.id, isForm ? times : {}))}>
              {busy ? "Menyimpan…" : isForm ? "Simpan jam pulang" : "Terapkan"}
            </button>
            <button type="button" className="btn-ghost" disabled={busy} style={small} onClick={() => { setOpen(false); setPrev(null); }}>Batal</button>
          </>
        )}
        {!compact && onPick && days.map((iso) => (
          <button key={iso} type="button" className="btn-ghost" onClick={() => onPick(iso)}
                  style={{ ...small, marginLeft: iso === days[0] ? "auto" : undefined }}>Lihat {dayText(iso)}</button>
        ))}
      </div>
    </div>
  );
}

function Detail({ data, d, onEdit, onDone }: { data: Ringkasan; d: RkDay; onEdit: () => void; onDone: (done: SaranDone) => void }) {
  const [undoing, setUndoing] = useState<string | null>(null);
  const [undoErr, setUndoErr] = useState<string | null>(null);
  const undo = async (id: string, filled = false) => {
    setUndoing(id); setUndoErr(null);
    try { onDone(await (filled ? saranApi.undoFilled(data.employee.id, id) : saranApi.undo(data.employee.id, id))); }
    catch (e) { setUndoErr(readErrors(e).summary); }
    finally { setUndoing(null); }
  };
  const facts: [string, string, string?][] = [
    ["Masuk", d.in ?? "–"], ["Pulang", d.out ? `${d.out}${d.out_min !== null && d.out_min >= 1440 ? " (+1)" : ""}` : "–"],
    ["Jam kerja", d.worked_minutes ? hoursText(d.worked_minutes) : "–"],
    ["Lembur", d.overtime_minutes ? otText(d.overtime_minutes, d.overtime_counted_minutes ?? d.overtime_minutes) : "–",
     d.overtime_minutes ? "#123E78" : undefined],
    ["Makan", d.meals || d.meal_hr ? `${d.meals}×${d.meal_hr ? " (HR)" : ""}` : "–", d.meals ? "#6A4400" : d.meal_hr ? "#8A1A11" : undefined],
    ["Telat", d.late_minutes ? `${d.late_minutes} mnt` : "–", d.late_minutes ? "#8A1A11" : undefined],
  ];
  const total = Number(d.rupiah);
  // G46b: on days somebody came, or when HR already answered
  const meal = !!d.meal_hr || d.meals > 0 || ((!!d.in || !!d.out || d.kind === "exempt") && d.kind !== "nodata" && d.kind !== "outside");
  const canEdit = d.kind !== "outside" && d.kind !== "pending";
  return (
    <div style={{ ...card, display: "flex", flexDirection: "column", gap: 14, position: "sticky", top: 16 }}>
      <div>
        <div style={{ fontSize: 12.5, color: MUTED, fontWeight: 600 }}>Hari terpilih</div>
        <h2 style={{ margin: "2px 0 0", fontSize: 20, fontWeight: 800, color: INK }}>{d.dow}, {dmy(d.date)}</h2>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginTop: 8 }}>
          <Chip label={data.kinds[d.kind] ?? d.kind} tone="slate" size={12} />
          {d.chips.map((c, i) => <Chip key={i} label={c.label} tone={c.tone} size={12} strong={c.strong} />)}
        </div>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: 8 }}>
        {facts.map(([k, v, fg]) => (
          <div key={k} style={{ background: "#F6F8FA", borderRadius: 12, padding: "8px 10px" }}>
            <div style={{ fontSize: 10.5, color: MUTED, fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase" }}>{k}</div>
            <div style={{ fontSize: 15, fontWeight: 800, marginTop: 2, color: fg ?? INK }}>{v}</div>
          </div>
        ))}
      </div>
      {meal && (
        <MealBox key={`${data.employee.id}-${d.date}`} employeeId={data.employee.id} date={d.date}
                 summary={{ ruled: d.meal_ruled, count: d.meals, out: d.out, waiting: d.chips.some((c) => c.key === "meal_wait"), choice: d.meal_hr,
                            locked: d.locked || !!data.run?.locked }}
                 onSaved={(done) => {
                   const slip = done.people.find((p) => p.employee === data.employee.id)?.slip;
                   onDone({ message: done.message, payroll: slip ? { run: slip.run, locked: false, net_before: slip.net_before, net_after: slip.net_after } : null });
                 }} />
      )}
      {data.suggestions.filter((sg) => sg.date === d.date || sg.to_date === d.date).map((sg) => (
        <SaranCard key={sg.id} s={sg} employee={data.employee.id} month={data.month} onDone={onDone} compact />
      ))}
      {d.moved.map((m) => (                                                            // G21-3b: Kembalikan
        <div key={m.event} style={{ background: "#F8F5FE", border: "1px solid #E6DAF8", borderRadius: 12, padding: "8px 11px",
                                    display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", fontSize: 12.5 }}>
          <span style={{ flex: "1 1 200px" }}>Tap <b>{m.time}</b> dipindah dari {dmy(m.from)} sebagai jam pulang (saran SeeGaji).</span>
          <button type="button" className="btn-ghost" disabled={undoing === m.event} onClick={() => undo(m.event)}
                  style={{ padding: "4px 10px", fontSize: 12.5, minHeight: 32, display: "inline-flex", gap: 5, alignItems: "center" }}>
            <Undo2 size={13} /> Kembalikan
          </button>
          {undoErr && <span style={{ color: "#8A1A11", width: "100%" }}>{undoErr}</span>}
        </div>
      ))}
      {(d.filled ?? []).map((m) => (                                                    // G33-6: Kembalikan, typed hours
        <div key={m.audit} style={{ background: "#F8F5FE", border: "1px solid #E6DAF8", borderRadius: 12, padding: "8px 11px",
                                    display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", fontSize: 12.5 }}>
          <span style={{ flex: "1 1 200px" }}>Jam pulang <b>{m.time}</b> diisi HR dari saran SeeGaji.</span>
          <button type="button" className="btn-ghost" disabled={undoing === m.audit} onClick={() => undo(m.audit, true)}
                  style={{ padding: "4px 10px", fontSize: 12.5, minHeight: 32, display: "inline-flex", gap: 5, alignItems: "center" }}>
            <Undo2 size={13} /> Kembalikan
          </button>
          {undoErr && <span style={{ color: "#8A1A11", width: "100%" }}>{undoErr}</span>}
        </div>
      ))}
      <div>
        <div style={{ fontSize: 12.5, fontWeight: 800, marginBottom: 6, color: INK }}>Kenapa begini</div>
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {d.why.length === 0 && <div style={{ fontSize: 13, color: MUTED }}>Tidak ada yang dihitung di hari ini.</div>}
          {d.why.map((w, i) => (
            <div key={i} style={{ display: "flex", gap: 8, fontSize: 13, lineHeight: 1.45, color: "#2B3A49" }}>
              <span style={{ width: 8, height: 8, borderRadius: 4, background: WHY_DOT[w.split(" ")[0]] ?? "#2E9E63",
                             marginTop: 6, flex: "0 0 auto" }} />
              <span>{w}</span>
            </div>
          ))}
          {d.conflicts.map((c, i) => (
            <div key={`c${i}`} style={{ display: "flex", gap: 8, fontSize: 13, lineHeight: 1.45, color: "#5A2E99" }}>
              <AlertTriangle size={13} style={{ marginTop: 3, flex: "0 0 auto" }} /><span><b>{c.kind_label}:</b> {c.text}</span>
            </div>
          ))}
        </div>
      </div>
      <div style={{ borderTop: "1px dashed #DCE2E9", paddingTop: 12 }}>
        <div style={{ fontSize: 12.5, fontWeight: 800, marginBottom: 6, color: INK }}>Rupiah hari ini</div>
        {d.money.length === 0 && <div style={{ fontSize: 13, color: MUTED }}>Tidak mengubah slip.</div>}
        {d.money.map((m, i) => (
          <div key={i} style={{ display: "flex", justifyContent: "space-between", fontSize: 13.5, padding: "3px 0" }}>
            <span style={{ color: "#3E4C5A" }}>{m.label}</span>
            <span style={{ fontWeight: 800, color: Number(m.amount) < 0 ? "#8A1A11" : "#14532D" }}>{signed(m.amount)}</span>
          </div>
        ))}
        {d.money.length > 1 && (
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13.5, padding: "5px 0 0", borderTop: `1px solid ${LINE}`, marginTop: 4 }}>
            <b>Jumlah</b><b style={{ color: total < 0 ? "#8A1A11" : "#14532D" }}>{signed(d.rupiah)}</b>
          </div>
        )}
      </div>
      {canEdit && (
        <button className="btn-ghost" onClick={onEdit} disabled={d.locked}
                style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, minHeight: 42 }}>
          <Pencil size={14} /> {d.locked ? "Hari dikunci" : "Apa yang terjadi hari ini?"}
        </button>
      )}
    </div>
  );
}

export default function RingkasanPage() {
  const [employee, setEmployee] = useState<string | null>(null);
  const [month, setMonth] = useState<string | undefined>(undefined);
  const [data, setData] = useState<Ringkasan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [edit, setEdit] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);                       // G21-2
  const [recalcing, setRecalcing] = useState(false);

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const e = q.get("employee");
    setMonth(q.get("month") || undefined);
    setPicked(q.get("day"));                                                     // G21-3a: from Siap gajian?
    setEmployee(e);
    if (!e) { setError("Pilih karyawan dulu (dari Log kehadiran, Rekap, Siap gajian? atau Payroll)."); setLoading(false); }
  }, []);

  const load = useCallback(async () => {
    if (!employee) return;
    setLoading(true);
    try {
      const d = await ringkasanApi.get(employee, month);
      setData(d); setError(null);
      window.history.replaceState(null, "", ringkasanHref(d.employee.id, d.month));
    } catch (err) { setError(readErrors(err).summary); }
    finally { setLoading(false); }
  }, [employee, month]);
  useEffect(() => { load(); }, [load]);

  // a new person or period: pick the first day that needs a look, else the last day with taps
  useEffect(() => {
    if (!data) return;
    setPicked((p) => {
      if (p && data.days.some((d) => d.date === p)) return p;
      const first = data.suggestions.map((x) => x.day ?? x.date).sort()[0] ?? data.attention.find((a) => a.kind !== "review")?.date;
      const lastWorked = [...data.days].reverse().find((d) => d.in || d.out)?.date;
      return first ?? lastWorked ?? data.days[0]?.date ?? null;
    });
  }, [data]);

  const go = (m: string) => { setMonth(m); setPicked(null); setEdit(false); setNotice(null); };

  // G21-3b: a suggestion was applied, closed or undone: say what happened to the slip, then show the page again
  const saranDone = useCallback(async (done: SaranDone) => {
    const p = done.payroll;
    const slip = !p ? "" : p.locked ? ` ${p.run} dikunci: slip tidak diubah.`
      : p.net_before === p.net_after ? ` Slip tidak berubah (bersih ${rupiah(p.net_after ?? "0")}).`
      : ` Payroll dihitung ulang: bersih ${rupiah(p.net_before ?? "0")} → ${rupiah(p.net_after ?? "0")}.`;
    setNotice({ tone: "ok", text: `${done.message}.${slip}`.replace("..", ".") });
    await load();
  }, [load]);

  // G21-2: read this person's payroll line again from attendance (only theirs), then show the page again
  const recalc = useCallback(async (why: string) => {
    const d = data;
    if (!d || !d.run || d.run.locked || d.money.source !== "slip") {
      if (why) setNotice({ tone: "info", text: `${why}${!d?.run ? "Belum ada payroll untuk periode ini."
        : d.run.locked ? "Payroll sudah dikunci: slip tidak diubah." : "Orang ini belum ada di payroll."}` });
      await load();
      return;
    }
    setRecalcing(true);
    try {
      const r = await payrollApi.recalcLine(d.run.id, d.money.line_id);
      setNotice(r.changed
        ? { tone: "ok", text: `${why}Payroll ${d.employee.full_name} dihitung ulang: bersih ${rupiah(r.net_before)} → ${rupiah(r.line.net)}.` }
        : { tone: "info", text: `${why}Slip ${d.employee.full_name} tidak berubah (bersih ${rupiah(r.line.net)}).` });
    } catch (err) {
      setNotice({ tone: "error", text: `${why}Payroll belum dihitung ulang: ${readErrors(err).summary}` });
    } finally {
      setRecalcing(false);
      await load();
    }
  }, [data, load]);
  const pick = (iso: string) => {
    setPicked(iso); setEdit(false);
    document.getElementById(`rk-${iso}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const day = useMemo(() => data?.days.find((d) => d.date === picked) ?? null, [data, picked]);
  // G21-3c: "belum ditinjau" days follow the company rule until HR decides, so they are grouped in one quiet line
  // and get no purple dot; the dot and the count are for what really needs HR (suggestions and problems)
  const problems = useMemo(() => data?.attention.filter((a) => a.kind !== "review") ?? [], [data]);
  const reviews = useMemo(() => data?.attention.filter((a) => a.kind === "review").map((a) => a.date) ?? [], [data]);
  const attn = useMemo(() => new Set([...problems.map((a) => a.date),
                                      ...(data?.suggestions.flatMap((s) => [s.date, s.to_date ?? s.date]) ?? [])]),
                       [data, problems]);
  const mealAt = useMemo(() => {
    const t = data?.rules.meal_late_after;
    return data?.employee.meal_rule === "late_out" && t ? Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5)) : null;
  }, [data]);

  const e = data?.employee;
  const t = data?.totals;
  return (
    <div style={{ color: INK, display: "flex", flexDirection: "column", gap: 16 }}>
      {/* header */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "flex-end", justifyContent: "space-between" }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 12.5, color: MUTED, fontWeight: 700, letterSpacing: "0.06em" }}>RINGKASAN KARYAWAN</div>
          <h1 className="display" style={{ fontSize: 28, margin: "2px 0 4px", textTransform: "none" }}>{e?.full_name ?? "…"}<HelpLink to="satu-hari" /></h1>
          {e && (
            <div style={{ fontSize: 13.5, color: MUTED, display: "flex", flexWrap: "wrap", gap: "4px 12px" }}>
              <span className="mono">{e.employee_no}</span>
              {e.position && <span>{e.position}</span>}
              <span>{e.pay_type_label} · {rupiah(e.base_rate)}{e.pay_type === "daily" ? " / hari" : ""}</span>
              {e.shift && <span>Shift {e.shift.name} {e.shift.start}–{e.shift.end} (toleransi {e.shift.grace_minutes} mnt)</span>}
              <span>Uang makan: {e.meal_rule_label}</span>
            </div>
          )}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {data && data.people.length > 1 && (
            <select value={data.employee.id} aria-label="Pilih karyawan"
                    onChange={(ev) => { setEmployee(ev.target.value); setPicked(null); setEdit(false); setNotice(null); }}
                    style={{ minHeight: 40, borderRadius: 10, border: `1px solid ${LINE}`, padding: "0 10px", maxWidth: 220 }}>
              {data.people.map((p) => <option key={p.id} value={p.id}>{p.full_name} · {p.employee_no}</option>)}
            </select>
          )}
          <button className="btn-ghost" disabled={!data} onClick={() => data && go(data.prev)} aria-label="Periode sebelumnya"
                  style={{ padding: "8px 10px" }}><ChevronLeft size={16} /></button>
          <div style={{ textAlign: "center", minWidth: 160 }}>
            <div style={{ fontWeight: 800, fontSize: 16 }}>{data ? `Periode ${data.label}` : "…"}</div>
            {data && t && <div style={{ fontSize: 12.5, color: MUTED }}>{dayText(data.start)} – {dayText(data.end)} · {t.working_days} hari kerja</div>}
          </div>
          <button className="btn-ghost" disabled={!data} onClick={() => data && go(data.next)} aria-label="Periode berikutnya"
                  style={{ padding: "8px 10px" }}><ChevronRight size={16} /></button>
        </div>
      </div>

      {loading && !data && <div style={{ color: MUTED }}><Loader2 size={14} style={{ animation: "spin 1s linear infinite", verticalAlign: "-2px" }} /> Memuat…</div>}
      {error && <div style={{ color: "#8A1A11" }}>{error}</div>}

      {data && t && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16, opacity: loading ? 0.6 : 1 }}>
          {/* money */}
          <div>
            <Money data={data} />
            {data.machine_gap && (                                                                  // G36-3
              <div style={{ marginTop: 10, background: "#ECEFF3", border: `1px solid #D5DCE4`, color: "#36424F", borderRadius: 12,
                            padding: "9px 12px", fontSize: 13.5 }}>
                <Info size={14} style={{ verticalAlign: "-2px" }} /> <b>Data mesin finger sampai {data.machine_gap.until_text}.</b>{" "}
                {data.machine_gap.days_text} belum dinilai ({data.machine_gap.days} hari kerja).{" "}
                {data.run && !data.run.locked ? <>Slip di atas bisa memotong hari itu: impor file mesin terbaru, lalu <b>Hitung ulang</b>.</>
                  : !data.run && "Belum ada potongan untuk hari itu."}
              </div>
            )}
            <NoticeBar notice={notice} />
            <SlipCheck data={data} busy={recalcing} onRecalc={() => recalc("")} />
          </div>

          {/* the month in tiles */}
          <div style={card}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
              <h2 style={h2}>Ritme bulan ini</h2>
              <div style={{ fontSize: 12.5, color: MUTED }}>
                Hadir {t.present_days} dari {t.working_days} hari kerja
                {t.absent_days ? ` · tidak hadir ${t.absent_days}` : ""}{t.paid_leave_days ? ` · cuti ${t.paid_leave_days}` : ""}
                {t.late_days ? ` · telat ${t.late_days}×` : ""}
                {t.overtime_days ? ` · lembur ${hoursText(t.overtime_counted_minutes ?? t.overtime_minutes)}` : ""}
                {t.meals ? ` · makan ${t.meals}×` : ""}
              </div>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {data.days.map((d) => {
                const s = KIND_STYLE[d.kind];
                const on = d.date === picked;
                return (
                  <button key={d.date} type="button" onClick={() => pick(d.date)}
                          aria-label={`${d.dow} ${dmy(d.date)}: ${data.kinds[d.kind] ?? d.kind}`} title={d.status_label}
                          style={{ width: 40, height: 56, borderRadius: 10, padding: 0, cursor: "pointer", background: s.bg, color: s.fg,
                                   border: `2px solid ${on ? NAVY : s.ring ?? (d.kind === "outside" || d.kind === "pending" ? LINE : "transparent")}`,
                                   display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 3 }}>
                    <span style={{ fontSize: 10, fontWeight: 600, opacity: 0.85 }}>{d.dow}</span>
                    <span style={{ fontSize: 14, fontWeight: 800, lineHeight: 1 }}>{d.day}</span>
                    <span style={{ display: "flex", gap: 2, height: 6 }}>
                      {d.overtime_minutes > 0 && <span style={{ width: 6, height: 6, borderRadius: 3, background: "#1D5FB4" }} />}
                      {(d.meals > 0 || d.breakfast) && <span style={{ width: 6, height: 6, borderRadius: 3, background: "#D08700" }} />}
                      {attn.has(d.date) && <span style={{ width: 6, height: 6, borderRadius: 3, background: "#7B3FC4" }} />}
                    </span>
                  </button>
                );
              })}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 14, marginTop: 12, fontSize: 12, color: "#3E4C5A" }}>
              {KIND_ORDER.filter((k) => data.days.some((d) => d.kind === k)).map((k) => (
                <span key={k} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <span style={{ width: 12, height: 12, borderRadius: 4, background: KIND_STYLE[k].bg, border: k === "off" ? `1px solid ${LINE}` : undefined }} />
                  {data.kinds[k]}
                </span>
              ))}
              <span style={{ display: "flex", alignItems: "center", gap: 6 }}><span style={{ width: 8, height: 8, borderRadius: 4, background: "#1D5FB4" }} />Lembur</span>
              <span style={{ display: "flex", alignItems: "center", gap: 6 }}><span style={{ width: 8, height: 8, borderRadius: 4, background: "#D08700" }} />Uang makan</span>
              <span style={{ display: "flex", alignItems: "center", gap: 6 }}><span style={{ width: 8, height: 8, borderRadius: 4, background: "#7B3FC4" }} />Perlu dilihat</span>
            </div>
          </div>

          {/* what to look at */}
          {data.attention.length + data.suggestions.length > 0 && (
            <div style={{ background: "#F5EEFD", border: "1px solid #DCCAF5", borderRadius: 18, padding: "14px 18px",
                          display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                {problems.length + data.suggestions.length > 0 && (
                  <span style={{ minWidth: 28, height: 28, borderRadius: 9, background: "#7B3FC4", color: "#FFFFFF", display: "flex",
                                 alignItems: "center", justifyContent: "center", fontWeight: 800, fontSize: 14, padding: "0 6px" }}>
                    {problems.length + data.suggestions.length}</span>
                )}
                <h2 style={{ ...h2, color: "#3E1F6B" }}>Perlu dilihat</h2>
                <span style={{ fontSize: 12.5, color: "#5A3D86" }}>Ketuk tanggalnya untuk melihat harinya</span>
              </div>
              {data.suggestions.map((sg) => <SaranCard key={sg.id} s={sg} employee={data.employee.id} month={data.month}
                                                       onPick={pick} onDone={saranDone} />)}
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {problems.map((a, i) => (
                  <button key={i} type="button" onClick={() => pick(a.date)}
                          style={{ display: "flex", gap: 12, alignItems: "center", textAlign: "left", background: "#FFFFFF",
                                   border: "1px solid #E6DAF8", borderRadius: 12, padding: "9px 12px", cursor: "pointer", color: INK }}>
                    <span style={{ fontWeight: 800, fontSize: 13.5, minWidth: 54 }}>{dayText(a.date)}</span>
                    <span style={{ fontSize: 13.5, flex: 1 }}><Emph text={a.text} strong={a.strong} scale={1.12} /></span>
                    <ChevronRight size={14} style={{ color: "#5A3D86", flex: "0 0 auto" }} />
                  </button>
                ))}
                {reviews.length > 0 && (                                                  // G21-3c: one quiet line
                  <div style={{ background: "#FBF9FE", border: "1px dashed #DCCAF5", borderRadius: 12, padding: "9px 12px",
                                display: "flex", flexDirection: "column", gap: 7 }}>
                    <span style={{ fontSize: 13, color: "#3E4C5A" }}>
                      <b>{reviews.length} hari belum ditinjau HR</b> · sementara mengikuti aturan perusahaan (denda, ½ hari), jadi
                      tidak menghalangi payroll.
                    </span>
                    <span style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      {reviews.map((iso) => (
                        <button key={iso} type="button" onClick={() => pick(iso)}
                                style={{ padding: "3px 9px", borderRadius: 999, fontSize: 12, fontWeight: 700, cursor: "pointer",
                                         background: iso === picked ? NAVY : "#FFFFFF", color: iso === picked ? "#FFFFFF" : "#3E4C5A",
                                         border: `1px solid ${iso === picked ? NAVY : "#DCE2E9"}` }}>
                          {dayText(iso)}
                        </button>
                      ))}
                    </span>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* days + the picked day */}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 18, alignItems: "flex-start" }}>
            <div style={{ ...card, flex: "999 1 600px", minWidth: 0, padding: "8px 10px 10px" }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", padding: "8px 8px 10px", borderBottom: "1px solid #EEF1F5" }}>
                <h2 style={{ ...h2, flex: "1 1 auto" }}>Hari demi hari</h2>
                <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 11.5, color: "#3E4C5A" }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 5 }}><span style={{ width: 14, height: 8, borderRadius: 3, background: "#E4E8EE" }} />Jam shift</span>
                  <span style={{ display: "flex", alignItems: "center", gap: 5 }}><span style={{ width: 14, height: 8, borderRadius: 3, background: "#2E9E63" }} />Jam kerja</span>
                  <span style={{ display: "flex", alignItems: "center", gap: 5 }}><span style={{ width: 14, height: 8, borderRadius: 3, background: "#2F6FC8" }} />Lembur</span>
                  {mealAt !== null && <span style={{ display: "flex", alignItems: "center", gap: 5 }}><span style={{ width: 2, height: 12, background: "#D08700" }} />{data.rules.meal_late_after} uang makan</span>}
                  <span style={{ display: "flex", alignItems: "center", gap: 5 }}><span style={{ width: 2, height: 12, background: NAVY }} />00:00</span>
                </div>
              </div>
              <div style={{ display: "flex", flexDirection: "column" }}>
                {data.days.map((d) => {
                  const on = d.date === picked;
                  const r = Number(d.rupiah);
                  const quiet = d.kind === "off" || d.kind === "outside" || d.kind === "pending" || d.kind === "nodata";
                  return (
                    <button key={d.date} id={`rk-${d.date}`} type="button" onClick={() => { setPicked(d.date); setEdit(false); }}
                            style={{ display: "grid", gridTemplateColumns: "60px minmax(0, 1fr) 92px", alignItems: "start", gap: "4px 12px",
                                     width: "100%", textAlign: "left",
                                     border: 0, borderBottom: "1px solid #F0F2F5", background: on ? "#EEF3F8" : "transparent", color: INK,
                                     padding: quiet ? "5px 10px" : "9px 10px", borderRadius: 10, cursor: "pointer",
                                     boxShadow: on ? `inset 3px 0 0 ${NAVY}` : undefined, opacity: quiet ? 0.7 : 1 }}>
                      <span style={{ display: "flex", flexDirection: "column" }}>
                        <span style={{ fontWeight: 800, fontSize: 14 }}>{dayText(d.date)}</span>
                        <span style={{ fontSize: 11.5, color: MUTED }}>{d.dow}</span>
                      </span>
                      <span style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 4, paddingTop: quiet ? 0 : 2 }}>
                        {!quiet && <TimeBar d={d} mealAt={mealAt} />}
                        <span style={{ fontSize: 12, color: d.in || d.out ? "#2B3A49" : KIND_STYLE[d.kind].fg, fontWeight: 600 }}>
                          {timeText(d) || data.kinds[d.kind]}
                        </span>
                        {(d.chips.length > 0 || d.conflicts.length > 0) && (
                          <span style={{ display: "flex", flexWrap: "wrap", gap: 5, alignItems: "center" }}>
                            {d.chips.map((c, i) => <Chip key={i} label={c.label} tone={c.tone} strong={c.strong} />)}
                            {d.conflicts.length > 0 && <Chip label="Tidak cocok" tone="violet" />}
                          </span>
                        )}
                      </span>
                      <span style={{ textAlign: "right", fontWeight: 800, fontSize: 13.5, whiteSpace: "nowrap",
                                     color: r < 0 ? "#8A1A11" : r > 0 ? "#14532D" : "#A3AFBB" }}>
                        {r ? signed(d.rupiah) : "–"}
                      </span>
                    </button>
                  );
                })}
              </div>
              <div style={{ fontSize: 12, color: MUTED, padding: "10px 8px 2px" }}>
                Rupiah per hari dihitung dengan aturan payroll yang sama, dibulatkan per hari; jumlah yang dibayar tetap angka di slip.
              </div>
            </div>
            <div style={{ flex: "1 1 340px", minWidth: 0 }}>
              {day && edit ? (
                <DayPanel key={`${day.date}-${day.day_id}`} row={toDayRow(data, day)} onChanged={() => recalc(`Hari ${dmy(day.date)} disimpan. `)}
                          onClose={() => setEdit(false)} />
              ) : day ? (
                <Detail data={data} d={day} onEdit={() => setEdit(true)} onDone={saranDone} />
              ) : (
                <div style={{ ...card, color: MUTED, fontSize: 13.5 }}>Pilih tanggal untuk melihat harinya.</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
