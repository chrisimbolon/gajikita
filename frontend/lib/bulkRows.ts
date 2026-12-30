// =============================================================================
// === frontend/lib/bulkRows.ts ===
// G45-2b (28 Des 2026): the rows of «Isi sekaligus → Isi di tabel», without React: a new row, pasting from Excel, what
// a row gives while typing, and what is sent. The figures here are a help while typing only; what is saved and paid is
// what the server's Pratinjau says (production_bulk.py). They follow piece_rates.py: Jadi hari counts a date once, a
// bagi hasil trip takes the fare that applies on its date.
// =============================================================================
import type { BulkBody, BulkJenis, BulkOptions } from "@/lib/api/productionBulk";

/** jenis: "entry:<code>" | "fuel:<code>" | "item:<code>" (one list in the table) */
export interface Draft {
  key: string; date: string; employee: string; jenis: string; route: string; tool: string; quantity: string;
  price: string; note: string; day: string; reason: string;
  bad?: Partial<Record<Field, string>>;                 // pasted text that matched nothing in the list
}
export const FIELDS = ["date", "employee", "jenis", "route", "tool", "quantity", "price", "note"] as const;   // paste order
export type Field = (typeof FIELDS)[number];
export const TABLE_MAX = 300;                           // more than this: the Excel is the better tool

let n = 0;
export const newKey = () => `r${Date.now().toString(36)}${(n += 1)}`;
export const emptyRow = (): Draft => ({ key: newKey(), date: "", employee: "", jenis: "", route: "", tool: "", quantity: "",
                                        price: "", note: "", day: "", reason: "" });
/** The next line of the same person's sheet: everything but the number, the note and the exception. */
export const nextRow = (r?: Draft): Draft =>
  r ? { ...emptyRow(), date: r.date, employee: r.employee, jenis: r.jenis, route: r.route, tool: r.tool } : emptyRow();
/** Nothing typed yet (a row that only copied the one above counts as empty too). */
export const isEmpty = (r: Draft) => !r.quantity.trim() && !r.day && !r.note.trim() && !r.reason.trim() && !Object.keys(r.bad ?? {}).length;

export const norm = (t: string) => t.toLowerCase().replace(/[^a-z0-9]/g, "");
export const splitJenis = (j: string): [string, string] => {
  const i = j.indexOf(":");
  return i < 0 ? ["", ""] : [j.slice(0, i), j.slice(i + 1)];
};
export const rateOf = (o: BulkOptions, j: string): BulkJenis | undefined => {
  const [type, code] = splitJenis(j);
  return type === "item" ? undefined : o.jenis.find((x) => x.code === code);
};
export const routeNames = (j?: BulkJenis) => {
  const seen = new Map<string, string>();
  for (const r of j?.routes ?? []) seen.set(r.code, r.name);
  return [...seen].map(([code, name]) => ({ code, name }));
};

/** What a jenis uses: the other cells are greyed out and not sent. A staff login has no price (no rate is sent to it). */
export function uses(o: BulkOptions, jenis: string) {
  const [type] = splitJenis(jenis);
  const r = rateOf(o, jenis);
  return {
    date: type !== "item", route: type === "entry" && !!r?.shared, tool: type === "fuel" || (type === "entry" && !!r && !r.counted),
    quantity: !(type === "entry" && r?.counted), price: type === "fuel" && r?.rate !== undefined, day: type === "entry" && !!(r?.per_day || r?.counted),
    unit: type === "item" ? "rupiah" : type === "fuel" ? "liter" : r?.counted ? "" : r?.entry_unit ?? "",
  };
}

/** "7,5" / "7.5" / "2" -> number; anything else (also "1.234") -> null, as the server reads it. */
export function qty(text: string): number | null {
  const t = text.trim().replace(/\s/g, "");
  if (/^\d+(,\d{1,2})?$/.test(t) || /^\d+\.\d{1,2}$/.test(t)) return Number(t.replace(",", "."));
  return null;
}
/** "18.500" / "18500" -> 18500 */
export function money(text: string): number | null {
  const t = text.trim().replace(/^Rp\s*/i, "");
  if (/^\d{1,3}(\.\d{3})+$/.test(t)) return Number(t.replace(/\./g, ""));
  return /^\d+$/.test(t) ? Number(t) : null;
}

