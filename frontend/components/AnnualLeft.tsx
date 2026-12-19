// =============================================================================
// === frontend/components/AnnualLeft.tsx ===
// G36-1 (19 Des 2026): sisa cuti per year ("2 hari dari 2026, pakai sampai 30 Jun 2027"), and what a cuti would leave
// ("Sisa pada 8 Mar: 4 hari. Setelah cuti ini: 1 hari"). The phone and HR's paper form show the same numbers: the
// server counts (backend leave/annual_book.py), this only shows them.
// =============================================================================
import { AnnualBalance, AnnualPreview, periodText } from "@/lib/api/leave";
import { useEffect, useState } from "react";

const n = (x: number) => String(x).replace(".", ",");
const day = (iso: string) => periodText(iso, iso);

/** The jars of a company with its own rule. dark = on the blue header of the phone. */
export function JarLines({ a, dark }: { a: AnnualBalance; dark?: boolean }) {
  const soft = dark ? "var(--on-dark-muted)" : "var(--steel)";
  if (a.needs_opening) return <div>Sisa cuti belum ada: saldo awal belum diisi HR.</div>;
  return (
    <div>
      <div>Sisa cuti tahunan: <b style={{ color: dark ? "var(--marigold)" : "var(--midnight)", fontSize: 17 }}>{n(a.left)}</b> hari</div>
      {(a.jars ?? []).map((j) => (
        <div key={j.year} style={{ marginTop: 4 }}>
          <b>{n(j.left)} hari</b> dari {j.year} <span style={{ color: soft }}>· pakai sampai {day(j.until)}</span>
        </div>
      ))}
      {!!a.debt && <div style={{ marginTop: 4 }}>Kurang {n(a.debt)} hari, dipotong dari cuti berikutnya</div>}
      {!!a.booked && <div style={{ marginTop: 4, color: soft }}>Sudah diajukan untuk nanti: {n(a.booked)} hari</div>}
      {a.next && <div style={{ marginTop: 4, color: soft }}>Bertambah {n(a.next.days)} hari pada {day(a.next.date)}</div>}
    </div>
  );
}

/** Asks the server a moment after the dates stop changing. null = nothing to show. */
export function useAnnualPreview(load: (start: string, end: string, half: boolean) => Promise<AnnualPreview | null>,
                                 on: boolean, start: string, end: string, half: boolean, key = ""): AnnualPreview | null {
  const [seen, setSeen] = useState<{ of: string; p: AnnualPreview | null } | null>(null);
  const of = on && start && end >= start ? `${key}|${start}|${end}|${half}` : "";
  useEffect(() => {
    if (!of) return;
    let live = true;
    const t = setTimeout(() => {
      load(start, end, half).then((p) => live && setSeen({ of, p })).catch(() => live && setSeen({ of, p: null }));
    }, 300);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [of]);
  return of && seen?.of === of ? seen.p : null;                             // never the answer for other dates
}

export function AnnualEffect({ p, start }: { p: AnnualPreview | null; start: string }) {
  if (!p) return null;
  const box = { fontSize: 13.5, borderRadius: 10, padding: "10px 12px", marginBottom: 12, lineHeight: 1.5 } as const;
  if (p.problem) return <div role="status" style={{ ...box, background: "var(--danger-light)", color: "var(--danger)" }}>{p.problem}</div>;
  return (
    <div role="status" style={{ ...box, background: "var(--paper-2)" }}>
      Sisa cuti pada {day(start)}: {n(p.before ?? 0)} hari<br />
      Setelah cuti ini ({n(p.days)} hari): <b>{n(p.after ?? 0)} hari</b>
    </div>
  );
}
