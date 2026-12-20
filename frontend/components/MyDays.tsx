"use client";
// =============================================================================
// === frontend/components/MyDays.tsx ===
// "Hari saya" (G27-6, 6 Des 2026) on the /absen home: the pay period, a month calendar of my own days with the same
// codes HR sees in Rekap, and a tap on a day says what happened and, for a missing tap, opens Lupa finger with the
// date and masuk / pulang already filled in. Hours only: never rupiah (backend attendance/my_days.py).
// =============================================================================
import { MyDay, MyDays as Data, myDaysApi } from "@/lib/api/myDays";
import { Briefcase, ChevronLeft, ChevronRight, Fingerprint, Loader2 } from "lucide-react";
import Link from "next/link";
import { type CSSProperties, useCallback, useEffect, useState } from "react";

const MON = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const DOW = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"];
const LEAVE = new Set(["C", "S", "CK", "I", "STS", "CM", "IK", "IP"]);

/** The same colours as HR's Rekap grid, so a code looks the same on both screens. */
function tone(code: string): { bg: string; fg: string } {
  if (code === "H" || code === "LK") return { bg: "#E3F2EA", fg: "#1E6B43" };
  if (code === "T" || code === "PC") return { bg: "#FDF0D9", fg: "#8A4E00" };
  if (code === "TP" || code === "TM" || code === "A" || code === "X") return { bg: "#FBE4E2", fg: "#A33025" };
  if (code === "DL") return { bg: "#E4EEFB", fg: "#123E78" };
  if (LEAVE.has(code)) return { bg: "#EDE7FB", fg: "#4B2E83" };
  if (code === "L") return { bg: "#EEF1F4", fg: "#6B7C89" };
  if (code === "?") return { bg: "#F4F6F8", fg: "#8A9BA8" };
  return { bg: "#FFFFFF", fg: "var(--steel)" };
}

const hours = (m: number) => {
  const h = Math.floor(m / 60), r = m % 60;
  return h && r ? `${h} j ${r} mnt` : h ? `${h} j` : `${r} mnt`;
};
const dayName = (x: MyDay) => {
  const [y, m, d] = x.date.split("-").map(Number);
  return `${x.dow} ${d} ${MON[m - 1]} ${y}`;
};
const nextName = (iso: string) => {                          // the morning after this date: "Jum 4 Des"
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(y, m - 1, d + 1);
  return `${DOW[(t.getDay() + 6) % 7]} ${t.getDate()} ${MON[t.getMonth()]}`;
};
/** "2026-12-15" -> "Sel 15 Des" (G36-1d: the last day with machine data, not the moment HR imported the file). */
const untilText = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return `${DOW[(new Date(y, m - 1, d).getDay() + 6) % 7]} ${d} ${MON[m - 1]}`;
};

const chip: CSSProperties = { borderRadius: 999, padding: "4px 10px", fontSize: 12.5, fontWeight: 700, background: "#F1F4F7",
                              color: "var(--midnight)", whiteSpace: "nowrap" };

const key: CSSProperties = { display: "inline-flex", alignItems: "center", gap: 6 };
const dotStyle: CSSProperties = { width: 8, height: 8, borderRadius: 8, flexShrink: 0 };

/** G33-5: "Keterangan", the letters this period shows; "Lihat semua kode" opens the whole list. */
function Legend({ data }: { data: Data }) {
  const [all, setAll] = useState(false);
  const list = data.legend ?? [];
  const used = new Set(data.days.map((x) => x.code));
  const shown = all ? list : list.filter((l) => used.has(l.code));
  const waiting = data.days.some((x) => x.forgot?.status === "pending");
  const toFix = data.days.some((x) => x.fix && x.forgot?.status !== "pending");
  if (!list.length) return null;
  return (
    <div style={{ marginTop: 12, fontSize: 12.5, color: "var(--steel)", lineHeight: 1.4 }}>
      <div style={{ fontWeight: 700, color: "var(--midnight)", marginBottom: 6 }}>Keterangan</div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "6px 12px" }}>
        {shown.map((l) => {
          const t = tone(l.code);
          return (
            <span key={l.code} style={key}>
              <span style={{ background: t.bg, color: t.fg, fontWeight: 800, borderRadius: 6, padding: "1px 6px", minWidth: 22,
                             textAlign: "center", flexShrink: 0, border: l.code === "?" ? "1px dashed #B8C4CE" : "1px solid var(--line)" }}>
                {l.code === "?" ? "·" : l.code}
              </span>
              {l.label}
            </span>
          );
        })}
        {(all || toFix) && <span style={key}><span style={{ ...dotStyle, background: "#A33025" }} />Perlu dibereskan</span>}
        {(all || waiting) && <span style={key}><span style={{ ...dotStyle, background: "var(--marigold)" }} />Menunggu atasan</span>}
      </div>
      <button type="button" onClick={() => setAll(!all)} aria-expanded={all}
              style={{ background: "none", border: "none", padding: "8px 0 0", cursor: "pointer", fontSize: 12.5, fontWeight: 700,
                       fontFamily: "inherit", color: "var(--midnight)", textDecoration: "underline" }}>
        {all ? "Tutup daftar" : "Lihat semua kode"}
      </button>
    </div>
  );
}