const MONTHS = ["jan", "feb", "mar", "apr", "mei", "jun", "jul", "agu", "sep", "okt", "nov", "des"];
const ENGLISH: Record<string, number> = { may: 5, aug: 8, oct: 10, dec: 12, agt: 8 };
/** 28-10-2026, 28/10/26, 2026-10-28, 28 Okt 2026, 28-Oct-26 -> 2026-10-28; else null. Day first, as HR writes it. */
export function dateOf(text: string): string | null {
  const t = text.trim().toLowerCase();
  let y = 0, m = 0, d = 0;
  let x = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t);
  if (x) [y, m, d] = [Number(x[1]), Number(x[2]), Number(x[3])];
  else if ((x = /^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{2}|\d{4})$/.exec(t))) [d, m, y] = [Number(x[1]), Number(x[2]), Number(x[3])];
  else if ((x = /^(\d{1,2})[-/ ]([a-z]{3})[a-z]*[-/ ](\d{2}|\d{4})$/.exec(t))) {
    [d, m, y] = [Number(x[1]), MONTHS.indexOf(x[2]) + 1 || ENGLISH[x[2]] || 0, Number(x[3])];
  } else return null;
  if (y < 100) y += 2000;
  if (m < 1 || m > 12 || d < 1 || d > new Date(y, m, 0).getDate()) return null;
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** Cells copied from Excel: rows by line, cells by tab; a quoted cell may hold a line break. */
export function cellsOf(text: string): string[][] {
  const out: string[][] = [[]];
  let cell = "", quoted = false;
  const t = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
  for (let i = 0; i < t.length; i += 1) {
    const c = t[i];
    if (quoted) {
      if (c === '"' && t[i + 1] === '"') { cell += '"'; i += 1; } else if (c === '"') quoted = false; else cell += c;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === "\t" || c === "\n") { out[out.length - 1].push(cell); cell = ""; if (c === "\n") out.push([]); }
    else cell += c;
  }
  out[out.length - 1].push(cell);
  return out.map((r) => r.map((v) => v.replace(/\s+/g, " ").trim()));
}

function put(o: BulkOptions, r: Draft, f: Field, text: string): Draft {
  const bad = { ...(r.bad ?? {}) };
  delete bad[f];
  const done = (v: string | null | undefined): Draft => {
    if (v || !text) return { ...r, [f]: v ?? "", bad };
    return { ...r, [f]: "", bad: { ...bad, [f]: text } };
  };
  const k = norm(text);
  if (f === "date") return done(dateOf(text));
  if (f === "employee") {
    const all = [...o.people, ...o.item_people];
    const hit = all.find((p) => norm(p.employee_no) === k) ?? all.find((p) => norm(p.full_name) === k);
    return done(hit?.id);
  }
  if (f === "jenis") {
    const j = o.jenis.find((x) => norm(x.label) === k);
    if (j) return done(`entry:${j.code}`);
    const shared = o.jenis.filter((x) => x.shared);
    if (k === "isisolar" || k === "solar") return done(shared.length === 1 ? `fuel:${shared[0].code}` : null);
    const c = o.components.find((x) => norm(x.label) === k);
    return done(c && `item:${c.code}`);
  }
  if (f === "route") {
    const own = rateOf(o, r.jenis);
    const list = own?.shared ? routeNames(own) : o.jenis.flatMap((j) => routeNames(j));
    return done(list.find((x) => norm(x.name) === k)?.code);
  }
  if (f === "tool") return done(o.tools.find((x) => norm(x) === k) ?? text);
  // G45-2b-1: Excel copies what it shows: "8 Jam", "2 Trip", "Rp 18.500"
  const plain = f === "quantity" || f === "price" ? text.replace(/^Rp\.?\s*/i, "").replace(/^([\d.,]+)\s*[a-z][a-z0-9]*$/i, "$1") : text;
  return done(plain === "-" ? "" : plain);
}

const TITLES: Record<string, Field | "skip"> = {
  tanggal: "date", tgl: "date", karyawan: "employee", nokaryawan: "employee", nama: "employee", jenis: "jenis", komponen: "jenis",
  rute: "route", alatkendaraan: "tool", kendaraan: "tool", namakendaraan: "tool", jumlah: "quantity", jumlahrp: "quantity",
  liter: "quantity", hargaperliterrp: "price", hargasolarl: "price", pekerjaancatatan: "note", pekerjaan: "note", catatan: "note",
  deskripsi: "note", satuan: "skip", hitunghari: "skip", alasan: "skip",
};
/** The columns of a copied title row ("Tanggal | No. Karyawan | Nama | …"), or null when line isn't one. */
function titled(line: string[]): (Field | null)[] | null {
  const got = line.map((c) => TITLES[norm(c)]);
  if (got.filter(Boolean).length < 2) return null;
  const used = new Set<Field>();
  return got.map((f) => {
    if (!f || f === "skip" || used.has(f)) return null;              // Nama beside No. Karyawan: the number decides
    used.add(f);
    return f;
  });
}

/** Paste like a spreadsheet: from the cell the cursor is in, to the right and down; new rows are added as needed and
 *  copy person, jenis, route and vehicle from the row above. With a title row in the copy, the titles decide. */
export function paste(o: BulkOptions, rows: Draft[], at: number, field: Field, text: string): Draft[] {
  let cells = cellsOf(text);
  const start = FIELDS.indexOf(field);
  const heads = cells.length > 1 ? titled(cells[0]) : null;
  if (heads) cells = cells.slice(1);
  const out = [...rows];
  cells.forEach((line, i) => {
    if (line.every((c) => c === "")) return;
    const y = at + i;
    while (out.length <= y) out.push(nextRow(out[out.length - 1]));
    let r = out[y];
    if (y > 0 && isEmpty(r) && !r.date && !r.employee && !r.jenis) r = { ...nextRow(out[y - 1]), key: r.key };   // G45-2b-1: a blank row copies too
    // jenis before route: the route list depends on it
    const order = line.map((v, x) => ({ v, f: heads ? heads[x] : FIELDS[start + x] }))
      .filter((c): c is { v: string; f: Field } => !!c.f);
    for (const c of [...order.filter((x) => x.f !== "route"), ...order.filter((x) => x.f === "route")]) r = put(o, r, c.f, c.v);
    out[y] = r;
  });
  return out;
}

