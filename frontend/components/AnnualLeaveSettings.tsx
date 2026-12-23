"use client";
// =============================================================================
// === frontend/components/AnnualLeaveSettings.tsx ===
// G36-1 (19 Des 2026): Pengaturan cuti → "Jatah cuti tahunan" (12 days at once or 1 a month, when the leftovers end,
// from when) and "Saldo awal" (what everyone still had when the rule started). Each has its own Simpan: they change
// everyone's sisa cuti, so they never go along with another setting by accident.
// Without a rule the company keeps "12 hari setiap 1 Januari, hangus 31 Desember".
// G41 (23 Des 2026): "Awal periode gaji" (the day arrives on the payroll period's first day, e.g. the 26th, and belongs
// to that period's pay month: 26 Des 2026 = cuti 2027), "Sisa cuti sebelum aturan ini" (dibawa / mulai dari 0) and
// "Karyawan baru" (12 hari sekaligus / 1 hari setiap bulan setelah 12 bulan, with the UU warning).
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { AnnualPage, AnnualRule, CARRY_CHOICES, SavedRule, annualLeaveApi, lastDay, longDate, periodBegins, periodLabel }
  from "@/lib/api/annualLeave";
import { daysNumber, parseDays } from "@/lib/pasteDays";
import { AlertTriangle, Info, Loader2, Save } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

type Msg = { ok: boolean; text: string } | null;
const hint = { fontSize: 13, color: "var(--steel)" } as const;
const title = { fontSize: 16, fontWeight: 800, color: "var(--midnight)" } as const;
const show = (x: number | null | undefined) => (x === null || x === undefined ? "" : String(x).replace(".", ","));
const Spin = () => <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />;
const Said = ({ m }: { m: Msg }) => (m
  ? <div role="status" style={{ marginTop: 10, fontSize: 14, color: m.ok ? "var(--workshop)" : "var(--danger)" }}>{m.text}</div> : null);

const gives = (r: AnnualRule, day: number) => (!r.monthly ? "12 hari setiap 1 Januari"
  : r.credit === "period" ? (day > 1 ? `1 hari setiap tanggal ${day} (awal periode gaji)` : "1 hari setiap awal bulan")
  : `1 hari setiap ${r.credit === "end" ? "akhir" : "awal"} bulan`);
const amber = { background: "#FFF4E0", color: "#8A5A00", borderRadius: 8, padding: "8px 10px", fontSize: 12, marginTop: 6,
                display: "flex", gap: 6, alignItems: "flex-start" } as const;

/** What HR starts from: the last rule, or (none yet) the next 1 January. */
function firstForm(p: AnnualPage): AnnualRule {
  const last = p.rules[p.rules.length - 1];
  if (last) return { start: last.start, monthly: last.monthly, credit: last.credit, carry_months: last.carry_months,
                     opening: last.opening ?? "carry", newcomer: last.newcomer ?? "lump" };
  const january = p.starts.find((d) => d > p.today && d.slice(5) === "01-01") ?? p.starts[p.starts.length - 1];
  return { start: january, monthly: false, credit: "end", carry_months: 0, opening: "carry", newcomer: "lump" };
}

/** G41: the payroll day a rule uses: its own (saved, running) or Pengaturan payroll's today. */
function dayOf(page: AnnualPage, form: AnnualRule, same?: SavedRule): number {
  if (form.credit !== "period" || !form.monthly) return 0;
  return same?.started && same.credit === "period" ? same.period_day : page.period_day;
}
const beginsOf = (form: AnnualRule, day: number) => (day ? periodBegins(form.start, day) : form.start);

/** readOnly (G38-3): a Staf HR reads the rule and the saldo awal; the page puts it in a disabled fieldset and the
 *  buttons that change something are left out. */
export default function AnnualLeaveSettings({ readOnly = false }: { readOnly?: boolean }) {
  const [page, setPage] = useState<AnnualPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { annualLeaveApi.get().then(setPage).catch((e) => setError(readErrors(e).summary)); }, []);
  if (error) return <div className="card" style={{ marginBottom: 14, color: "var(--danger)" }}>{error}</div>;
  if (!page) return <div className="card" style={{ marginBottom: 14 }}><Spin /></div>;
  return (
    <>
      <RuleCard page={page} onPage={setPage} readOnly={readOnly} />
      {page.years.length > 0 && (
        <OpeningCard key={`${page.as_of}|${page.years.map((y) => y.year).join()}`} page={page} onPage={setPage} readOnly={readOnly} />
      )}
    </>
  );
}

