"use client";
// =============================================================================
// /dashboard/payroll/pengaturan — the company's payroll settings (G8b part 1, 1 Nov 2026).
// Defaults follow the law (PP 35/2021 overtime); a company can choose its own flat
// rates, and GajiKita then shows a warning on every slip where that pays less.
// =============================================================================
import { PHONE_SLIPS_OFF } from "@/lib/api/phoneSlips";                              // G42
import { Employee, hrApi, readErrors } from "@/lib/api/hr";                                  // G26-2: Employee, hrApi
import { DKCB_NIGHT_RULES, LatePartRule, LateRuleVersion, MASA_LABELS, MasaConfirmNeeded, MasaMode, NightRule,
         PayrollSettings, PieceRateRow, Pph21Readiness, payrollApi } from "@/lib/api/payroll";
import { lastAskDay, periodOf, shortDay } from "@/lib/askDeadline";                      // G35-1
import { todayISO } from "@/lib/format";
import { ArrowLeft, CheckCircle2, Info, Loader2, Save } from "lucide-react";
import KasbonSettings from "@/components/KasbonSettings";                                    // G29-3
import { AskTool, BagiHasilOptions, DaftarColumn, OwnRates, PerDayOptions, WorkdaySources, ExtraWorkday, PeriodOption } from "@/components/payroll/DailyRateOptions";   // G43-1b, G43-2b
import RekapSignatures from "@/components/payroll/RekapSignatures";                                                   // G43-3b
import HelpLink from "@/components/guide/HelpLink";                                    // G30-3
import Link from "next/link";
import { useEffect, useState } from "react";

// G11c: money reads "12.500" while typing; saved as plain digits
const RP = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });
function moneyText(value: string): string {
  if (value === "" || value == null) return "";
  const n = Math.trunc(Number(value));
  return Number.isFinite(n) ? RP.format(n) : value;
}

const JKK = [["0.0024", "Kelompok 1 · 0,24% (risiko sangat rendah)"], ["0.0054", "Kelompok 2 · 0,54%"],
             ["0.0089", "Kelompok 3 · 0,89%"], ["0.0127", "Kelompok 4 · 1,27%"], ["0.0174", "Kelompok 5 · 1,74% (risiko sangat tinggi)"]];

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)" }}>{title}</div>
      {hint && <div style={{ fontSize: 13, color: "var(--steel)", margin: "2px 0 10px" }}>{hint}</div>}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12, marginTop: hint ? 0 : 10 }}>
        {children}
      </div>
    </div>
  );
}

// G25-5a2: the rules for a long late arrival / early leave — one table, "X menit atau lebih", with start dates.
// Mirrors backend/apps/payroll/engine.py (parse_late_rules, limit_text). The last version is the one in use;
// older versions stay for the days before the newer one starts, so a recalculated old payroll never changes rule.
const minutesWords = (m: number) => (m % 60 === 0 ? `${m / 60} jam` : `${m} menit`);
const limitWords = (m: number) => (m > 1 && (m - 1) % 60 === 0 ? `lebih dari ${minutesWords(m - 1)}` : `${minutesWords(m)} atau lebih`);
const partWords = (p: LatePartRule | null) => (p ? `${limitWords(p.minutes)} = ${p.halves === 2 ? "1" : "½"} hari` : "tidak dipakai");
const dmy = (iso: string | null) => (iso ? `${iso.slice(8, 10)}-${iso.slice(5, 7)}-${iso.slice(0, 4)}` : "awal");

function LateRulesEditor({ value, onChange }: { value: LateRuleVersion[]; onChange: (v: LateRuleVersion[]) => void }) {
  const versions = value ?? [];
  const cur: LateRuleVersion = versions.length ? versions[versions.length - 1] : { from: null, late: null, early: null };
  const prev = versions.slice(0, -1);
  const setCur = (patch: Partial<LateRuleVersion>) => onChange([...prev, { ...cur, ...patch }]);
  const setPart = (which: "late" | "early", minutes: string, halves: 1 | 2) => {
    const m = minutes.replace(/\D/g, "").slice(0, 3);
    setCur({ [which]: m === "" ? null : { minutes: Number(m), halves } } as Partial<LateRuleVersion>);
  };
  const row = (which: "late" | "early", word: string) => {
    const p = cur[which];
    return (
      <tr key={which}>
        <td style={{ fontWeight: 600, padding: "6px 8px 6px 0" }}>{word}</td>
        <td style={{ padding: "6px 8px" }}>
          <input className="input" inputMode="numeric" placeholder="tidak dipakai" style={{ width: 120 }}
                 value={p ? String(p.minutes) : ""} aria-label={`${word}: menit`}
                 onChange={(e) => setPart(which, e.target.value, p?.halves ?? (which === "late" ? 2 : 1))} />
          <span style={{ fontSize: 13, color: "var(--steel)" }}> menit atau lebih</span>
        </td>
        <td style={{ padding: "6px 8px" }}>
          <select className="input" value={p?.halves ?? 1} disabled={!p} aria-label={`${word}: dipotong`}
                  onChange={(e) => p && setPart(which, String(p.minutes), Number(e.target.value) as 1 | 2)}>
            <option value={1}>potong ½ hari</option>
            <option value={2}>potong 1 hari</option>
          </select>
        </td>
        <td style={{ padding: "6px 0", fontSize: 12.5, color: "var(--steel)" }}>{p ? `${word.toLowerCase()} ${partWords(p)}` : ""}</td>
      </tr>
    );
  };
  return (
    <div>
      <table style={{ borderCollapse: "collapse", fontSize: 14 }}>
        <thead><tr style={{ fontSize: 12, color: "var(--steel)", textAlign: "left" }}>
          <th /><th style={{ padding: "0 8px" }}>Mulai dari</th><th style={{ padding: "0 8px" }}>Hari itu</th><th />
        </tr></thead>
        <tbody>{row("late", "Terlambat")}{row("early", "Pulang cepat")}</tbody>
      </table>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginTop: 8, fontSize: 13.5 }}>
        <span>Berlaku untuk hari mulai</span>
        <input className="input" type="date" value={cur.from ?? ""} style={{ width: 170 }} aria-label="Berlaku mulai"
               onChange={(e) => setCur({ from: e.target.value || null })} />
        {!cur.from && !prev.length && <span style={{ color: "var(--steel)" }}>kosong = sejak awal</span>}
        {prev.length > 0
          ? <button type="button" className="btn-ghost" onClick={() => onChange(prev)}>Batalkan aturan baru ini</button>
          : (cur.late || cur.early) &&
            <button type="button" className="btn-ghost" onClick={() => onChange([...versions, { ...cur, from: "" }])}>
              + Aturan baru mulai tanggal…</button>}
      </div>
      {prev.length > 0 && (
        <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 8 }}>
          <b>Sebelumnya (tetap dipakai untuk hari sebelum aturan berikutnya):</b>
          {prev.map((v, i) => (
            <div key={i}>
              Mulai {dmy(v.from)} sampai sebelum {dmy(versions[i + 1].from)}: terlambat {partWords(v.late)}; pulang cepat {partWords(v.early)}
            </div>
          ))}
          {prev.length > 0 && cur.from && (
            <button type="button" className="btn-ghost" style={{ marginTop: 6, padding: "2px 10px", fontSize: 12.5 }}
                    onClick={() => onChange([...versions, { ...cur, from: "" }])}>+ Aturan baru mulai tanggal…</button>
          )}
        </div>
      )}
      <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 6 }}>
        Contoh: mulai tanggal 26, terlambat 61 menit atau lebih (lebih dari 1 jam) = ½ hari. Hari-hari sebelum tanggal mulai tetap
        memakai aturan lama. Payroll yang sudah dikunci tidak ikut berubah; payroll draft ikut setelah Hitung ulang.
      </div>
    </div>
  );
}

