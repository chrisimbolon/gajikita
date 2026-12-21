// =============================================================================
// === frontend/lib/guide/rules.ts ===
// G30-2 (10 Des 2026): the company's own rules in plain words, for the "Di perusahaan Anda" boxes in the Panduan.
// The guide text is the same for every company; these sentences come from that company's settings, so each
// tenant reads its own numbers and nobody keeps a separate copy up to date.
// =============================================================================
import type { KasbonRulesJson } from "@/lib/api/kasbon";
import type { LateRuleVersion, PayrollSettings } from "@/lib/api/payroll";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
export const rp = (v: string | number | null | undefined) =>
  "Rp " + new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(Number(v ?? 0) || 0);
const hm = (t: string | null | undefined) => (t || "").slice(0, 5);
export const dateText = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return y && m && d ? `${d} ${MONTHS[m - 1]} ${y}` : iso;
};
const half = (h: number) => (h === 2 ? "1 hari" : "½ hari");

export function periodLines(s: PayrollSettings): string[] {
  const d = Number(s.period_start_day) || 1;
  return [
    d <= 1 ? "Periode gaji: bulan kalender (tanggal 1 sampai akhir bulan)."
           : `Periode gaji: tanggal ${d} sampai tanggal ${d - 1} bulan berikutnya.`,
    s.pay_day ? `Gajian tanggal ${s.pay_day}.` : "",
  ].filter(Boolean);
}

/** The late rule versions with their dates; "sekarang" marks the one in force today. */
export function lateLines(s: PayrollSettings, today: string): string[] {
  const out: string[] = [];
  const fine = Number(s.late_fine_per_minute) || 0;
  const tol = Number(s.late_tolerance_minutes) || 0;
  out.push(fine > 0
    ? `Terlambat dipotong ${rp(fine)} per menit, setelah toleransi ${tol} menit (terlambat 13 menit, toleransi ${tol} → dipotong ${Math.max(0, 13 - tol)} menit).`
    : "Terlambat tidak dipotong per menit.");
  const versions: LateRuleVersion[] = [...(s.late_rules ?? [])].sort((a, b) => (a.from ?? "").localeCompare(b.from ?? ""));
  const nowIdx = versions.reduce((k, v, i) => (!v.from || v.from <= today ? i : k), -1);
  versions.forEach((v, i) => {
    const parts: string[] = [];
    if (v.late) parts.push(`terlambat ${v.late.minutes} menit atau lebih = potong ${half(v.late.halves)}`);
    if (v.early) parts.push(`pulang cepat ${v.early.minutes} menit atau lebih = potong ${half(v.early.halves)}`);
    if (!parts.length) return;
    const when = v.from ? `Mulai ${dateText(v.from)}` : "Sejak awal";
    const tag = i === nowIdx ? " (berlaku sekarang)" : v.from && v.from > today ? " (akan berlaku)" : " (sudah diganti)";
    out.push(`${when}: ${parts.join("; ")}${tag}.`);
  });
  if (s.single_tap_half_day) out.push("Tap sekali dalam sehari (hanya masuk atau hanya pulang) = potong ½ hari, kecuali HR memaafkan atau mengisi jamnya.");
  if (s.late_permit_fine) out.push("Izin terlambat yang disetujui atasan: tidak dipotong ½ / 1 hari, tetapi denda per menit tetap.");
  else out.push("Izin terlambat yang disetujui atasan: hari itu tidak dihitung terlambat bila datang sampai jam izinnya.");
  return out;
}