function RuleCard({ page, onPage, readOnly }: { page: AnnualPage; onPage: (p: AnnualPage) => void; readOnly: boolean }) {
  const [form, setForm] = useState<AnnualRule>(() => firstForm(page));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const last = page.rules[page.rules.length - 1];
  const running = [...page.rules].reverse().find((r) => r.started);
  const same = page.rules.find((r) => r.start === form.start);
  const firstRule = page.rules.length === 0 || form.start <= page.rules[0].start;
  const changed = !same || same.monthly !== form.monthly || same.carry_months !== form.carry_months
                  || (form.monthly && same.credit !== form.credit)
                  || (firstRule && (same.opening ?? "carry") !== form.opening)
                  || (form.monthly && (same.newcomer ?? "lump") !== form.newcomer);
  const year = Number(form.start.slice(0, 4));
  const day = dayOf(page, form, same);
  const begins = beginsOf(form, day);
  const zero = firstRule && form.opening === "zero";
  const slow = form.monthly && form.newcomer === "monthly";
  const drift = page.rules.find((r) => r.started && r.credit === "period" && r.monthly && r.period_day !== page.period_day);
  const body = (): AnnualRule => ({ ...form, credit: form.monthly ? form.credit : "end",
                                    newcomer: form.monthly ? form.newcomer : "lump",
                                    opening: firstRule ? form.opening : (same?.opening ?? "carry") });

  const run = async (go: () => Promise<AnnualPage>, text: string) => {
    setBusy(true); setMsg(null);
    try { const p = await go(); onPage(p); setForm(firstForm(p)); }
    catch (e) { setMsg({ ok: false, text: readErrors(e).summary }); setBusy(false); return; }
    setBusy(false); setMsg({ ok: true, text });
  };
  const save = () => {
    if (same?.started && !window.confirm(`Aturan ini sudah berjalan sejak ${longDate(same.begins ?? form.start)}. `
        + "Sisa cuti semua karyawan dihitung ulang sejak tanggal itu. Lanjutkan?")) return;
    run(() => annualLeaveApi.saveRule(body()), "Aturan cuti tahunan disimpan.");
  };
  const undo = () => {
    if (!last || !window.confirm(`Batalkan aturan yang mulai ${longDate(last.begins ?? last.start)}?`)) return;
    run(() => annualLeaveApi.cancelRule(), "Aturan dibatalkan.");
  };

  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <div style={title}>Jatah cuti tahunan</div>
      <div style={{ ...hint, margin: "2px 0 10px" }}>
        {page.rules.length === 0
          ? "Sekarang: 12 hari setiap 1 Januari, dan sisanya hangus 31 Desember. Pilih aturan lain di sini bila perlu."
          : page.rules.map((r) => (
              <div key={r.start}>{r.started ? "Berjalan sejak" : "Mulai"} <b>{longDate(r.begins ?? r.start)}</b>: {
                gives(r, r.period_day)}, sisa {r.carry_months ? `berlaku ${r.carry_months} bulan setelah tahunnya` : "hangus 31 Desember"}
                {r.opening === "zero" && ", sisa sebelumnya tidak dibawa"}
                {r.opening === "zero" && r.zero_from && !r.started && ` (sisa lama sudah 0 sejak ${longDate(r.zero_from)})`}
                {r.monthly && r.newcomer === "monthly" && ", karyawan baru: 1 hari setiap bulan setelah 12 bulan"}</div>
            ))}
      </div>
      {drift && (
        <div style={{ ...amber, marginBottom: 10 }}>
          <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>Periode gaji sekarang mulai tanggal {page.period_day}, tetapi cuti masih bertambah setiap tanggal {drift.period_day}.
            Hari cuti yang sudah diberikan tidak berpindah. Untuk ikut tanggal baru, buat aturan baru mulai 1 Januari.</span>
        </div>
      )}

      <label className="label" htmlFor="al-gives">Cuti tahunan diberikan</label>
      <select id="al-gives" className="input" style={{ width: "100%" }} value={form.monthly ? "month" : "year"}
              onChange={(e) => setForm({ ...form, monthly: e.target.value === "month" })}>
        <option value="year">12 hari sekaligus, setiap 1 Januari</option>
        <option value="month">1 hari setiap bulan</option>
      </select>

      {form.monthly && (
        <>
          <label className="label" htmlFor="al-credit" style={{ marginTop: 12 }}>Hari cuti masuk</label>
          <select id="al-credit" className="input" style={{ width: "100%" }} value={form.credit}
                  onChange={(e) => setForm({ ...form, credit: e.target.value as AnnualRule["credit"] })}>
            <option value="period">Awal periode gaji (tanggal {dayOf(page, { ...form, credit: "period" }, same) || 1})</option>
            <option value="end">Akhir bulan (setelah bulan itu selesai)</option>
            <option value="start">Awal bulan (tanggal 1)</option>
          </select>
          {form.credit === "period" && (
            <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 4 }}>
              Ikut periode gaji di Pengaturan payroll. Hari cuti tanggal {day || 1} masuk ke cuti tahun bulan gajinya
              {day > 1 && ` (tanggal ${day} Desember = cuti tahun berikutnya)`}.
            </div>
          )}
        </>
      )}

      <label className="label" htmlFor="al-carry" style={{ marginTop: 12 }}>Sisa cuti berlaku sampai</label>
      <select id="al-carry" className="input" style={{ width: "100%" }} value={form.carry_months}
              onChange={(e) => setForm({ ...form, carry_months: Number(e.target.value) })}>
        {CARRY_CHOICES.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>

      <label className="label" htmlFor="al-start" style={{ marginTop: 12 }}>Aturan ini mulai</label>
      <select id="al-start" className="input" style={{ width: "100%" }} value={form.start}
              onChange={(e) => setForm({ ...form, start: e.target.value })}>
        {page.starts.map((d) => <option key={d} value={d}>{day ? periodLabel(d, day) : longDate(d)}</option>)}
      </select>
      {running && form.start !== running.start && (
        <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 4 }}>
          Aturan baru. Cuti sebelum {longDate(begins)} tetap mengikuti aturan lama.
        </div>
      )}

      {firstRule && (
        <fieldset style={{ border: 0, padding: 0, margin: "12px 0 0" }}>
          <legend className="label">Sisa cuti sebelum aturan ini</legend>
          {([["carry", "Dibawa (HR mengisi saldo awal setiap karyawan)"], ["zero", "Mulai dari 0 untuk semua (sisa lama langsung 0 sejak disimpan)"]] as const).map(([v, text]) => (
            <label key={v} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14, marginTop: 4 }}>
              <input type="radio" name="al-opening" checked={form.opening === v} onChange={() => setForm({ ...form, opening: v })} />
              {text}
            </label>
          ))}
        </fieldset>
      )}

      {form.monthly && (
        <fieldset style={{ border: 0, padding: 0, margin: "12px 0 0" }}>
          <legend className="label">Karyawan baru</legend>
          {([["lump", "12 hari sekaligus setelah 12 bulan bekerja"],
             ["monthly", `Setelah 12 bulan: ${gives({ ...form, monthly: true }, day)}`]] as const).map(([v, text]) => (
            <label key={v} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14, marginTop: 4 }}>
              <input type="radio" name="al-newcomer" checked={form.newcomer === v} onChange={() => setForm({ ...form, newcomer: v })} />
              {text}
            </label>
          ))}
          {slow && (
            <div style={amber}>
              <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
              <span>UU No. 27/2026 Pasal 118: paling sedikit 12 hari setelah 12 bulan bekerja. Cara ini memberi 1 hari
                setiap bulan, jadi pastikan tertulis di perjanjian kerja, Peraturan Perusahaan, atau PKB.</span>
            </div>
          )}
        </fieldset>
      )}

      <div style={{ background: "var(--paper-2)", borderRadius: 10, padding: "10px 14px", marginTop: 14, fontSize: 14, lineHeight: 1.6 }}>
        {zero ? (
          <div>Sisa cuti lama: <b>0 untuk semua</b> sejak aturan ini disimpan (tidak dibawa)</div>
        ) : firstRule && form.carry_months > 0 && (
          <div>Cuti {year - 1} → bisa dipakai sampai <b>{longDate(lastDay(year - 1, form.carry_months))}</b></div>
        )}
        {form.monthly && (
          <div>{longDate(begins)}: <b>+1 hari</b> untuk karyawan yang sudah 12 bulan bekerja (cuti {year})</div>
        )}
        <div>Cuti {year} → bisa dipakai sampai <b>{longDate(lastDay(year, form.carry_months))}</b></div>
        <div style={hint}>
          Karyawan baru: {slow ? `belum ada cuti sampai 12 bulan bekerja, lalu ${gives(form, day)}`
            : `12 hari setelah 12 bulan bekerja, lalu ${form.monthly ? "1 hari setiap bulan" : "12 hari setiap 1 Januari"}`}.
          Cuti yang paling dulu hangus dipakai paling dulu.
        </div>
      </div>
      <div style={{ fontSize: 12, color: "#2563A8", marginTop: 8 }}>
        <Info size={12} style={{ verticalAlign: "-1px" }} /> UU No. 27/2026 Pasal 118: paling sedikit 12 hari setelah 12 bulan
        bekerja. Cara memberikan dan kapan hangus harus tertulis di perjanjian kerja, Peraturan Perusahaan, atau PKB.
      </div>

      {!readOnly && <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", marginTop: 14 }}>
        <button className="btn-rust" onClick={save} disabled={busy || !changed} style={{ display: "flex", alignItems: "center", gap: 6 }}>
          {busy ? <Spin /> : <Save size={15} />} Simpan aturan cuti
        </button>
        {last && !last.started && <button className="btn-ghost" onClick={undo} disabled={busy}>Batalkan aturan {longDate(last.begins ?? last.start)}</button>}
      </div>}
      <Said m={msg} />
    </div>
  );
}

