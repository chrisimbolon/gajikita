// =============================================================================
// === frontend/lib/overtimeInput.ts ===
// G17-6 (15 Nov 2026): the "Lembur dibayar" box in Tinjau per periode. HR types hours the way the SPL and the
// book write them: "2", "2,5", "2.5", "1:30", "0". Kept in minutes underneath.
// =============================================================================

/**
 * G24-2 (29 Nov 2026): the minutes the payroll pays, the same rounding as backend payroll/engine.round_overtime
 * (only in "Tarif tetap perusahaan"; PP 35 pays the exact minutes):
 *   nearest_half  to the nearest ½ hour, 15 minutes up       down_half  down to the ½ hour
 *   half_down     blocks 15/45: 1-15 -> 0, 16-45 -> ½, 46-60 -> 1 (DKCB)          anything else  exact
 * Rounding a rounded number gives the same number, so paying the rounded value changes nothing.
 */
export function paidMinutes(minutes: number, mode: string | undefined, rounding: string | undefined): number {
  const m = Math.max(0, Math.round(minutes || 0));
  if (mode !== "flat") return m;
  if (rounding === "nearest_half") return Math.floor(m / 30 + 0.5) * 30;
  if (rounding === "down_half") return Math.floor(m / 30) * 30;
  if (rounding === "half_down") return Math.max(0, Math.ceil(m / 30 - 0.5)) * 30;
  return m;
}

/** What the "Lembur dibayar" box starts with on an open day: the taps' proposal, up to the company limit on a working day. */
export function proposedPay(proposed: number, restDay: boolean, cap: number | null): number {
  return cap != null && !restDay ? Math.min(proposed, cap) : proposed;
}

/** Short name of the rounding, for a hint under the table. */
export function roundingText(mode: string | undefined, rounding: string | undefined): string {
  if (mode !== "flat") return "PP 35/2021: dibayar per menit, tanpa pembulatan.";
  if (rounding === "half_down") return "Dibulatkan blok 15/45 menit: 1–15 menit = 0, 16–45 = ½ jam, 46–60 = 1 jam.";
  if (rounding === "nearest_half") return "Dibulatkan ke ½ jam terdekat (15 menit ke atas).";
  if (rounding === "down_half") return "Dibulatkan ke bawah per ½ jam.";
  return "Tanpa pembulatan.";
}

/** Minutes for the box: 210 -> "3:30", 480 -> "8", 0 -> "0". */
export function hoursText(minutes: number | null | undefined): string {
  const m = Math.max(0, Math.round(minutes ?? 0));
  const h = Math.floor(m / 60), r = m % 60;
  return r ? `${h}:${String(r).padStart(2, "0")}` : String(h);
}

/** What HR typed -> minutes, or null when it is not a number of hours (then the button stays off). */
export function parseHours(text: string): number | null {
  const t = text.trim().replace(",", ".");
  if (t === "") return null;
  const hm = /^(\d{1,2}):([0-5]\d)$/.exec(t);
  if (hm) return Number(hm[1]) * 60 + Number(hm[2]);
  if (!/^\d{1,2}(\.\d{1,2})?$/.test(t)) return null;
  const minutes = Math.round(Number(t) * 60);
  return minutes <= 24 * 60 ? minutes : null;
}
