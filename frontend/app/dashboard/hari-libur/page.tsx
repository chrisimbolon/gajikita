"use client";
// =============================================================================
// /dashboard/hari-libur?tahun=2027 — Pengaturan → Hari libur (G45-5b, 29 Des 2026).
// The official list (SKB 3 Menteri) with one answer per day: Libur or Masuk, for everybody or for some. Libur becomes a
// Kejadian, so payroll, leave and the recap follow. Nothing counts before Simpan. A day that has passed without an answer
// starts empty: HR says what really happened. A locked payroll can't change. HR, Admin and Pemilik only.
// =============================================================================
import HelpLink from "@/components/guide/HelpLink";
import WhoPicker from "@/components/WhoPicker";
import { HolidayAnswers, HolidayChoice, HolidayRow, HolidayWho, HolidayYear, holidayApi, holidayDate, startChoice } from "@/lib/api/holidays";
import { Employee, Site, hrApi, readErrors } from "@/lib/api/hr";
import { todayISO } from "@/lib/format";
import { useView } from "@/lib/useView";
import { CheckCircle2, ChevronDown, ChevronUp, Loader2, Lock, Plus, Save } from "lucide-react";
import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";

const KEJADIAN = "/dashboard/absensi/kejadian";
const ALL: HolidayWho = { everyone: true, site_ids: [], employee_ids: [] };
const CHIP: Record<HolidayRow["kind"], { background: string; color: string }> = {
  nasional: { background: "var(--danger-light)", color: "#A3261C" },
  bersama: { background: "var(--hazard-light)", color: "var(--hazard-dark)" },
};
const whoOf = (r: HolidayRow): HolidayWho => (!r.event ? ALL : {
  everyone: r.event.everyone, site_ids: r.event.sites.map((s) => s.id), employee_ids: r.event.employees.map((e) => e.id) });
const sameIds = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));
const sameWho = (a: HolidayWho, b: HolidayWho) =>
  a.everyone === b.everyone && (a.everyone || (sameIds(a.site_ids, b.site_ids) && sameIds(a.employee_ids, b.employee_ids)));