export default function MyDays() {
  const [data, setData] = useState<Data | null>(null);
  const [month, setMonth] = useState<string | undefined>(undefined);
  const [picked, setPicked] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async (m?: string) => {
    setLoading(true);
    try {
      const d = await myDaysApi.get(m);
      setData(d); setFailed(false);
      // open on the first day that needs fixing, else one waiting for the atasan (G27-6b), else today, else the last
      const first = d.days.find((x) => x.fix) ?? d.days.find((x) => x.forgot?.status === "pending")
        ?? d.days.find((x) => x.today) ?? d.days[d.days.length - 1];
      setPicked(first ? first.date : null);
    } catch { setFailed(true); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(month); }, [month, load]);

  if (!data) {
    return (
      <div className="card" style={{ padding: 16, marginBottom: 14, color: "var(--steel)", fontSize: 14 }}>
        {failed ? "Hari kerja belum bisa dimuat. Coba lagi nanti." : <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />}
      </div>
    );
  }

  const p = data.period, s = data.summary;
  const lead = data.days.length ? DOW.indexOf(data.days[0].dow) : 0;
  const day = data.days.find((x) => x.date === picked) ?? null;

  return (
    <div className="card" style={{ padding: 16, marginBottom: 14, opacity: loading ? 0.6 : 1 }}>
      {/* the period */}
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <button type="button" aria-label="Periode sebelumnya" disabled={!p.prev || loading} onClick={() => p.prev && setMonth(p.prev)}
                className="btn-ghost" style={{ padding: 6, borderRadius: 10, visibility: p.prev ? "visible" : "hidden" }}>
          <ChevronLeft size={18} />
        </button>
        <div style={{ flex: 1, textAlign: "center" }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--steel)", letterSpacing: "0.04em", textTransform: "uppercase" }}>Periode gaji</div>
          <div style={{ fontSize: 17, fontWeight: 800, color: "var(--midnight)" }}>{p.label}</div>
          <div style={{ fontSize: 12.5, color: p.current ? "var(--steel)" : "#A33025", fontWeight: p.current ? 400 : 600 }}>
            {p.current ? `Hari ke-${p.day_no} dari ${p.days}` : "Periode sudah ditutup"}{p.locked ? " · dikunci HR" : ""}
          </div>
        </div>
        <button type="button" aria-label="Periode berikutnya" disabled={!p.next || loading} onClick={() => p.next && setMonth(p.next)}
                className="btn-ghost" style={{ padding: 6, borderRadius: 10, visibility: p.next ? "visible" : "hidden" }}>
          <ChevronRight size={18} />
        </button>
      </div>
      {data.machine.covered_until && (
        <div style={{ fontSize: 12, color: "var(--steel)", textAlign: "center", marginTop: 4 }}>
          Data mesin finger sampai {untilText(data.machine.covered_until)}
        </div>
      )}

      {/* the summary */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, justifyContent: "center", margin: "12px 0" }}>
        <span style={chip}>Hadir {s.present}</span>
        {s.late > 0 && <span style={{ ...chip, background: "#FDF0D9", color: "#8A4E00" }}>Terlambat {s.late}</span>}
        {s.to_fix > 0 && <span style={{ ...chip, background: "#FBE4E2", color: "#A33025" }}>Perlu dibereskan {s.to_fix}</span>}
        {s.waiting > 0 && <span style={{ ...chip, background: "#FDEFD6", color: "#7A4A00" }}>Menunggu atasan {s.waiting}</span>}
        {(s.overtime > 0 || s.overtime_waiting > 0) && (
          <span style={{ ...chip, background: "#E4EEFB", color: "#123E78" }}>
            Lembur {hours(s.overtime)}{s.overtime_waiting > 0 ? ` (+${hours(s.overtime_waiting)} menunggu HR)` : ""}
          </span>
        )}
        {s.annual_left !== null && s.annual_left !== undefined && <span style={chip}>Sisa cuti {String(s.annual_left).replace(".", ",")} hari</span>}
      </div>

      {/* the calendar, Monday first */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: 4 }}>
        {DOW.map((d) => (
          <div key={d} style={{ textAlign: "center", fontSize: 11.5, fontWeight: 700, color: d === "Min" ? "#A33025" : "var(--steel)" }}>{d}</div>
        ))}
        {Array.from({ length: lead }).map((_, i) => <div key={`b${i}`} />)}
        {data.days.map((x) => {
          const t = tone(x.code);
          const on = x.date === picked;
          const dot = x.forgot?.status === "pending" ? "var(--marigold)" : x.fix ? "#A33025" : null;
          return (
            <button key={x.date} type="button" onClick={() => setPicked(x.date)} aria-label={`${dayName(x)}: ${x.label || "-"}`}
                    style={{ position: "relative", minHeight: 46, borderRadius: 10, padding: "3px 2px", cursor: "pointer",
                             background: t.bg, color: t.fg, display: "flex", flexDirection: "column", alignItems: "center",
                             border: on ? "2px solid var(--midnight)" : x.today ? "2px solid var(--marigold)"
                                        : x.no_data ? "1px dashed #B8C4CE" : "1px solid var(--line)" }}>
              <span style={{ fontSize: 11, alignSelf: "flex-start", paddingLeft: 3, color: "var(--steel)" }}>{x.day}</span>
              <span style={{ fontSize: 13.5, fontWeight: 800, lineHeight: 1.1 }}>{x.code === "?" ? "·" : x.code}</span>
              {dot && <span style={{ position: "absolute", top: 4, right: 4, width: 7, height: 7, borderRadius: 7, background: dot }} />}
            </button>
          );
        })}
      </div>

      <Legend data={data} />

      {/* the picked day */}
      {day && (
        <div style={{ marginTop: 12, borderTop: "1px solid var(--line)", paddingTop: 12, fontSize: 14, lineHeight: 1.5 }}>
          <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
            <b>{dayName(day)}</b>
            {day.label && <span style={{ ...chip, background: tone(day.code).bg, color: tone(day.code).fg }}>{day.label}</span>}
          </div>
          {(day.in || day.out) && (
            <div style={{ color: "var(--midnight)", marginTop: 2 }}>
              Masuk <b>{day.in ?? "–"}</b> · Pulang <b>{day.out ?? "–"}</b>
              {day.out && day.out_next_day ? <span style={{ color: "var(--steel)" }}> (besok, {nextName(day.date)})</span> : null}
            </div>
          )}
          {day.late_minutes > 0 && <div style={{ color: "#8A4E00" }}>Terlambat {hours(day.late_minutes)}</div>}
          {day.overtime > 0 && <div style={{ color: "#123E78" }}>Lembur <b>{hours(day.overtime)}</b></div>}
          {day.overtime_waiting > 0 && <div style={{ color: "#123E78" }}>Lembur <b>{hours(day.overtime_waiting)}</b> menunggu keputusan HR</div>}
          {day.no_data && (
            <div style={{ color: "var(--steel)" }}>
              Data mesin finger untuk hari ini belum masuk ke SeeGaji. Tunggu HR mengimpor file mesin sebelum mengajukan lupa finger.
            </div>
          )}
          {day.forgot && (
            <div style={{ color: day.forgot.status === "rejected" ? "#A33025" : "#7A4A00", fontWeight: 600 }}>
              Lupa finger {day.code === "TM" ? "masuk" : "pulang"} jam {day.forgot.time}
              {day.forgot.next_day ? ` (besok, ${nextName(day.date)})` : ""}:{" "}
              {day.forgot.status === "pending" ? `menunggu ${data.atasan ?? "atasan"}` : day.forgot.status_text.toLowerCase()}
            </div>
          )}
          {day.fix && (
            <Link href={`/absen/finger?date=${day.date}&kind=${day.fix}`} className="btn-marigold"
                  style={{ marginTop: 10, width: "100%", justifyContent: "center", textDecoration: "none", padding: "12px 0", fontSize: 15 }}>
              <Fingerprint size={18} /> Ajukan lupa finger {day.fix === "out" ? "pulang" : "masuk"}
            </Link>
          )}
          {day.duty && (                                                              /* G36-2 */
            <div style={{ color: day.duty.status === "rejected" ? "#A33025" : day.duty.status === "approved" ? "#2E7D4F" : "#7A4A00", fontWeight: 600 }}>
              Tugas luar ({day.duty.task}): {day.duty.status === "pending" ? `menunggu ${data.atasan ?? "atasan"}` : day.duty.status_text.toLowerCase()}
            </div>
          )}
          {day.ask_duty && (
            <Link href={`/absen/tugas-luar?date=${day.date}`} className="btn-ghost"
                  style={{ marginTop: 10, width: "100%", display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
                           textDecoration: "none", padding: "11px 0", fontSize: 15 }}>
              <Briefcase size={17} /> Tugas luar? Ajukan di sini
            </Link>
          )}
          {!day.fix && !day.forgot && (day.code === "TP" || day.code === "TM") && (
            <div style={{ color: "var(--steel)", marginTop: 4 }}>
              {!p.open ? "Periode ini sudah ditutup. Kalau ada yang salah, hubungi atasan atau HR."
                       : !data.atasan ? "Anda belum punya atasan di SeeGaji. Hubungi HR." : null}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
