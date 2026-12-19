// =============================================================================
// === frontend/lib/askDeadline.ts ===
// G35-1 (19 Des 2026): until when a worker may ask for a past day. The same dates as backend
// apps/attendance/ask_deadline.py (last_day) and payroll/engine.py (period_for, pay_date_for), so Pengaturan payroll
// can show the real date while HR types. Dates are plain days: UTC midnight, never a clock time.
// =============================================================================
const DAY = 86400000;
const at = (y: number, m: number, d: number) => new Date(Date.UTC(y, m, d));
/** Day d of month m (0-11, may run over), or the month's last day when it is shorter. */
const clamp = (y: number, m: number, d: number) => at(y, m, Math.min(d, at(y, m + 1, 0).getUTCDate()));
const iso = (d: Date) => d.toISOString().slice(0, 10);

/** The payroll period holding a date ("YYYY-MM-DD"). startDay 26: 20 Okt -> 26 Sep - 25 Okt. */
export function periodOf(dateISO: string, startDay: number): { start: string; end: string } {
  const d = new Date(`${dateISO}T00:00:00Z`);
  const y = d.getUTCFullYear();
  if (startDay <= 1) return { start: iso(at(y, d.getUTCMonth(), 1)), end: iso(at(y, d.getUTCMonth() + 1, 0)) };
  const m = d.getUTCMonth() + (d.getUTCDate() >= startDay ? 1 : 0);
  return { start: iso(clamp(y, m - 1, startDay)), end: iso(new Date(clamp(y, m, startDay).getTime() - DAY)) };
}

/** The last day to ask; capped = it had to stop the day before payday. */
export function lastAskDay(periodEnd: string, payDay: number, days: number): { until: string; capped: boolean } {
  const end = new Date(`${periodEnd}T00:00:00Z`);
  const y = end.getUTCFullYear(), m = end.getUTCMonth();
  const same = clamp(y, m, payDay);
  const pay = same > end ? same : clamp(y, m + 1, payDay);
  const wanted = end.getTime() + days * DAY, latest = pay.getTime() - DAY;
  return { until: iso(new Date(Math.max(end.getTime(), Math.min(wanted, latest)))), capped: wanted > latest };
}

const SHORT = new Intl.DateTimeFormat("id-ID", { timeZone: "UTC", day: "numeric", month: "short" });
/** "2026-12-30" -> "30 Des" */
export const shortDay = (dateISO: string) => SHORT.format(new Date(`${dateISO}T00:00:00Z`));

export interface AskPeriod { start: string; end: string; until: string }
/** The phone's line: "26 Nov – 25 Des: sampai 30 Des". */
export const askPeriodText = (p: AskPeriod) => `${shortDay(p.start)} – ${shortDay(p.end)}: sampai ${shortDay(p.until)}`;
