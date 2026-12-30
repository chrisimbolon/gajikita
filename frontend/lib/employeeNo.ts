// =============================================================================
// G48b (30 Des 2026): the next No. karyawan for «Tambah Karyawan», from the numbers the company already uses:
// DK01 … DK36 -> DK37, BWI-009 -> BWI-010. Only a suggestion: HR can type another one, and the server still refuses a
// number that is taken. "" when no number ends in digits (nothing to continue).
// =============================================================================
export function nextEmployeeNo(numbers: string[]): string {
  const groups = new Map<string, { count: number; max: number; width: number }>();
  for (const no of numbers) {
    const m = /^(.*?)(\d{1,9})$/.exec(no.trim());
    if (!m) continue;
    const g = groups.get(m[1]) ?? { count: 0, max: 0, width: 0 };
    groups.set(m[1], { count: g.count + 1, max: Math.max(g.max, Number(m[2])), width: Math.max(g.width, m[2].length) });
  }
  const best = [...groups].sort(([, a], [, b]) => b.count - a.count || b.max - a.max)[0];      // the way most people are numbered
  return best ? `${best[0]}${String(best[1].max + 1).padStart(best[1].width, "0")}` : "";
}
