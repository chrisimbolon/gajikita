"use client";
// G35-1 (19 Des 2026): which days a worker may still ask for, and until when (lupa finger, tugas luar). The dates come
// from the company's own setting (backend apps/attendance/ask_deadline.py, open_periods).
import { AskPeriod, askPeriodText } from "@/lib/askDeadline";

export default function AskUntil({ periods }: { periods?: AskPeriod[] }) {
  if (!periods?.length) return null;
  return (
    <div style={{ marginTop: 8, padding: "8px 10px", borderRadius: 8, background: "var(--paper-2)", fontSize: 13.5 }}>
      <b>Masih bisa diajukan</b>
      {periods.map((p) => <div key={p.start}>Tanggal {askPeriodText(p)}</div>)}
    </div>
  );
}
