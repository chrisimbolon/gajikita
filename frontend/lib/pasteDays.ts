// =============================================================================
// === frontend/lib/pasteDays.ts ===
// G36-1 (19 Des 2026): saldo awal pasted from Excel: one line per person, his name or No. Karyawan and the days left.
// Nothing is guessed: a name that fits two people, or nobody, is reported and not filled in.
// =============================================================================
export interface PastePerson { id: string; employee_no: string; full_name: string }
export interface PasteResult { values: Record<string, number[]>; unknown: string[]; unclear: string[] }

const clean = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/** "4,5", "4.5", "4½", "½", "12 hari" -> a number; anything else null. */
export function daysNumber(text: string): number | null {
  const t = text.trim().toLowerCase().replace(/\s*hari$/, "");
  const m = /^(\d{1,3})?\s*½$/.exec(t);
  if (m) return Number(m[1] ?? 0) + 0.5;
  return /^\d{1,3}([.,]\d{1,2})?$/.test(t) ? Number(t.replace(",", ".")) : null;
}

/** columns = how many numbers a line must end with (one per year). */
export function parseDays(text: string, people: PastePerson[], columns = 1): PasteResult {
  const out: PasteResult = { values: {}, unknown: [], unclear: [] };
  const byNo = new Map(people.map((p) => [clean(p.employee_no), p]));
  const words = people.map((p) => ({ p, name: clean(p.full_name), set: new Set(clean(p.full_name).split(" ")) }));
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    let cells = line.split(/\t|;|\s{2,}/).map((c) => c.trim()).filter(Boolean);
    if (cells.length < 1 + columns) {                                       // "Kamarol 12" typed by hand
      const parts = line.replace(/\s*hari$/i, "").split(/[\s:=]+/);
      cells = [parts.slice(0, -columns).join(" "), ...parts.slice(-columns)];
    }
    const numbers = cells.slice(-columns).map(daysNumber);
    const rest = cells.slice(0, -columns).filter(Boolean);
    if (numbers.some((n) => n === null) || rest.length === 0) {
      if (/\d/.test(line)) out.unclear.push(line);                          // a title line has no number: skipped
      continue;
    }
    const days = numbers as number[];
    let found = rest.map((c) => byNo.get(clean(c))).find(Boolean) ?? null;
    if (!found) {
      const name = clean(rest.filter((c) => daysNumber(c) === null).join(" "));
      if (!name) { out.unknown.push(line); continue; }
      const same = words.filter((w) => w.name === name);
      const part = same.length ? same : words.filter((w) => name.split(" ").every((x) => w.set.has(x)));
      if (part.length > 1) { out.unclear.push(line); continue; }
      found = part[0]?.p ?? null;
    }
    if (!found) { out.unknown.push(line); continue; }
    if (out.values[found.id]) { out.unclear.push(line); continue; }         // twice in the list: the first one stays
    out.values[found.id] = days;
  }
  return out;
}