export default function HariLiburPage() {
  const [data, setData] = useState<HolidayYear | null>(null);
  const [sites, setSites] = useState<Site[]>([]);
  const [people, setPeople] = useState<Employee[]>([]);
  const [choice, setChoice] = useState<Record<string, HolidayChoice | null>>({});
  const [who, setWho] = useState<Record<string, HolidayWho>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const today = todayISO();
  const phone = useView() === "phone";                     // two columns: the day, and the answer under your thumb

  const show = useCallback((d: HolidayYear) => {
    setData(d); setOpen(null); setProblems({}); setError(null);
    setChoice(Object.fromEntries(d.rows.map((r) => [r.key, startChoice(r, todayISO())])));
    setWho(Object.fromEntries(d.rows.map((r) => [r.key, whoOf(r)])));
  }, []);
  const load = useCallback(async (year?: number) => {
    setBusy(true);
    try { show(await holidayApi.year(year)); }
    catch (err) { setError(readErrors(err).summary); }
    finally { setBusy(false); }
  }, [show]);
  useEffect(() => {
    load(Number(new URLSearchParams(window.location.search).get("tahun")) || undefined);
    Promise.all([hrApi.sites(), hrApi.employees()]).then(([s, p]) => { setSites(s.filter((x) => x.is_active)); setPeople(p); })
      .catch(() => undefined);                              // only the chooser needs them
  }, [load]);

  if (!data) {
    return error ? <div className="card" style={{ color: "var(--danger)" }}>{error}</div>
                 : <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>;
  }

  // touched = HR changed something on the row; toSend also holds the usual answers for days to come
  const touched = (r: HolidayRow) => choice[r.key] !== startChoice(r, today) || (choice[r.key] === "libur" && !sameWho(who[r.key], whoOf(r)));
  const toSend = data.rows.filter((r) => choice[r.key] && (choice[r.key] !== r.choice || touched(r)));
  const dirty = data.rows.some(touched);
  const open_ = data.rows.filter((r) => !r.locked && !choice[r.key]).length;                   // passed, nobody said
  const counted = (k: HolidayRow["kind"]) => data.rows.filter((r) => r.kind === k).length;

  const goto = (year: number) => {
    if (year === data.year || (dirty && !window.confirm(`Perubahan ${data.year} belum disimpan. Pindah tahun tanpa menyimpan?`))) return;
    setDone(null);
    load(year);
  };
  const save = async () => {
    const answers: HolidayAnswers = {};
    toSend.forEach((r) => { answers[r.key] = { choice: choice[r.key]!, ...(choice[r.key] === "libur" ? { who: who[r.key] } : {}) }; });
    setBusy(true); setError(null); setDone(null); setProblems({});
    try { const d = await holidayApi.save(answers, data.year); show(d); setDone(d.message); }
    catch (err) {
      const list = (err as { response?: { data?: { problems?: { key: string; message: string }[] } } }).response?.data?.problems ?? [];
      setProblems(Object.fromEntries(list.map((p) => [p.key, p.message])));
      setError(list.length ? "Belum ada yang disimpan. Periksa baris yang bertanda merah." : readErrors(err).summary);
    } finally { setBusy(false); }
  };

  const seg = (r: HolidayRow, c: HolidayChoice) => {
    const on = choice[r.key] === c;
    return (
      <button type="button" key={c} disabled={busy || !!r.locked} aria-pressed={on}
              onClick={() => { setChoice({ ...choice, [r.key]: c }); if (c === "masuk" && open === r.key) setOpen(null); }}
              style={{ border: "none", padding: "6px 14px", fontSize: 13, fontWeight: 700, cursor: r.locked ? "default" : "pointer",
                       background: !on ? "#fff" : c === "libur" ? "var(--midnight)" : "var(--hazard-light)",
                       color: !on ? "var(--steel)" : c === "libur" ? "#fff" : "var(--hazard-dark)" }}>
        {c === "libur" ? "Libur" : "Masuk"}
      </button>
    );
  };
  const whoText = (r: HolidayRow) => {
    const w = who[r.key];
    if (w.everyone) return "Semua karyawan";
    if (sameWho(w, whoOf(r)) && r.event) return r.event.who;
    return [w.site_ids.length && `${w.site_ids.length} lokasi`, w.employee_ids.length && `${w.employee_ids.length} karyawan`].filter(Boolean).join(", ") || "Belum dipilih";
  };

  const whoCell = (r: HolidayRow, c: HolidayChoice | null, long: boolean) => (
    c !== "libur" ? <span style={{ color: "var(--steel)" }}>-</span>
    : r.locked ? r.event?.who
    : long ? <>{r.event!.who} · <Link href={KEJADIAN} style={{ color: "var(--action)" }}>ubah di Kejadian</Link></>
    : (
      <button type="button" disabled={busy} onClick={() => setOpen(open === r.key ? null : r.key)} aria-expanded={open === r.key}
              style={{ background: "none", border: "none", padding: "4px 0", cursor: "pointer", color: "var(--ink)", fontSize: 13, textAlign: "left" }}>
        {whoText(r)} {open === r.key ? <ChevronUp size={13} style={{ verticalAlign: "-2px" }} /> : <ChevronDown size={13} style={{ verticalAlign: "-2px" }} />}
      </button>
    )
  );

  return (
    <div style={{ maxWidth: 1080 }}>
      <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Hari libur<HelpLink to="hari-libur" /></h1>
      <p style={{ color: "var(--steel)", margin: "0 0 16px", fontSize: 14, maxWidth: 760 }}>
        Daftar resmi pemerintah. Pilih <b>Libur</b> atau <b>Masuk</b> untuk perusahaan ini, sekali setahun. Di hari libur tidak ada
        yang tercatat tidak hadir, cuti tidak berkurang, dan yang tetap masuk dihitung lembur hari libur.
      </p>

      <div className="card" style={{ padding: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", padding: "14px 16px" }}>
          <div style={{ display: "inline-flex", border: "1px solid var(--line)", borderRadius: 9, overflow: "hidden" }}>
            {data.years.map((y) => (
              <button key={y} type="button" onClick={() => goto(y)} disabled={busy} aria-pressed={y === data.year}
                      style={{ border: "none", padding: "7px 15px", fontWeight: 700, fontSize: 13.5, cursor: "pointer",
                               background: y === data.year ? "var(--midnight)" : "#fff", color: y === data.year ? "#fff" : "var(--steel)" }}>{y}</button>
            ))}
          </div>
          <span style={{ flex: "1 1 260px", fontSize: 13, color: "var(--steel)" }}>
            Sumber: {data.source} · {counted("nasional")} libur nasional, {counted("bersama")} cuti bersama
          </span>
          <Link href={`${KEJADIAN}?baru=libur`} className="btn-ghost" style={{ display: "inline-flex", alignItems: "center", gap: 6, textDecoration: "none", fontSize: 13.5 }}>
            <Plus size={14} /> Libur perusahaan sendiri</Link>
        </div>
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead><tr>{(phone ? ["Hari libur", "Pilihan"] : ["Tanggal", "Hari libur", "Jenis", "Di perusahaan ini", "Berlaku untuk"])
              .map((t) => <th key={t}>{t}</th>)}</tr></thead>
            <tbody>
              {data.rows.map((r) => {
                const c = choice[r.key];
                const long = !!r.event && r.event.start !== r.event.end;                   // entered as a range: changed in Kejadian
                return (
                  <Fragment key={r.key}>
                    <tr style={{ background: problems[r.key] ? "#FDECEC" : touched(r) ? "var(--paper)" : undefined }}>
                      {!phone && <td style={{ whiteSpace: "nowrap", fontSize: 13.5 }}>{r.day}, {holidayDate(r.date)}</td>}
                      <td>
                        {phone && <div style={{ fontSize: 12.5, color: "var(--steel)" }}>{r.day}, {holidayDate(r.date)}</div>}
                        <b>{r.name}</b>
                        {r.moved && r.event && <div style={{ fontSize: 12.5, color: "var(--hazard-dark)" }}>Liburnya digeser ke {holidayDate(r.event.start)}</div>}
                        {r.locked && <div style={{ fontSize: 12.5, color: "var(--steel)" }}><Lock size={11} style={{ verticalAlign: "-1px" }} /> {r.locked} sudah dikunci</div>}
                        {!r.locked && !c && <div style={{ fontSize: 12.5, color: "var(--steel)" }}>Belum dipilih</div>}
                        {problems[r.key] && <div style={{ fontSize: 12.5, color: "var(--danger)", fontWeight: 700 }}>{problems[r.key]}</div>}
                      </td>
                      {!phone && <td><span className="pill" style={{ ...CHIP[r.kind], fontSize: 12, fontWeight: 700, whiteSpace: "nowrap" }}>{r.kind_label}</span></td>}
                      <td>
                        <div style={{ display: "inline-flex", border: "1px solid var(--line)", borderRadius: 9, overflow: "hidden", opacity: r.locked ? 0.6 : 1 }}>
                          {seg(r, "libur")}{seg(r, "masuk")}
                        </div>
                        {phone && c === "libur" && <div style={{ fontSize: 13, marginTop: 4 }}>{whoCell(r, c, long)}</div>}
                      </td>
                      {!phone && <td style={{ fontSize: 13 }}>{whoCell(r, c, long)}</td>}
                    </tr>
                    {open === r.key && (
                      <tr><td colSpan={phone ? 2 : 5} style={{ background: "var(--paper)" }}>
                        <div style={{ maxWidth: 560, padding: "4px 0 8px", fontSize: 14 }}>
                          <label style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 6 }}>
                            <input type="radio" checked={who[r.key].everyone} onChange={() => setWho({ ...who, [r.key]: { ...who[r.key], everyone: true } })} /> Semua karyawan
                          </label>
                          <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
                            <input type="radio" checked={!who[r.key].everyone} onChange={() => setWho({ ...who, [r.key]: { ...who[r.key], everyone: false } })} />
                            Lokasi dan/atau karyawan tertentu; yang lain tetap masuk
                          </label>
                          {!who[r.key].everyone && <WhoPicker value={who[r.key]} sites={sites} people={people}
                                                              onChange={(v) => setWho({ ...who, [r.key]: { everyone: false, ...v } })} />}
                        </div>
                      </td></tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap", padding: "14px 16px", position: phone ? "static" : "sticky", bottom: 0,
                      background: "#fff", borderTop: "1px solid var(--line)", borderRadius: "0 0 14px 14px" }}>
          <div style={{ flex: "1 1 320px", fontSize: 13, color: "var(--steel)" }}>
            {error ? <b style={{ color: "var(--danger)" }}>{error}</b>
              : done && !dirty ? <b style={{ color: "var(--workshop)" }}><CheckCircle2 size={15} style={{ verticalAlign: "-3px" }} /> {done}</b>
              : toSend.length ? <><b style={{ color: "var(--ink)" }}>{toSend.length} hari belum disimpan.</b> Untuk hari yang akan datang, libur nasional awalnya Libur dan
                  cuti bersama awalnya Masuk, karena perusahaan yang memilih.</>
              : open_ ? <>{open_} hari yang sudah lewat belum dipilih. Yang perlu dipilih hanya yang payroll-nya belum dikunci;
                  yang lain boleh dibiarkan.</>
              : <>Semua pilihan {data.year} sudah tersimpan. Kalau pemerintah menggeser tanggal, ubah tanggalnya di{" "}
                  <Link href={KEJADIAN} style={{ color: "var(--action)" }}>Kejadian</Link>.</>}
          </div>
          <button className="btn-rust" onClick={save} disabled={busy || !toSend.length} style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={15} />} Simpan hari libur {data.year}
          </button>
        </div>
      </div>

      {data.own.length > 0 && (
        <div className="card" style={{ marginTop: 16, padding: "14px 16px" }}>
          <div style={{ fontWeight: 700, marginBottom: 6 }}>Libur perusahaan sendiri {data.year}</div>
          {data.own.map((e) => (
            <div key={e.id} style={{ fontSize: 13.5, padding: "5px 0", borderTop: "1px solid var(--line)" }}>
              {holidayDate(e.start)}{e.end !== e.start ? ` – ${holidayDate(e.end)}` : ""} · <b>{e.reason}</b> · {e.who}
            </div>
          ))}
          <Link href={KEJADIAN} style={{ display: "inline-block", marginTop: 8, fontSize: 13, color: "var(--action)", fontWeight: 700 }}>Ubah di Kejadian</Link>
        </div>
      )}
    </div>
  );
}