export function mealLines(s: PayrollSettings): string[] {
  const out: string[] = [];
  const meal = rp(s.meal_allowance);
  switch (s.meal_rule) {
    case "none": out.push("Tidak ada uang makan otomatis."); break;
    case "overtime_day": out.push(`Uang makan ${meal} per hari lembur.`); break;
    case "present_day": out.push(`Uang makan ${meal} per hari hadir.`); break;
    case "late_out":
      out.push(`Uang makan ${meal} bila pulang jam ${hm(s.meal_late_after)} atau lebih`
               + (s.meal_needs_overtime ? " dan lembur hari itu disetujui (karyawan yang tidak berhak lembur: cukup jam pulangnya)." : "."));
      break;
  }
  if (s.meal_rule !== "none" && s.meal_midnight_extra) out.push("Uang makan 1x lagi bila pulang jam 00:00 atau lebih.");
  if (Number(s.breakfast_allowance) > 0) {
    out.push(`Uang sarapan ${rp(s.breakfast_allowance)} bila masuk sebelum jam ${hm(s.breakfast_before)}`
             + (s.breakfast_needs_overtime ? " dan hari itu ada lembur yang dibayar." : "."));
  }
  return out;
}

const ROUNDING: Record<string, string> = {
  exact: "dihitung per menit",
  nearest_half: "dibulatkan ke 0,5 jam terdekat",
  down_half: "dibulatkan ke bawah per 0,5 jam",
  half_down: "blok 15/45 menit (1–15 menit = 0, 16–45 = ½ jam, 46–60 = 1 jam)",
};
export function overtimeLines(s: PayrollSettings): string[] {
  // G30-2b: the minimum is read first, then how the minutes above it are rounded (one rule, in the order HR thinks).
  const min = Number(s.overtime_min_minutes) || 0;
  const rounding = ROUNDING[s.overtime_rounding] ?? "dibulatkan sesuai pengaturan";
  return [
    s.overtime_mode === "flat" ? `Lembur dibayar tarif tetap ${rp(s.flat_overtime_hour)} per jam.`
                               : "Lembur dibayar sesuai PP 35/2021 (1/173 × upah sebulan, 1,5× jam pertama, 2× berikutnya).",
    min > 0 ? `Lembur kurang dari ${min} menit tidak dihitung. Bila ${min} menit atau lebih, menitnya ${rounding}.`
            : `Menit lembur ${rounding}.`,
    s.overtime_source === "spl" ? "Lembur dibayar bila ada SPL; jamnya dari finger."
                                : "Lembur dibayar setelah diputuskan HR (Perlu Tinjau → Lembur, atau dari file rekap).",
  ];
}

export function nightLines(s: PayrollSettings): string[] {
  const rules = s.night_ot_rules ?? [];
  if (!rules.length) return ["Tidak ada aturan khusus untuk lembur lewat tengah malam."];
  return rules.map((r) => `Pulang ${r.until ? `sampai jam ${hm(r.until)}` : "lebih dari itu"} → besoknya ${r.start ? `masuk jam ${hm(r.start)} (tidak dihitung terlambat)` : "libur"}.`);
}

export function kasbonLines(k: KasbonRulesJson | null | undefined): string[] {
  if (!k || !k.enabled) return ["Pengajuan kasbon dari HP belum dibuka. Kasbon dicatat HR di Payroll → Pinjaman & kasbon."];
  const out = [`Karyawan mengajukan dari HP; diputuskan oleh ${k.approver === "atasan_hr" ? "atasan dulu, lalu HR" : "HR / finance"}.`];
  if (k.limit) {
    const lim = k.limit.kind === "rp" ? rp(k.limit.value) : `${k.limit.value}% gaji pokok`;
    out.push(`Batas kasbon sebulan: ${lim}. Di atas batas: ${k.above_limit === "block" ? "tidak bisa diajukan" : "boleh diajukan, perlu persetujuan khusus"}.`);
  } else out.push("Tidak ada batas kasbon sebulan.");
  if (k.ask_until_day) out.push(`Pengajuan dari HP sampai tanggal ${k.ask_until_day} tiap periode; sesudahnya hanya HR yang mencatat.`);   // G37-K
  out.push(k.cutoff_day ? `Uang yang diserahkan sampai tanggal ${k.cutoff_day} dipotong di gajian bulan itu; sesudahnya di gajian bulan berikutnya.`
                        : "Dipotong di payroll periode tanggal uangnya diserahkan.");
  out.push(k.installment ? `Pinjaman cicilan boleh diajukan dari HP (paling lama ${k.max_months} bulan).` : "Pinjaman cicilan dicatat HR, tidak lewat HP.");
  return out;
}