const keyOf = (id: string, year: number) => `${id}|${year}`;
/** "" = not filled in (null); undefined = not a number SeeGaji accepts. */
function typed(text: string): number | null | undefined {
  if (!text.trim()) return null;
  const v = daysNumber(text);
  return v !== null && v <= 60 && Number.isInteger(v * 2) ? v : undefined;
}
const fill = (p: AnnualPage) => Object.fromEntries(p.people.flatMap((x) => p.years.map(
  (y) => [keyOf(x.employee.id, y.year), show(x.days[String(y.year)])])));

function OpeningCard({ page, onPage, readOnly }: { page: AnnualPage; onPage: (p: AnnualPage) => void; readOnly: boolean }) {
  const [text, setText] = useState<Record<string, string>>(() => fill(page));
  const [paste, setPaste] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const { years, people } = page;
  const running = page.rules.some((r) => r.started);
  const asOf = longDate(page.as_of ?? page.today);
  const value = (id: string, y: number) => text[keyOf(id, y)] ?? "";
  const wrong = people.filter((p) => years.some((y) => typed(value(p.employee.id, y.year)) === undefined));
  const rows = people.map((p) => ({
    employee: p.employee.id,
    days: Object.fromEntries(years.map((y) => [String(y.year), typed(value(p.employee.id, y.year)) ?? null] as [string, number | null])
                                  .filter(([y, v]) => v !== (p.days[y] ?? null))),
  })).filter((r) => Object.keys(r.days).length > 0);
  const empty = people.filter((p) => p.needs && years.every((y) => !value(p.employee.id, y.year).trim())).length;

  const zeros = () => {
    if (!window.confirm(`Isi 0 untuk semua ${people.length} karyawan? Sisa cuti per ${asOf} menjadi 0 hari. `
        + "Angka yang sudah ada di kotak diganti. Baru tersimpan setelah Anda klik Simpan saldo awal.")) return;
    setText(Object.fromEntries(people.flatMap((p) => years.map((y) => [keyOf(p.employee.id, y.year), "0"]))));
    setMsg(null);
  };
  const usePaste = () => {
    const r = parseDays(paste ?? "", people.map((p) => p.employee), years.length);
    const next = { ...text };
    for (const [id, days] of Object.entries(r.values)) years.forEach((y, i) => { next[keyOf(id, y.year)] = show(days[i]); });
    setText(next);
    const count = Object.keys(r.values).length;
    const left = [...r.unknown.map((x) => `tidak dikenal: "${x}"`), ...r.unclear.map((x) => `tidak jelas: "${x}"`)];
    if (count > 0 && left.length === 0) setPaste(null);
    setMsg({ ok: left.length === 0 && count > 0,
             text: `${count} orang terisi.${left.length ? ` Isi sendiri yang ini: ${left.join("; ")}.` : ""}${count ? " Periksa, lalu klik Simpan saldo awal." : ""}` });
  };
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const p = await annualLeaveApi.saveOpening(rows);
      onPage(p); setText(fill(p));
      setMsg({ ok: true, text: `Saldo awal disimpan (${p.changed} angka).${p.missing ? ` Masih ${p.missing} orang belum diisi.` : ""}` });
    } catch (e) { setMsg({ ok: false, text: readErrors(e).summary }); }
    finally { setBusy(false); }
  };

  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <div style={title}>Saldo awal cuti per {asOf}</div>
      <div style={{ ...hint, margin: "2px 0 10px" }}>
        Sisa cuti setiap orang pada akhir hari itu. Diisi sekali saja; sesudahnya SeeGaji menghitung sendiri. Kurangi dulu cuti
        yang sudah disetujui sampai tanggal itu.
      </div>
      {empty > 0 && (
        <div style={{ background: "var(--hazard-light)", color: "var(--hazard-dark)", borderRadius: 10, padding: "9px 12px", fontSize: 13.5, marginBottom: 10 }}>
          <b>{empty} orang belum diisi.</b> {running ? "Mereka belum bisa mengajukan cuti tahunan." : `Isi sebelum ${longDate(page.rules[0].begins ?? page.rules[0].start)}, supaya mereka bisa mengajukan cuti.`}
        </div>
      )}
      {!readOnly && <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
        <button className="btn-ghost" onClick={zeros} disabled={busy}>Semua mulai dari 0</button>
        <button className="btn-ghost" onClick={() => setPaste(paste === null ? "" : null)} disabled={busy}>Tempel dari Excel</button>
      </div>}
      {paste !== null && (
        <div style={{ marginBottom: 12 }}>
          <label className="label" htmlFor="al-paste">
            Salin kolom nama (atau No. Karyawan) dan sisa cuti{years.length > 1 ? ` (${years.map((y) => y.year).join(", lalu ")})` : ""} dari Excel, tempel di sini
          </label>
          <textarea id="al-paste" className="input" rows={6} value={paste} onChange={(e) => setPaste(e.target.value)}
                    style={{ width: "100%", fontFamily: "monospace", fontSize: 13 }} />
          <button className="btn-ghost" onClick={usePaste} disabled={!paste.trim()} style={{ marginTop: 6 }}>Isi ke tabel</button>
        </div>
      )}
      <div style={{ overflowX: "auto" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}>
          <thead>
            <tr style={{ textAlign: "left", color: "var(--steel)", fontSize: 12.5 }}>
              <th style={{ padding: "6px 8px 6px 0" }}>Karyawan</th>
              {years.map((y) => (
                <th key={y.year} style={{ padding: "6px 8px" }}>Cuti {y.year}<div style={{ fontWeight: 500 }}>sampai {longDate(y.until)}</div></th>
              ))}
              {running && <th style={{ padding: "6px 0 6px 8px" }}>Sisa hari ini</th>}
            </tr>
          </thead>
          <tbody>
            {people.map((p) => (
              <tr key={p.employee.id} style={{ borderTop: "1px solid var(--line)" }}>
                <td style={{ padding: "7px 8px 7px 0" }}>
                  {p.employee.full_name}
                  {!p.needs && <div style={{ fontSize: 12, color: "var(--steel)" }}>Belum 12 bulan: 12 hari pada {longDate(p.eligible_from)}. Boleh kosong.</div>}
                </td>
                {years.map((y) => {
                  const bad = typed(value(p.employee.id, y.year)) === undefined;
                  return (
                    <td key={y.year} style={{ padding: "7px 8px" }}>
                      <input className="input" inputMode="decimal" aria-label={`${p.employee.full_name}, cuti ${y.year}`}
                             aria-invalid={bad} value={value(p.employee.id, y.year)} placeholder="–"
                             onChange={(e) => setText({ ...text, [keyOf(p.employee.id, y.year)]: e.target.value })}
                             style={{ width: 74, textAlign: "center", ...(bad ? { borderColor: "var(--danger)" } : {}) }} />
                    </td>
                  );
                })}
                {running && <td style={{ padding: "7px 0 7px 8px" }}>{p.left === null ? "belum ada" : `${show(p.left)} hari`}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {people.length === 0 && <div style={hint}>Belum ada karyawan aktif dari sebelum tanggal itu. Isi dulu di <Link href="/dashboard/karyawan">Karyawan</Link>.</div>}
      {wrong.length > 0 && (
        <div style={{ fontSize: 13, color: "var(--danger)", marginTop: 8 }}>
          Periksa {wrong.map((p) => p.employee.full_name).join(", ")}: angka 0 sampai 60, per ½ hari (mis. 4 atau 4,5).
        </div>
      )}
      {!readOnly && <button className="btn-rust" onClick={save} disabled={busy || rows.length === 0 || wrong.length > 0}
              style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 12 }}>
        {busy ? <Spin /> : <Save size={15} />} Simpan saldo awal
      </button>}
      <Said m={msg} />
    </div>
  );
}