/** G35-1: the rule with this company's own dates, while HR types. */
function AskExample({ startDay, payDay, days }: { startDay: number; payDay: number; days: number }) {
  if (!(startDay >= 1 && startDay <= 31 && payDay >= 1 && payDay <= 31 && days >= 0 && days <= 31)) return <div />;
  const p = periodOf(todayISO(), startDay);
  const { until, capped } = lastAskDay(p.end, payDay, days);
  return (
    <div style={{ fontSize: 13.5, background: "var(--paper-2)", borderRadius: 10, padding: "10px 12px", alignSelf: "start" }}>
      Periode {shortDay(p.start)} – {shortDay(p.end)}: karyawan bisa mengajukan sampai <b>{shortDay(until)}</b>
      {capped ? " (sehari sebelum gajian)" : ""}.
      <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>Atasan masih bisa memutuskan sampai payroll dikunci.</div>
    </div>
  );
}

// G26-2: pick employees (operators / yang berhak) for a rate filled through Produksi
function PeoplePicker({ title, hint, ids, people, onChange }: {
  title: string; hint: string; ids: string[]; people: Employee[]; onChange: (ids: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const chosen = people.filter((p) => ids.includes(p.id));
  const shown = people.filter((p) => p.status === "active" || ids.includes(p.id))
    .filter((p) => !q.trim() || `${p.full_name} ${p.employee_no}`.toLowerCase().includes(q.trim().toLowerCase()));
  const toggle = (id: string) => onChange(ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]);
  return (
    <div style={{ marginTop: 8 }}>
      <div style={{ fontSize: 13, fontWeight: 600 }}>{title}</div>
      <div style={{ fontSize: 12.5, color: "var(--steel)" }}>{hint}</div>
      <div style={{ fontSize: 13.5, margin: "4px 0" }}>
        {chosen.length ? chosen.map((p) => p.full_name).join(", ") : <i style={{ color: "var(--steel)" }}>belum dipilih</i>}{" "}
        <button type="button" className="btn-ghost" style={{ padding: "2px 10px", fontSize: 12.5 }} onClick={() => setOpen(!open)}>
          {open ? "Selesai" : "Pilih"}</button>
      </div>
      {open && (
        <div style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 8, maxHeight: 260, overflowY: "auto" }}>
          <input className="input" placeholder="Cari nama" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: "100%", marginBottom: 6 }} />
          {shown.map((p) => (
            <label key={p.id} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13.5, padding: "3px 0" }}>
              <input type="checkbox" checked={ids.includes(p.id)} onChange={() => toggle(p.id)} /> {p.full_name}
              <span style={{ color: "var(--steel)" }}>{p.employee_no}{p.position ? ` · ${p.position}` : ""}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

export default function PayrollSettingsPage() {
  const [form, setForm] = useState<PayrollSettings | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [masaAsk, setMasaAsk] = useState<MasaConfirmNeeded | null>(null);          // G16-5a
  const [people, setPeople] = useState<Employee[]>([]);                              // G26-2: for Produksi rates
  useEffect(() => { hrApi.employees().then(setPeople).catch(() => setPeople([])); }, []);

  useEffect(() => {
    payrollApi.settings().then(setForm).catch((err) => setMessage({ ok: false, text: readErrors(err).summary }));
  }, []);
  const [ready, setReady] = useState<Pph21Readiness | null>(null);                    // G16-3
  useEffect(() => { payrollApi.pph21Readiness().then(setReady).catch(() => setReady(null)); }, []);

  if (!form) {
    return <div style={{ padding: 24, color: "var(--steel)" }}>{message?.text ?? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />}</div>;
  }

  const set = <K extends keyof PayrollSettings>(k: K, v: PayrollSettings[K]) => setForm({ ...form, [k]: v });
  const err = (k: string) => errors[k] && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors[k]}</div>;
  const money = (k: keyof PayrollSettings, label: string, hint?: string) => (
    <label>
      <div className="label">{label}</div>
      <div style={{ position: "relative" }}>
        <span style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", color: "var(--steel)",
                       fontSize: 14, pointerEvents: "none" }}>Rp</span>
        <input className="input" inputMode="numeric" value={moneyText(String(form[k] ?? ""))} style={{ width: "100%", paddingLeft: 40 }}
               onChange={(e) => set(k, e.target.value.replace(/\D/g, "").slice(0, 13) as never)} />
      </div>
      {hint && <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>{hint}</div>}
      {err(k)}
    </label>
  );
  const number = (k: keyof PayrollSettings, label: string, hint?: string) => (
    <label>
      <div className="label">{label}</div>
      <input className="input" type="number" min={0} value={Number(form[k] ?? 0)} style={{ width: "100%" }}
             onChange={(e) => set(k, Number(e.target.value) as never)} />
      {hint && <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>{hint}</div>}
      {err(k)}
    </label>
  );

  // G12e: the night-overtime rows
  const nightRules: NightRule[] = form.night_ot_rules ?? [];
  const setRules = (next: NightRule[]) => set("night_ot_rules", next);
  const setRule = (i: number, patch: Partial<NightRule>) => setRules(nightRules.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  // G26-1: tarif per satuan
  const pieceRates: PieceRateRow[] = form.piece_rates ?? [];
  const setPieceRates = (next: PieceRateRow[]) => set("piece_rates", next);
  const setPiece = (i: number, patch: Partial<PieceRateRow>) => setPieceRates(pieceRates.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  // G43-1b: switching "Diisi lewat" drops the options that kind of rate cannot have (the server would refuse them)
  const setSource = (i: number, source: NonNullable<PieceRateRow["source"]>) => setPiece(i,
    source === "manual" ? { source, per_day: null, ask_tool: false, own_rates: {}, from_codes: [], period: "", extra_over: "" }
      : source === "hari_kerja" ? { source, per_day: null, ask_tool: false, operators: [], period: "" }
      : source === "bagi_hasil"                                                     // G43-2b: a fresh one starts usable
        ? { source, per_day: null, own_rates: {}, from_codes: [], extra_over: "", unit: "trip", rate: "",
            share: pieceRates[i].share || "30", fuel_price: pieceRates[i].fuel_price || "",
            routes: pieceRates[i].routes?.length ? pieceRates[i].routes : [{ name: "", fare: "", liters: "", from: "" }] }
      : { source, from_codes: [], extra_over: "" });

  const save = async (confirmMasa = false) => {
    setBusy(true);
    setErrors({});
    setMessage(null);
    try {
      setForm(await payrollApi.saveSettings(form, confirmMasa));
      setMasaAsk(null);
      setMessage({ ok: true, text: "Pengaturan payroll disimpan." });
    } catch (e) {
      if (e instanceof MasaConfirmNeeded) {                                     // G16-5a: show it, HR decides
        setMasaAsk(e);
        return;
      }
      const r = readErrors(e);
      setErrors(r.fields);
      setMessage({ ok: false, text: r.summary });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ maxWidth: 900 }}>
      <Link href="/dashboard/payroll" style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <ArrowLeft size={14} /> Payroll
      </Link>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12, flexWrap: "wrap", marginBottom: 14 }}>
        <h1 className="display" style={{ fontSize: 28, textTransform: "none" }}>Pengaturan payroll<HelpLink to="pengaturan-payroll" /></h1>
        <span style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
          <Link href="/dashboard/payroll/saldo-pph21" style={{ fontSize: 13.5, fontWeight: 600 }}>Saldo awal PPh 21 →</Link>
          <Link href="/dashboard/payroll/aturan-uu" style={{ fontSize: 13.5, fontWeight: 600 }}>Aturan perusahaan vs UU →</Link>
        </span>
      </div>

      <Section title="Periode" hint="Misalnya periode 26 s/d 25 dan gajian tanggal 5 bulan berikutnya.">
        {number("period_start_day", "Periode mulai tanggal", "1 = per bulan kalender")}
        {number("pay_day", "Tanggal gajian")}
        <label>
          <div className="label">Pembagi gaji harian</div>
          <select className="input" value={form.daily_divisor} onChange={(e) => set("daily_divisor", Number(e.target.value))} style={{ width: "100%" }}>
            {[30, 31, 26, 25, 21].map((n) => <option key={n} value={n}>Gaji pokok ÷ {n}</option>)}
          </select>
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>Untuk potongan tidak hadir dan unpaid leave</div>
          {err("daily_divisor")}
        </label>
      </Section>

      <Section title="Lembur" hint="PP 35/2021 adalah aturan yang berlaku. Jika memakai tarif tetap, setiap slip yang lebih rendah dari PP 35 diberi peringatan.">
        <label>
          <div className="label">Cara hitung</div>
          <select className="input" value={form.overtime_mode} onChange={(e) => set("overtime_mode", e.target.value as PayrollSettings["overtime_mode"])} style={{ width: "100%" }}>
            <option value="pp35">Sesuai PP 35/2021 (1/173 × upah, 1,5× / 2×)</option>
            <option value="flat">Tarif tetap perusahaan</option>
          </select>
          {/* G18-1: the law, next to the switch */}
          {form.overtime_mode === "flat" ? (
            <div style={{ fontSize: 12, color: "#2563A8", marginTop: 3 }}>
              <Info size={12} style={{ verticalAlign: "-1px" }} /> Berbeda dari PP 35/2021 (UU No. 27/2026 Pasal 116 dan 125).
              SeeGaji tetap memberi peringatan di slip bila lebih rendah.
            </div>
          ) : (
            <div style={{ fontSize: 12, color: "#2E7D4F", marginTop: 3 }}>
              <CheckCircle2 size={12} style={{ verticalAlign: "-1px" }} /> Sesuai PP 35/2021 (UU No. 27/2026 Pasal 116 dan 125)
            </div>
          )}
        </label>
        {/* G17-E1 */}
        <label>
          <div className="label">Persetujuan lembur</div>
          <select className="input" value={form.overtime_source ?? "decision"} style={{ width: "100%" }}
                  onChange={(e) => set("overtime_source", e.target.value as "decision" | "spl")}>
            <option value="decision">Keputusan HR per hari (Lembur / file rekap)</option>
            <option value="spl">SPL: lembur dibayar bila ada SPL, jam dari finger</option>
          </select>
          {form.overtime_source === "spl" ? (
            <div style={{ fontSize: 12, color: "#2E7D4F", marginTop: 3 }}>
              <CheckCircle2 size={12} style={{ verticalAlign: "-1px" }} /> Sesuai UU No. 27/2026 Pasal 116 ayat 1 (perintah tertulis /
              digital). Lembur tanpa SPL tidak dibayar; keputusan HR per hari tetap menang.
            </div>
          ) : (
            <div style={{ fontSize: 12, color: "#2563A8", marginTop: 3 }}>
              <Info size={12} style={{ verticalAlign: "-1px" }} /> SPL kertas disimpan di luar SeeGaji (UU No. 27/2026 Pasal 116 ayat 1).
              SPL bisa dicatat di Lembur → SPL.
            </div>
          )}
        </label>
        <label>
          <div className="label">Pembulatan jam lembur</div>
          <select className="input" value={form.overtime_rounding} onChange={(e) => set("overtime_rounding", e.target.value as PayrollSettings["overtime_rounding"])} style={{ width: "100%" }}>
            <option value="exact">Per menit</option>
            <option value="nearest_half">Ke 0,5 jam terdekat</option>
            <option value="down_half">Ke bawah per 0,5 jam</option>
            <option value="half_down">Blok 15/45 menit (1-15 = 0, 16-45 = 0,5, 46-60 = 1)</option>
          </select>
        </label>
        {number("overtime_min_minutes", "Lembur mulai dihitung setelah (menit)",
                "Dari jam pulang shift. 60 = lembur dihitung jika pulang jam 18:00 untuk shift 08-17")}
        <label>
          <div className="label">Batas lembur per hari kerja saat setujui massal (menit)</div>
          <input className="input" inputMode="numeric" placeholder="Tanpa batas" style={{ width: "100%" }}
                 value={form.overtime_daily_cap_minutes ?? ""}
                 onChange={(e) => {
                   const v = e.target.value.replace(/\D/g, "").slice(0, 4);
                   set("overtime_daily_cap_minutes", v === "" ? null : Number(v));
                 }} />
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
            Kosongkan (disarankan): lembur disetujui sesuai jam absen. PP 35/2021 membatasi lembur 4 jam per hari kerja,
            tetapi jam yang sudah dikerjakan tetap wajib dibayar. SeeGaji memberi peringatan, tidak memotong.
          </div>
          {err("overtime_daily_cap_minutes")}
        </label>
        {form.overtime_mode === "flat" && money("flat_overtime_hour", "Tarif per jam")}
        {form.overtime_mode === "flat" && money("flat_rest_day", "Tarif per hari libur", "Untuk kerja di hari libur / Minggu")}
      </Section>

      <Section title="Uang makan & keterlambatan">
        <label>
          <div className="label">Uang makan diberikan</div>
          <select className="input" value={form.meal_rule} onChange={(e) => set("meal_rule", e.target.value as PayrollSettings["meal_rule"])} style={{ width: "100%" }}>
            <option value="none">Tidak ada</option>
            <option value="overtime_day">Per hari lembur</option>
            <option value="present_day">Per hari hadir</option>
            <option value="late_out">Per hari pulang malam</option>
          </select>
        </label>
        {money("meal_allowance", "Uang makan per hari", "Juga untuk karyawan yang punya aturan uang makan sendiri (menu Karyawan)")}
        <label>
          <div className="label">Pulang malam mulai jam</div>
          <input className="input" type="time" value={(form.meal_late_after ?? "19:00").slice(0, 5)} style={{ width: "100%" }}
                 onChange={(e) => set("meal_late_after", e.target.value as never)} />
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
            Untuk aturan &quot;Per hari pulang malam&quot;: dihitung jika pulang pada jam ini atau lebih (18:59 belum, 19:00 sudah)
          </div>
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={!!form.meal_midnight_extra}
                 onChange={(e) => set("meal_midnight_extra", e.target.checked)} />
          Uang makan 1x lagi jika pulang jam 00:00 atau lebih
        </label>
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={!!form.meal_needs_overtime} style={{ marginTop: 3 }}
                 onChange={(e) => set("meal_needs_overtime", e.target.checked)} />
          <span>
            Uang makan pulang malam hanya jika lembur hari itu disetujui
            <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
              Pulang jam di atas atau lebih DAN lembur hari itu disetujui HR (atau ada SPL). Karyawan yang tidak berhak
              lembur (misalnya sopir) tetap dihitung dari jam pulang saja.
            </div>
          </span>
        </label>
        {money("breakfast_allowance", "Uang sarapan", "0 = tidak ada")}
        <label>
          <div className="label">Sarapan jika masuk sebelum jam</div>
          <input className="input" type="time" value={(form.breakfast_before ?? "07:00").slice(0, 5)} style={{ width: "100%" }}
                 onChange={(e) => set("breakfast_before", e.target.value as never)} />
        </label>
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={!!form.breakfast_needs_overtime} style={{ marginTop: 3 }}
                 onChange={(e) => set("breakfast_needs_overtime", e.target.checked)} />
          <span>
            Sarapan hanya jika hari itu ada lembur (SPL)
            <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
              Dibayar bila masuk sebelum jam di atas DAN lembur hari itu sudah dibayar (diputuskan HR atau dari file rekap).
            </div>
          </span>
        </label>
        {money("late_fine_per_minute", "Potongan terlambat per menit", "0 = tidak dipotong. Harus tercantum di Peraturan Perusahaan / PKB.")}
        {number("late_tolerance_minutes", "Toleransi terlambat (menit)", "Dikurangi dari menit terlambat setiap hari")}
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={!!form.single_tap_half_day} style={{ marginTop: 3 }}
                 onChange={(e) => set("single_tap_half_day", e.target.checked)} />
          <span>
            Tap sekali dalam sehari = potong ½ hari
            <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
              Hanya jam masuk, atau hanya jam pulang. Tidak dipotong bila HR memaafkannya atau mengubah jamnya di Perlu Tinjau.
            </div>
          </span>
        </label>
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 14 }}>                {/* G25-5b-3 */}
          <input type="checkbox" checked={form.late_permit_fine !== false} style={{ marginTop: 3 }}
                 onChange={(e) => set("late_permit_fine", e.target.checked)} />
          <span>
            Izin terlambat (disetujui atasan) tetap didenda per menit
            <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
              Izin terlambat yang disetujui atasan di HP tidak pernah dipotong ½ / 1 hari (UL) bila datang sampai jam izinnya.
              Dicentang: denda per menit tetap. Tidak dicentang: hari itu tidak dihitung terlambat sama sekali.
            </div>
          </span>
        </label>
      </Section>

      {/* G25-5a2: one table, one wording, with dates */}
      <Section title="Terlambat lama & pulang cepat"
               hint="Di bawah batas ini tetap potongan per menit (di atas). Mulai batas ini hari itu dipotong ½ atau 1 hari (UL), walau sudah tap dan bekerja.">
        <div style={{ gridColumn: "1 / -1" }}>
          <LateRulesEditor value={form.late_rules ?? []} onChange={(v) => set("late_rules", v)} />
          {err("late_rules")}
        </div>
      </Section>

      <Section title="Lembur sampai lewat tengah malam"
               hint="Besoknya karyawan boleh masuk lebih siang tanpa dihitung terlambat. Dicek dari atas ke bawah terhadap jam pulang hari sebelumnya.">
        <div style={{ gridColumn: "1 / -1" }}>
          {nightRules.length === 0 && (
            <div style={{ fontSize: 13.5, color: "var(--steel)", marginBottom: 8 }}>Tidak dipakai: semua karyawan masuk sesuai jam shift.</div>
          )}
          {nightRules.map((r, i) => (
            <div key={i} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginBottom: 8, fontSize: 14 }}>
              <span style={{ minWidth: 130 }}>{i === 0 ? "Pulang 00:00 sampai" : "lalu sampai"}</span>
              <input className="input" type="time" value={r.until} style={{ width: 120 }}
                     onChange={(e) => setRule(i, { until: e.target.value })} />
              {r.until === "" && <span style={{ fontSize: 12.5, color: "var(--steel)" }}>(kosong = lebih dari itu)</span>}
              <span>→</span>
              <select className="input" value={r.start === "" ? "off" : "start"} style={{ width: 130 }}
                      onChange={(e) => setRule(i, { start: e.target.value === "off" ? "" : "10:00" })}>
                <option value="start">masuk jam</option>
                <option value="off">libur</option>
              </select>
              {r.start !== "" && (
                <input className="input" type="time" value={r.start} style={{ width: 120 }}
                       onChange={(e) => setRule(i, { start: e.target.value })} />
              )}
              <button type="button" className="btn-ghost" onClick={() => setRules(nightRules.filter((_, j) => j !== i))}>Hapus</button>
            </div>
          ))}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button type="button" className="btn-ghost" onClick={() => setRules([...nightRules, { until: "", start: "" }])}>+ Tambah baris</button>
            <button type="button" className="btn-ghost" onClick={() => setRules(DKCB_NIGHT_RULES)}>Isi contoh (00:00-01:59 → 10:00, s/d 04:00 → 13:00, lebih → libur)</button>
            {nightRules.length > 0 && <button type="button" className="btn-ghost" onClick={() => setRules([])}>Matikan</button>}
          </div>
          {err("night_ot_rules")}
        </div>
      </Section>

      {/* G35-1 */}
      <Section title="Batas pengajuan karyawan"
               hint="Lupa finger dan tugas luar untuk hari yang sudah lewat, diajukan dari HP. Payroll yang sudah dikunci selalu menutup pengajuan.">
        {number("ask_days_after", "Masih bisa diajukan (hari setelah periode selesai)", "0 = hanya sampai hari terakhir periode.")}
        <AskExample startDay={Number(form.period_start_day)} payDay={Number(form.pay_day)} days={Number(form.ask_days_after ?? 0)} />
      </Section>

      {/* G33-6 */}
      <Section title="Jam pulang belum ada"
               hint="SeeGaji bertanya ke HR di Saran SeeGaji bila besok paginya ada petunjuk. Hanya bertanya: tidak ada gaji yang berubah sebelum HR menjawab.">
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={form.ask_missing_out !== false} style={{ marginTop: 3 }}
                 onChange={(e) => set("ask_missing_out", e.target.checked)} />
          <span>
            Tanya HR bila jam pulang belum ada
            <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
              Mis. &ldquo;Apakah tap 06:54 jam pulang kemarin?&rdquo; atau &ldquo;Lembur sampai malam?&rdquo; bila besoknya datang siang.
              Tidak untuk shift malam dan yang tidak berhak lembur / uang makan malam.
            </div>
          </span>
        </label>
        {form.ask_missing_out !== false && number("ask_missing_out_minutes", "Tap pagi ditanya bila lebih awal (menit)",
          "Dari jam masuk shift masing-masing. 30 = shift 08:00 ditanya bila tap sampai 07:30.")}
      </Section>

      {/* G26-1 */}
      <Section title="Tarif per satuan (kubikasi, trip, jam)"
               hint="Untuk penghasilan yang dihitung dari jumlah, mis. kubikasi sopir TM, hari bawa Fuso, jam alat berat, uang makan per hari kerja. SeeGaji mengalikan jumlah dengan tarif, dan slip menampilkan jumlahnya (84,8 m3, 7,5 hari).">
        <div style={{ gridColumn: "1 / -1" }}>
          {pieceRates.length === 0 && (
            <div style={{ fontSize: 13.5, color: "var(--steel)", marginBottom: 8 }}>Belum ada tarif: kubikasi diisi dalam rupiah.</div>
          )}
          {pieceRates.map((r, i) => (
            /* G45-2b-2: every tarif is a box of its own, with its name on top and room before the next one */
            <div key={r.code || `new-${i}`} role="group" aria-label={`Tarif ${i + 1}: ${r.label || "baru"}`}
                 style={{ border: "1.5px solid #BFD0DC", borderRadius: 12, marginBottom: 28, overflow: "hidden", background: "#FFFFFF" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, padding: "9px 16px",
                          background: "var(--paper-2)", borderBottom: "1.5px solid #BFD0DC" }}>
              <span style={{ fontSize: 15, fontWeight: 800, color: "var(--midnight)", overflowWrap: "anywhere" }}>
                <span style={{ fontWeight: 600, color: "var(--steel)" }}>Tarif {i + 1}</span> · {r.label.trim() || "(baru, belum diberi nama)"}</span>
              <button type="button" className="btn-ghost" style={{ padding: "4px 12px", fontSize: 13, flexShrink: 0 }}
                      aria-label={`Hapus tarif ${r.label || i + 1}`}
                      onClick={() => setPieceRates(pieceRates.filter((_, j) => j !== i))}>Hapus</button>
            </div>
            <div style={{ padding: "14px 16px 16px" }}>
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, marginBottom: 4, fontSize: 14 }}>
              <input className="input" placeholder="Nama di slip, mis. Kubikasi TM" value={r.label} maxLength={80} style={{ width: 210 }}
                     aria-label="Nama di slip" onChange={(e) => setPiece(i, { label: e.target.value })} />
              <span>per</span>
              <input className="input" placeholder="m3" value={r.unit} maxLength={15} style={{ width: 80 }}
                     aria-label="Satuan" onChange={(e) => setPiece(i, { unit: e.target.value })} />
              {r.source !== "bagi_hasil" && <>                                                  {/* G43-2b: no rate per trip */}
              <span>Rp</span>
              <input className="input" inputMode="numeric" placeholder="6.000" value={moneyText(r.rate)} style={{ width: 110 }}
                     aria-label="Tarif" onChange={(e) => setPiece(i, { rate: e.target.value.replace(/\D/g, "").slice(0, 8) })} />
              </>}
              <select className="input" value={r.source ?? "manual"} style={{ width: 320, maxWidth: "100%" }} aria-label="Diisi lewat"
                      onChange={(e) => setSource(i, e.target.value as NonNullable<PieceRateRow["source"]>)}>
                <option value="manual">Diisi HR di Item manual</option>
                <option value="produksi">Dicatat per hari</option>
                <option value="hari_kerja">Hari kerja dari catatan harian</option>
                <option value="bagi_hasil">Bagi hasil kendaraan (ongkos − solar)</option>
              </select>
            </div>
            {r.source === "produksi" && (                                                   /* G26-2, G43-1b */
              <>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12 }}>
                  <PeoplePicker title="Yang berhak menerima" hint="Hanya nama ini yang bisa dicatat."
                                ids={r.eligible ?? []} people={people} onChange={(ids) => setPiece(i, { eligible: ids })} />
                  <PeoplePicker title="Dicatat juga oleh operator di HP (boleh kosong)"
                                hint="HR selalu bisa mencatat. Operator mencatat di HP-nya (menu Produksi), mis. admin batching plant."
                                ids={r.operators ?? []} people={people} onChange={(ids) => setPiece(i, { operators: ids })} />
                </div>
                <PeriodOption row={r} onChange={(patch) => setPiece(i, patch)} />                  {/* G48 */}
                <PerDayOptions row={r} onChange={(patch) => setPiece(i, patch)} />
                <AskTool row={r} onChange={(patch) => setPiece(i, patch)} />
                <OwnRates row={r} people={people} onChange={(patch) => setPiece(i, patch)} />
              </>
            )}
            {r.source === "bagi_hasil" && (                                                 /* G43-2b */
              <>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12 }}>
                  <PeoplePicker title="Supir (yang menerima)" hint="Supir yang membawa kendaraannya. Trip dan isi solar dicatat per orang."
                                ids={r.eligible ?? []} people={people} onChange={(ids) => setPiece(i, { eligible: ids })} />
                  <PeoplePicker title="Dicatat juga oleh operator di HP (boleh kosong)"
                                hint="HR selalu bisa mencatat trip dan isi solar."
                                ids={r.operators ?? []} people={people} onChange={(ids) => setPiece(i, { operators: ids })} />
                </div>
                <PeriodOption row={r} onChange={(patch) => setPiece(i, patch)} />                  {/* G48 */}
                <BagiHasilOptions row={r} onChange={(patch) => setPiece(i, patch)} />
                <AskTool row={r} onChange={(patch) => setPiece(i, patch)} />
              </>
            )}
            {r.source === "hari_kerja" && (                                                 /* G43-1b */
              <>
                <WorkdaySources row={r} rates={pieceRates} onChange={(patch) => setPiece(i, patch)} />
                <ExtraWorkday row={r} onChange={(patch) => setPiece(i, patch)} />                  {/* G48 */}
                <PeoplePicker title="Yang berhak menerima" hint="Mis. operator yang mendapat uang makan per hari kerja."
                              ids={r.eligible ?? []} people={people} onChange={(ids) => setPiece(i, { eligible: ids })} />
                <OwnRates row={r} people={people} onChange={(patch) => setPiece(i, patch)} />
              </>
            )}
            <DaftarColumn row={r} onChange={(patch) => setPiece(i, patch)} />                {/* G43-2b */}
            </div>
            </div>
          ))}
          <button type="button" className="btn-ghost" onClick={() => setPieceRates([...pieceRates, { code: "", label: "", unit: "m3", rate: "" }])}>
            + Tambah tarif
          </button>
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 6 }}>
            Mengubah tarif tidak mengubah jumlah yang sudah diisi: ketik ulang jumlahnya di Item manual untuk memakai tarif baru.
            Nama &quot;Kubikasi&quot; memakai kolom Kubikasi yang sudah ada. Dicatat per hari: dicatat HR atau operator di
            Produksi, payroll menghitung sendiri dan Item manual hanya menampilkannya. Hari kerja dari catatan harian:
            dihitung sendiri dari tanggal yang punya catatan (mis. uang makan per hari kerja).
          </div>
          {err("piece_rates")}
          {pieceRates.some((r) => r.source === "produksi" || r.source === "bagi_hasil" || r.source === "hari_kerja") && (
            <>
              <RekapSignatures value={form.rekap_signatures} onChange={(v) => set("rekap_signatures", v)} />   {/* G43-3b */}
              {err("rekap_signatures")}
            </>
          )}
        </div>
      </Section>

      {/* G29-3 */}
      <Section title="Pengajuan kasbon dari HP"
               hint="Karyawan mengajukan di HP; HR menyetujui di Payroll → Pinjaman & kasbon. Dipotong dari gaji setelah uangnya dicairkan.">
        <KasbonSettings value={form.kasbon_requests} onChange={(v) => set("kasbon_requests", v)} />
        <div style={{ gridColumn: "1 / -1" }}>{err("kasbon_requests")}</div>
      </Section>

      <Section title="BPJS Ketenagakerjaan & UMK" hint="JHT 2% dipotong dari karyawan; JHT 3,7%, JKK dan JKM ditanggung perusahaan.">
        <label>
          <div className="label">Kelompok risiko JKK</div>
          <select className="input" value={form.jkk_rate} onChange={(e) => set("jkk_rate", e.target.value)} style={{ width: "100%" }}>
            {JKK.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={form.bpjs_base_includes_allowance}
                 onChange={(e) => set("bpjs_base_includes_allowance", e.target.checked)} />
          Upah BPJS = gaji pokok + tunjangan tetap
        </label>
        {/* G16-1: Jaminan Pensiun (only for employees ticked "Ikut JP" in Karyawan) */}
        <label>
          <div className="label">JP 1% karyawan</div>
          <select className="input" style={{ width: "100%" }} value={form.jp_employee_by_company ? "company" : "employee"}
                  onChange={(e) => set("jp_employee_by_company", e.target.value === "company")}>
            <option value="employee">Dipotong dari gaji</option>
            <option value="company">Ditanggung perusahaan</option>
          </select>
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
            Hanya untuk karyawan yang dicentang &quot;Ikut Jaminan Pensiun&quot;. JP perusahaan 2%.
          </div>
        </label>
        {money("jp_wage_cap", "Batas upah JP", "Dari surat BPJS Ketenagakerjaan, berubah setiap tahun. 0 = belum diisi.")}
        {money("minimum_wage", "UMK", "Untuk catatan gaji di bawah UMK, hanya karyawan dengan masa kerja kurang dari "
                                      + "1 tahun (UU No. 27/2026 Pasal 140). Ganti setiap Januari. 0 = tidak dicek.")}
      </Section>

      {/* G16-1: PPh 21 rules (Pak Holan, 20 Nov 2026); used when PPh 21 is switched on */}
      {/* G16-4 */}
      <Section title="Hak akhir" hint="Dipakai di Karyawan → Hitung hak akhir.">
        <div>
          <label className="label" htmlFor="pisah">Uang pisah bila PK / PP / PKB tidak mengatur</label>
          <select id="pisah" className="input" style={{ width: "100%" }} value={Number(form.separation_pay_months ?? 1)}
                  onChange={(e) => set("separation_pay_months", String(e.target.value))}>
            {Array.from(new Set([0.5, 1, 1.5, 2, 3, Number(form.separation_pay_months ?? 1)])).sort((a, b) => a - b).map((n) => (
              <option key={n} value={n}>{String(n).replace(".", ",")} bulan upah{n === 1 ? " (UU, paling sedikit)" : ""}</option>
            ))}
          </select>
          <div style={{ fontSize: 12, color: Number(form.separation_pay_months ?? 1) >= 1 ? "var(--steel)" : "#2563A8", marginTop: 3 }}>
            UU No. 27/2026 Pasal 233: untuk karyawan yang mengundurkan diri, mangkir 5 hari, dan beberapa alasan lain.
          </div>
        </div>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, marginTop: 10 }}>
          <input type="checkbox" checked={!!form.small_business} onChange={(e) => set("small_business", e.target.checked)} />
          Usaha mikro / kecil: besaran hak akhir sesuai kesepakatan (Pasal 250)
        </label>
      </Section>

      <Section title="PPh 21" hint={form.pph21_enabled ? "PPh 21 dihitung di slip payroll draft (setelah Hitung ulang)."
                                                         : "Belum dipakai di slip. Dipakai saat PPh 21 dinyalakan."}>
        {/* G16-3: the switch, with what is still missing next to it */}
        <div>
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, fontWeight: 700 }}>
            <input type="checkbox" checked={!!form.pph21_enabled} onChange={(e) => set("pph21_enabled", e.target.checked)} />
            Hitung PPh 21 di slip
          </label>
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
            Berlaku untuk payroll draft setelah Hitung ulang. Payroll terkunci tidak berubah.
          </div>
          {ready && (ready.missing_opening > 0 || ready.ptkp_unchecked > 0 || (ready.opening_overlap ?? 0) > 0) && (
            <div style={{ fontSize: 12.5, color: "#2563A8", marginTop: 6 }}>
              <Info size={12} style={{ verticalAlign: "-1px" }} /> Sebelum dinyalakan:
              {ready.missing_opening > 0 && <> saldo awal PPh 21 {ready.year} belum diisi untuk {ready.missing_opening} karyawan
                (<Link href="/dashboard/payroll/saldo-pph21">isi</Link>);</>}
              {ready.ptkp_unchecked > 0 && <> status PTKP belum dicek untuk {ready.ptkp_unchecked} karyawan.</>}
              {(ready.opening_overlap ?? 0) > 0 && <> saldo awal tumpang tindih dengan payroll SeeGaji untuk{" "}
                {ready.opening_overlap} karyawan (<Link href="/dashboard/payroll/saldo-pph21">perbaiki</Link>).</>}
            </div>
          )}
        </div>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={form.pph21_late_reduces_bruto ?? true}
                 onChange={(e) => set("pph21_late_reduces_bruto", e.target.checked)} />
          Potongan keterlambatan mengurangi bruto
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={form.pph21_company_jht_in_bruto ?? true}
                 onChange={(e) => set("pph21_company_jht_in_bruto", e.target.checked)} />
          JHT 2% karyawan yang ditanggung perusahaan masuk bruto
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14 }}>
          <input type="checkbox" checked={form.pph21_company_jp_in_bruto ?? true}
                 onChange={(e) => set("pph21_company_jp_in_bruto", e.target.checked)} />
          JP 1% karyawan yang ditanggung perusahaan masuk bruto
        </label>
        <label>
          <div className="label">Masa pajak ikut</div>
          <select className="input" style={{ width: "100%" }} value={form.pph21_tax_month ?? "earliest"}
                  onChange={(e) => set("pph21_tax_month", e.target.value as MasaMode)}>
            {(Object.keys(MASA_LABELS) as MasaMode[]).map((m) => <option key={m} value={m}>{MASA_LABELS[m]}</option>)}
          </select>
          <div style={{ fontSize: 12, color: form.pph21_tax_month === "earliest" ? "var(--steel)" : "#8A5A00", marginTop: 3 }}>
            {form.pph21_tax_month === "earliest"
              ? <>PMK 168/2023 Pasal 19: PPh 21 terutang saat dibayar atau saat periode selesai, mana yang lebih dulu.
                  Periode s/d 25 Nov dibayar 5 Des = masa November. Masa Desember menghitung PPh 21 setahun.</>
              : <>Pilihan perusahaan, bukan aturan. Aturannya: dibayar atau periode selesai, mana yang lebih dulu
                  (PMK 168/2023 Pasal 19).</>}
          </div>
        </label>
        <label>
          <div className="label">Berlaku untuk periode yang berakhir sejak</div>
          <input className="input" type="month" style={{ width: "100%" }}
                 value={(form.pph21_tax_month_since ?? "").slice(0, 7)}
                 onChange={(e) => set("pph21_tax_month_since", e.target.value ? `${e.target.value}-01` : null)} />
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>
            Kosong = semua periode. Payroll yang sudah dikunci tidak pernah pindah masa.
            {(form.pph21_tax_month_history ?? []).length > 0 && (
              <> Sebelumnya: {(form.pph21_tax_month_history ?? []).map((h) =>
                `${MASA_LABELS[h.mode] ?? h.mode}${h.since ? ` (sejak ${h.since.slice(0, 7)})` : ""}`).join("; ")}.</>
            )}
          </div>
        </label>
        {masaAsk && (                                                                 // G16-5a (D80)
          <div style={{ gridColumn: "1 / -1", background: "#FDF1D8", border: "1px solid #F4D9A3", borderRadius: 12,
                        padding: "12px 14px", fontSize: 13.5, color: "#5A3A00", display: "flex", flexDirection: "column", gap: 6 }}>
            <b>Perubahan masa pajak ini mengubah payroll yang sudah ada. Periksa dulu:</b>
            {masaAsk.moves.map((m, i) => <div key={`m${i}`}>• {m.run}: masa {m.before} → <b>{m.after}</b></div>)}
            {masaAsk.warnings.map((w, i) => <div key={`w${i}`}>⚠ {w.text}</div>)}
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
              <button type="button" className="btn-rust" disabled={busy} onClick={() => save(true)}>Ya, simpan perubahan masa</button>
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => setMasaAsk(null)}>Batal</button>
            </div>
          </div>
        )}
      </Section>

      <Section title="Slip gaji" hint="Tampil di setiap slip yang dicetak.">
        {/* G33-1: one place for the company's name, address and logo */}
        <div style={{ gridColumn: "1 / -1", fontSize: 13.5, color: "var(--steel)" }}>
          Logo, nama, alamat dan telepon di slip diatur di{" "}
          <Link href="/dashboard/profil-perusahaan" style={{ fontWeight: 600 }}>Profil perusahaan</Link> (Pemilik / Admin).
        </div>
        <label>
          <div className="label">Tempat (di atas tanda tangan)</div>
          <input className="input" value={form.slip_place} onChange={(e) => set("slip_place", e.target.value)} placeholder="Bintan" style={{ width: "100%" }} />
        </label>
        <label>
          <div className="label">Penanda tangan perusahaan</div>
          <input className="input" value={form.slip_signer} onChange={(e) => set("slip_signer", e.target.value)} placeholder="HRD" style={{ width: "100%" }} />
        </label>
      </Section>

      {/* G42: the slip on the worker's phone (backend/apps/payroll/phone_slip.py) */}
      {(() => {
        const ps = { ...PHONE_SLIPS_OFF, ...(form.phone_slips ?? {}) };
        const put = (patch: Partial<typeof ps>) => set("phone_slips", { ...ps, ...patch });
        return (
          <Section title="Slip gaji di HP" hint="Karyawan melihat slipnya sendiri di HP setelah payroll dikunci. Slip cetak tidak berubah.">
            <label style={{ gridColumn: "1 / -1", display: "flex", gap: 8, alignItems: "center", fontWeight: 600 }}>
              <input type="checkbox" checked={ps.enabled} onChange={(e) => put({ enabled: e.target.checked })} />
              Tampilkan slip gaji di HP karyawan
            </label>
            {ps.enabled && (
              <>
                <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
                  <legend className="label">Slip muncul</legend>
                  <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14, marginTop: 4 }}>
                    <input type="radio" name="ps-when" checked={ps.when === "lock"} onChange={() => put({ when: "lock" })} />
                    Saat payroll dikunci
                  </label>
                  <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14, marginTop: 4, flexWrap: "wrap" }}>
                    <input type="radio" name="ps-when" checked={ps.when === "pay_date"} onChange={() => put({ when: "pay_date" })} />
                    Pada tanggal bayar, pukul
                    <input className="input" type="time" value={ps.time} disabled={ps.when !== "pay_date"}
                           onChange={(e) => put({ time: e.target.value || "08:00" })} style={{ width: 110, padding: "4px 8px" }} />
                  </label>
                  <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
                    Tanggal bayar diisi di setiap payroll. Payroll tanpa tanggal bayar: slip muncul saat dikunci. Buka kunci =
                    slip ditarik dari HP sampai dikunci lagi.
                  </div>
                </fieldset>
                <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
                  <legend className="label">Slip lama</legend>
                  <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14, marginTop: 4 }}>
                    <input type="radio" name="ps-since" checked={ps.since === null} onChange={() => put({ since: null })} />
                    Semua payroll yang sudah dikunci
                  </label>
                  <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14, marginTop: 4, flexWrap: "wrap" }}>
                    <input type="radio" name="ps-since" checked={ps.since !== null}
                           onChange={() => put({ since: todayISO().slice(0, 7) })} />
                    Mulai payroll bulan
                    <input className="input" type="month" value={ps.since ?? ""} disabled={ps.since === null}
                           onChange={(e) => e.target.value && put({ since: e.target.value })} style={{ width: 160, padding: "4px 8px" }} />
                  </label>
                  <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
                    Bulan payroll = bulan akhir periodenya (26 Okt – 25 Nov = November).
                  </div>
                </fieldset>
              </>
            )}
          </Section>
        );
      })()}

      {message && (
        <div style={{ background: message.ok ? "var(--workshop-lt)" : "var(--danger-light)", color: message.ok ? "var(--workshop)" : "var(--danger)",
                      padding: "10px 14px", borderRadius: 8, fontWeight: 600, fontSize: 14, marginBottom: 12 }}>{message.text}</div>
      )}
      <button className="btn-rust" onClick={() => save()} disabled={busy} style={{ display: "flex", alignItems: "center", gap: 6 }}>
        {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={15} />} Simpan pengaturan
      </button>
    </div>
  );
}
