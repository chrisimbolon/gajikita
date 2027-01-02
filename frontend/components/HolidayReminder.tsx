"use client";
// =============================================================================
// === frontend/components/HolidayReminder.tsx ===
// G45-5b (29 Des 2026): "25 Des 2026 adalah Hari Natal, tetapi masih dihitung hari kerja". National holidays nobody has
// decided about, with the two answers right there. Shown in Ringkasan (laptop and phone), Perlu Tinjau and on a draft
// payroll. A warning, never a block. Not for Staf HR: the choice moves pay (the server refuses them too).
//   month      only that pay period; without it, every period still open and the next 14 days
//   onFound    what is still open, for the question before Kunci
//   onChanged  after an answer, so the page reloads its numbers
// If the list can't be fetched the card stays away: the page it sits on must keep working.
// =============================================================================
import { useStaffView } from "@/components/StaffReadOnly";
import { HolidayChoice, MissingHoliday, holidayApi, holidayDate } from "@/lib/api/holidays";
import { readErrors } from "@/lib/api/hr";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

const DAY: Record<string, string> = { Sen: "Senin", Sel: "Selasa", Rab: "Rabu", Kam: "Kamis", Jum: "Jumat", Sab: "Sabtu", Min: "Minggu" };

export default function HolidayReminder({ month, onFound, onChanged }: {
  month?: string; onFound?: (list: MissingHoliday[]) => void; onChanged?: () => void;
}) {
  const staff = useStaffView();
  const [list, setList] = useState<MissingHoliday[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const tell = useRef(onFound);
  useEffect(() => { tell.current = onFound; }, [onFound]);

  useEffect(() => {
    if (staff) return;
    let live = true;
    holidayApi.missing(month).catch(() => [] as MissingHoliday[])
      .then((found) => { if (live) { setList(found); setSaid(null); tell.current?.(found); } });
    return () => { live = false; };
  }, [month, staff]);

  if (staff || (!list.length && !said)) return null;

  const answer = async (h: MissingHoliday, choice: HolidayChoice) => {
    setBusy(h.key); setSaid(null);
    try {
      const done = await holidayApi.save({ [h.key]: { choice } });
      const left = list.filter((x) => x.key !== h.key);
      setList(left); tell.current?.(left);
      setSaid({ ok: true, text: `${holidayDate(h.date)} ${choice === "libur" ? `jadi libur (${h.name}).` : "tetap hari kerja."}`
                                + (done.message.includes("dihitung ulang") ? ` ${done.message.split("disimpan. ")[1] ?? ""}` : "") });
      onChanged?.();
    } catch (err) { setSaid({ ok: false, text: readErrors(err).summary }); }
    finally { setBusy(null); }
  };

  return (
    <div style={{ marginBottom: 14 }}>
      {list.length > 0 && (
        <div style={{ background: "var(--hazard-light)", border: "1px solid #E9A83A", borderRadius: 12, padding: "13px 16px" }}>
          {list.map((h, i) => (
            <div key={h.key} style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap", fontSize: 14,
                                      ...(i ? { borderTop: "1px solid #F0D3A0", marginTop: 11, paddingTop: 11 } : {}) }}>
              <div style={{ flex: "1 1 320px", minWidth: 0 }}>
                <b>
                  <AlertTriangle size={15} style={{ verticalAlign: "-2px", color: "var(--hazard-dark)" }} />{" "}
                  {DAY[h.day] ?? h.day}, {holidayDate(h.date)} adalah {h.name} (libur nasional)
                  {h.absent === null ? ". Libur atau masuk?" : ", tetapi masih dihitung hari kerja."}
                </b>
                {h.absent !== null && (
                  <div style={{ marginTop: 2 }}>
                    {h.absent > 0 && <>{h.absent} karyawan tercatat <b>Tidak hadir</b> hari itu.{" "}</>}
                    {(h.no_data ?? 0) > 0 && <>Belum ada data absen {h.no_data} karyawan untuk hari itu.{" "}</>}
                    {(h.worked ?? 0) > 0 && <>{h.worked} karyawan masuk.</>}
                  </div>
                )}
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button className="btn-rust" disabled={!!busy} onClick={() => answer(h, "libur")} style={{ padding: "7px 14px", fontSize: 13.5 }}>
                  {busy === h.key && <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} />} Jadikan libur</button>
                <button className="btn-ghost" disabled={!!busy} onClick={() => answer(h, "masuk")} style={{ padding: "7px 14px", fontSize: 13.5, background: "#fff" }}>
                  Memang masuk kerja</button>
              </div>
            </div>
          ))}
          <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 10 }}>
            Hanya sebagian lokasi atau karyawan? Pilih di{" "}
            <Link href={`/dashboard/hari-libur?tahun=${list[0].date.slice(0, 4)}`} style={{ color: "var(--action)", fontWeight: 700 }}>Pengaturan → Hari libur</Link>.
          </div>
        </div>
      )}
      {said && (
        <div role="status" style={{ background: said.ok ? "var(--workshop-lt)" : "#FDECEC", color: said.ok ? "var(--workshop)" : "var(--danger)",
                      borderRadius: 10, padding: "9px 14px", fontWeight: 700, fontSize: 13.5, marginTop: list.length ? 8 : 0 }}>
          {said.ok && <CheckCircle2 size={15} style={{ verticalAlign: "-3px" }} />} {said.text}
        </div>
      )}
    </div>
  );
}