/** G48: the dates a row may have: its own rate's in this payroll (1–31 Des), else the payroll's period. */
export const rowSpan = (o: BulkOptions, jenis: string) => {
  const r = rateOf(o, jenis);
  return { start: r?.start ?? o.period.start, end: r?.end ?? o.period.end };
};
/** Every date is before (-1) or after (1) its period: the wrong month is open, not every row is wrong. 0: go on. */
export function otherMonth(o: BulkOptions, rows: Draft[]): -1 | 0 | 1 {
  const days = rows.filter((r) => r.date).map((r) => ({ d: r.date, ...rowSpan(o, r.jenis) }));
  if (days.length === 0) return 0;
  return days.every((x) => x.d < x.start) ? -1 : days.every((x) => x.d > x.end) ? 1 : 0;
}
export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number);
  const n = y * 12 + (m - 1) + by;
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, "0")}`;
}

export interface Live { text: string; amount?: number; half?: boolean }
const tidy = (v: number) => String(Math.round(v * 100) / 100).replace(".", ",").replace(/^0,5$/, "½");

/** key -> what the row gives as typed ("1 hari", 175000), counting only the rows of this table. */
export function live(o: BulkOptions, rows: Draft[]): Map<string, Live> {
  const out = new Map<string, Live>();
  const total = new Map<string, number>(), fix = new Map<string, number>(), first = new Map<string, number>();
  const day = (r: Draft) => `${r.employee}|${r.jenis}|${r.date}`;
  for (const r of rows) {
    if (!rateOf(o, r.jenis)?.per_day || !r.employee || !r.date) continue;
    total.set(day(r), (total.get(day(r)) ?? 0) + (qty(r.quantity) ?? 0));
    if (r.day) fix.set(day(r), r.day === "½" ? 0.5 : Number(r.day));
  }
  rows.forEach((r, i) => {
    const [type] = splitJenis(r.jenis);
    if (!r.jenis || !r.employee) return;
    if (type === "item") {
      const v = money(r.quantity);
      const c = o.components.find((x) => `item:${x.code}` === r.jenis);
      if (v) out.set(r.key, { text: c?.kind === "deduction" ? "potongan" : "tambahan", amount: c?.kind === "deduction" ? -v : v });
      return;
    }
    const j = rateOf(o, r.jenis);
    if (!j || !r.date) return;
    const rate = j.rate === undefined ? undefined : Number(j.own_rates?.[r.employee] ?? j.rate);
    if (j.counted) {
      if (r.day) out.set(r.key, { text: `${r.day} ${j.unit}`, amount: rate === undefined ? undefined : Number(r.day) * rate });
      return;
    }
    const q = qty(r.quantity);
    if (!q) return;
    if (type === "fuel") {
      const p = money(r.price) ?? (j.fuel_rate ? Number(j.fuel_rate) : undefined);
      out.set(r.key, { text: "solar", amount: p === undefined || j.fuel_rate === undefined ? undefined : -q * p });
    } else if (j.shared) {
      const fare = j.routes.filter((x) => x.code === r.route && (!x.from || x.from <= r.date))
        .sort((a, b) => a.from.localeCompare(b.from)).pop()?.fare_amount;
      out.set(r.key, { text: `${tidy(q)} ${j.entry_unit}`, amount: fare === undefined ? undefined : q * Number(fare) });
    } else if (j.per_day) {
      const k = day(r);
      if (first.has(k)) { out.set(r.key, { text: `ikut baris ${first.get(k)! + 1}` }); return; }
      first.set(k, i);
      const v = fix.get(k) ?? ((total.get(k) ?? 0) >= Number(j.per_day.full_from) ? 1 : j.per_day.short === "half" ? 0.5 : 0);
      out.set(r.key, { text: `${tidy(v)} ${j.unit}`, amount: rate === undefined ? undefined : v * rate, half: v < 1 });
    } else out.set(r.key, { text: `${tidy(q)} ${j.unit}`, amount: rate === undefined ? undefined : q * rate });
  });
  return out;
}

/** What is sent. Cells a jenis doesn't use stay behind. */
export function toBody(o: BulkOptions, r: Draft): BulkBody {
  const [type, code] = splitJenis(r.jenis);
  const u = uses(o, r.jenis);
  return { type: (type || "entry") as BulkBody["type"], code, employee: r.employee, date: u.date ? r.date : "",
           route: u.route ? r.route : "", tool: u.tool ? r.tool.trim() : "", quantity: u.quantity ? r.quantity.trim() : "",
           price: u.price ? r.price.trim() : "", note: r.note.trim(), day: u.day ? r.day : "", reason: u.day ? r.reason.trim() : "" };
}
