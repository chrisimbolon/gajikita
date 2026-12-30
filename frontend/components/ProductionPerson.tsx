"use client";
// =============================================================================
// === frontend/components/ProductionPerson.tsx ===
// G43-1b (24 Des 2026): Produksi → «Per karyawan». One person's payroll period the way DKCB's paper "Rekapan Supir
// Cadangan" reads: every entry (date, jenis, pekerjaan, alat / kendaraan, dicatat), what each date counts
// («Dihitung»: 2 trip = 1 hari, 1 trip = ½ hari, set by hand by HR with a reason), then the pay per rate and what
// reaches the payroll line. "+ Catat" for HR, "Cetak rekapan" (the browser's print) and "Unduh Excel".
// Everything is worked out by the server (backend/apps/payroll/production.py person_payload): this page only shows
// it, so it can never disagree with the payroll. A staff role gets no rupiah (the server strips it).
// G43-2b: a «Bagi hasil kendaraan» rate (Ismet): trips by route, «ongkos − solar = kotor × 30%», and its Isi solar
// list; a «Hari kerja» rate (uang makan harian) lists its days with HR's added / removed ones
// (components/ProductionPersonExtras.tsx).
// =============================================================================
import ProductionEntryForm from "@/components/ProductionEntryForm";
import { SignatureRow } from "@/components/payroll/RekapSignatures";                            // G43-3b
import ProductionMove from "@/components/ProductionMove";                                    // G48b
import { useStaffView } from "@/components/StaffReadOnly";
import { FuelPanel, WorkdayPanel } from "@/components/ProductionPersonExtras";            // G43-2b
import { readErrors } from "@/lib/api/hr";
import { periodText } from "@/lib/api/leave";
import { EntryBody, PersonDay, PersonPeriod, ProdEntry, productionApi, qtyText, spanOf } from "@/lib/api/production";
import { rupiah, todayISO } from "@/lib/format";
import { Download, Loader2, Pencil, Plus, Printer, X } from "lucide-react";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";

const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };
/** a day count as people write it: 0.5 -> "½", 1.5 -> "1½", 7.50 -> "7½"; other quantities as qtyText */
const dayText = (v: string | number) => {
  const n = Number(v);
  const whole = Math.floor(n);
  return n - whole === 0.5 ? `${whole || ""}½` : qtyText(n);
};
const CHIPS = [["var(--marigold-soft)", "var(--marigold-ink)"], ["var(--info-soft)", "var(--action)"],
               ["var(--workshop-lt)", "#1E6B44"], ["var(--paper-2)", "var(--ink-soft)"]];

export default function ProductionPerson({ month, ro, onChanged }: {
  month: string; ro: boolean;
  onChanged?: () => void;                                          // the «Per jenis» totals reload too
}) {
  const staff = useStaffView();
  const [employee, setEmployee] = useState("");
  const [data, setData] = useState<PersonPeriod | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);        // the jenis code of the open "+ Catat" form
  const [fixing, setFixing] = useState<string | null>(null);        // "<code>|<date>"
  const [fixValue, setFixValue] = useState("");
  const [fixReason, setFixReason] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (m: string, emp: string) => {
    try { setData(await productionApi.person(m, emp)); setError(null); }
    catch (err) { setError(readErrors(err).summary); }
  }, []);
  useEffect(() => { if (month) load(month, employee); }, [load, month, employee]);

  const person = data?.person ?? null;
  const locked = !!data?.period.locked;
  const canWrite = !ro && !locked;
  const chip = useMemo(() => {
    const out: Record<string, React.CSSProperties> = {};
    (person?.summary ?? []).forEach((s, i) => {
      const [bg, fg] = CHIPS[i % CHIPS.length];
      out[s.code] = { background: bg, color: fg };
    });
    return out;
  }, [person]);
  const label = (code: string) => person?.summary.find((s) => s.code === code)?.label ?? code;
  const dayOf = useMemo(() => {
    const out: Record<string, PersonDay> = {};
    (person?.days ?? []).forEach((d) => { out[`${d.code}|${d.date}`] = d; });
    return out;
  }, [person]);
  const entryRates = (person?.summary ?? []).filter((s) => s.source === "produksi" || s.source === "bagi_hasil");
  const routeName = (x: ProdEntry) =>                                                       // G43-2b
    x.route ? person?.summary.find((s) => s.code === x.code)?.routes?.find((r) => r.code === x.route)?.name ?? x.route : "";
  const toolsFor = (code: string) =>
    Array.from(new Set((person?.entries ?? []).filter((x) => x.code === code && x.tool).map((x) => x.tool as string)));

  const after = async (message: string) => {
    setDone(message); await load(month, employee); onChanged?.();
  };
  const save = async (body: EntryBody): Promise<boolean> => {
    setError(null); setDone(null);
    try { await after((await productionApi.hrAdd(body)).message); return true; }
    catch (err) { setError(readErrors(err).summary); return false; }
  };
  const remove = async (x: ProdEntry) => {
    if (!window.confirm(`Hapus ${label(x.code)}, ${periodText(x.date, x.date)}, ${qtyText(x.quantity)} ${x.unit}?`)) return;
    setError(null); setDone(null);
    try { await after((await productionApi.hrRemove(x.id)).message); }
    catch (err) { setError(readErrors(err).summary); }
  };
  const openFix = (d: PersonDay) => {
    setFixing(`${d.code}|${d.date}`); setFixValue(d.fix ? String(Number(d.value)) : ""); setFixReason(d.fix?.reason ?? "");
  };
  const saveFix = async (d: PersonDay) => {
    if (!person) return;
    setBusy(true); setError(null); setDone(null);
    try {
      const r = await productionApi.dayFix({ code: d.code, employee: person.id, date: d.date, value: fixValue, reason: fixReason.trim() });
      setFixing(null); await after(r.message);
    } catch (err) { setError(readErrors(err).summary); }
    finally { setBusy(false); }
  };
  const download = async () => {
    if (!person) return;
    setError(null);
    try { await productionApi.downloadPerson(month, person.id, person.full_name); }
    catch (err) { setError(readErrors(err).summary); }
  };

  if (!data) {
    return <div className="card" style={{ color: "var(--steel)" }}>{error ?? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />}</div>;
  }

  const seen = new Set<string>();
  return (
    <div className="card">
      <div className="no-print" style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "flex-end" }}>
        <label style={{ fontSize: 13.5 }}>
          <div className="label">Karyawan</div>
          <select className="input" value={employee} style={{ minWidth: 280 }}
                  onChange={(e) => { setEmployee(e.target.value); setAdding(null); setFixing(null); setDone(null); }}>
            <option value="">Pilih karyawan</option>
            {data.people.map((p) => <option key={p.id} value={p.id}>{p.full_name}{p.position ? ` · ${p.position}` : ""}</option>)}
          </select>
        </label>
        {person && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {canWrite && entryRates.length > 0 && (
              <button className="btn-rust" onClick={() => setAdding(adding ? null : entryRates[0].code)}><Plus size={15} /> Catat</button>
            )}
            <button className="btn-ghost" onClick={() => window.print()}><Printer size={15} style={{ verticalAlign: "-2px" }} /> Cetak rekapan</button>
            <button className="btn-ghost" onClick={download}><Download size={15} style={{ verticalAlign: "-2px" }} /> Unduh Excel</button>
          </div>
        )}
      </div>

      {error && <div className="no-print" style={{ color: "var(--danger)", marginTop: 10, fontWeight: 600 }}>{error}</div>}
      {done && <div className="no-print" style={{ color: "var(--workshop)", marginTop: 10, fontWeight: 700 }}>{done}</div>}

      {!person ? (
        <div style={{ ...small, fontSize: 13.5, marginTop: 12 }}>
          {data.people.length
            ? "Pilih karyawan untuk melihat semua catatannya di periode ini, seperti rekapan kertas: trip, jam, hari yang dihitung, dan gajinya."
            : "Belum ada yang dicatat per hari. Atur tarifnya di Pengaturan payroll → Tarif per satuan (Dicatat per hari)."}
        </div>
      ) : (
        <>
          <div style={{ marginTop: 14 }}>
            <div className="display" style={{ fontSize: 21 }}>{person.full_name}{person.position ? ` · ${person.position}` : ""}</div>
            <div style={small}>
              Periode {periodText(data.period.start, data.period.end)}{data.period.run ? ` · ${data.period.run.name}` : " · payroll belum dibuat"}
              {locked && " · payroll dikunci: hanya bisa dilihat"}
            </div>
          </div>

          {adding && canWrite && (
            <div className="no-print" style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 12, marginTop: 12, maxWidth: 560 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 8, flexWrap: "wrap" }}>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {entryRates.map((s) => (
                    <button key={s.code} className={s.code === adding ? "btn-rust" : "btn-ghost"} style={{ padding: "6px 12px", fontSize: 13 }}
                            onClick={() => setAdding(s.code)}>{s.label}</button>
                  ))}
                </div>
                <button onClick={() => setAdding(null)} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
              </div>
              {entryRates.filter((s) => s.code === adding).map((s) => ({ s, span: spanOf(s, data.period) })).map(({ s, span }) => (   /* G48: its own dates */
                <div key={s.code}>
                  {s.calendar && <div style={{ ...small, marginBottom: 8 }}>{s.label} dihitung per bulan kalender: {periodText(span.start, span.end)}.</div>}
                  {s.rule && <div style={{ ...small, marginBottom: 8 }}>Dicatat dalam {s.entry_unit}: {s.rule}.</div>}
                  <ProductionEntryForm key={`${s.code}-${person.id}`} code={s.code} unit={s.entry_unit}
                                       people={[{ id: person.id, full_name: person.full_name, employee_no: person.employee_no }]}
                                       today={span.end < todayISO() ? span.end : todayISO()} earliest={span.start}
                                       askTool={s.ask_tool} tools={toolsFor(s.code)} onSave={save}
                                       routes={s.source === "bagi_hasil" ? s.routes ?? [] : []} />
                </div>
              ))}
            </div>
          )}

          {person.entries.length === 0 ? (
            <div style={{ ...small, fontSize: 13.5, marginTop: 12 }}>Belum ada catatan di periode ini.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table" style={{ marginTop: 12 }}>
                <thead><tr><th>Tanggal</th><th>Jenis</th><th>Pekerjaan (catatan)</th><th>Alat / kendaraan</th>
                  <th style={{ textAlign: "right" }}>Dicatat</th><th style={{ textAlign: "right" }}>Dihitung</th><th>Oleh</th>
                  <th className="no-print" /></tr></thead>
                <tbody>
                  {person.entries.map((x) => {
                    const key = `${x.code}|${x.date}`;
                    const first = !seen.has(key);
                    seen.add(key);
                    const d = first ? dayOf[key] : undefined;
                    const halfOrZero = d && d.unit !== x.unit && Number(d.value) < 1;
                    return (
                      <Fragment key={x.id}>
                        <tr>
                          <td className="mono" style={{ whiteSpace: "nowrap" }}>{first ? periodText(x.date, x.date) : ""}</td>
                          <td><span className="pill" style={chip[x.code]}>{label(x.code)}</span></td>
                          <td>{[routeName(x), x.ref && `No. ${x.ref}`, x.note].filter(Boolean).join(" · ") || "-"}</td>
                          <td>{x.tool || "-"}</td>
                          <td className="mono" style={{ textAlign: "right", whiteSpace: "nowrap" }}>{qtyText(x.quantity)} {x.unit}</td>
                          <td className="mono" style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                            {d && (d.can_fix && canWrite ? (
                              <button onClick={() => openFix(d)} title="Ubah hitungan tanggal ini (alasan wajib)"
                                      style={{ background: "none", border: "none", padding: 0, font: "inherit", cursor: "pointer",
                                               fontWeight: 800, color: d.fix ? "var(--action)" : halfOrZero ? "var(--hazard-dark)" : "var(--ink)" }}>
                                {dayText(d.value)} {d.unit} <Pencil size={12} className="no-print" style={{ verticalAlign: "-1px" }} />
                              </button>
                            ) : (
                              <b style={{ color: d.fix ? "var(--action)" : halfOrZero ? "var(--hazard-dark)" : undefined }}>{dayText(d.value)} {d.unit}</b>
                            ))}
                            {d && Number(d.recorded) !== Number(x.quantity) && (
                              <div style={{ ...small, fontSize: 11.5 }}>dari {qtyText(d.recorded)} {x.unit} hari itu</div>
                            )}
                            {d?.fix && <div style={{ ...small, fontSize: 11.5, whiteSpace: "normal", maxWidth: 200, marginLeft: "auto" }}>
                              diubah {d.fix.by || "HR"} (aturan {dayText(d.rule)}): {d.fix.reason}</div>}
                          </td>
                          <td style={small}>{x.entered_by}{x.source === "hr" ? " (HR)" : " (HP)"}</td>
                          <td className="no-print">{x.can_delete && canWrite &&
                            <button className="btn-ghost" style={{ padding: "4px 10px", fontSize: 12.5 }} onClick={() => remove(x)}>Hapus</button>}</td>
                        </tr>
                        {d && fixing === key && (
                          <tr className="no-print"><td colSpan={8} style={{ background: "var(--paper)" }}>
                            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
                              <label style={{ fontSize: 13 }}><div className="label">{label(d.code)} {periodText(d.date, d.date)}: {qtyText(d.recorded)} {x.unit}</div>
                                <select className="input" value={fixValue} onChange={(e) => setFixValue(e.target.value)} style={{ width: 220 }}>
                                  <option value="">Ikuti aturan ({dayText(d.rule)} {d.unit})</option>
                                  <option value="1">1 {d.unit}</option>
                                  <option value="0.5">½ {d.unit}</option>
                                  <option value="0">0 (tidak dihitung)</option>
                                </select></label>
                              <label style={{ fontSize: 13, flex: 1, minWidth: 220 }}><div className="label">Alasan</div>
                                <input className="input" value={fixReason} maxLength={200} placeholder="mis. hari pertama, disetujui Pak Anthony"
                                       onChange={(e) => setFixReason(e.target.value)} disabled={fixValue === "" || Number(fixValue) === Number(d.rule)} /></label>
                              <button className="btn-rust" disabled={busy} onClick={() => saveFix(d)}>Simpan</button>
                              <button className="btn-ghost" onClick={() => setFixing(null)}>Batal</button>
                            </div>
                            <div style={{ ...small, marginTop: 6 }}>Alasan wajib bila beda dengan aturan; tercatat di log. «Ikuti aturan» menghapus ubahan HR.</div>
                          </td></tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {canWrite && !staff && <ProductionMove key={`${person.id}-${month}`} person={person} month={month}         /* G48b */
                                                 onDone={after} onError={(m) => { setDone(null); setError(m); }} />}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12, marginTop: 14 }}>
            {person.summary.map((s) => (
              <div key={s.code} style={{ background: "var(--paper)", borderRadius: 12, padding: 12 }}>
                <div style={{ fontSize: 11.5, fontWeight: 800, color: "var(--steel)", textTransform: "uppercase" }}>{s.label}</div>
                {s.calendar && <div style={{ fontSize: 12, color: "var(--action)", fontWeight: 700 }}>{periodText(spanOf(s, data.period).start, spanOf(s, data.period).end)}</div>}
                {s.source === "bagi_hasil" ? (                                                   /* G43-2b */
                  <div className="mono" style={{ fontSize: 13, marginTop: 3, lineHeight: 1.5 }}>
                    <b>{qtyText(s.quantity)} trip</b>
                    {s.fares_amount !== undefined && <>
                      <br />ongkos {rupiah(s.fares_amount)} − solar {qtyText(s.fuel_liters ?? 0)} L {rupiah(s.fuel_amount ?? 0)}
                      <br />= kotor {rupiah(s.net_amount ?? 0)} × {qtyText(s.share ?? 0)}%
                    </>}
                    {s.fares_amount === undefined && <> · solar {qtyText(s.fuel_liters ?? 0)} L · bagian {qtyText(s.share ?? 0)}%</>}
                    {!!s.unpriced && <div style={{ color: "var(--danger)" }}>{s.unpriced} trip tanpa ongkos (rute tidak ada di tanggal itu)</div>}
                  </div>
                ) : (
                <div className="mono" style={{ fontSize: 13, marginTop: 3 }}>
                  {s.source === "hari_kerja"
                    ? <><b>{qtyText(s.quantity)} {s.unit}</b> kerja (dari {s.from.join(", ")}{s.twice ? `; ${s.twice} ${s.unit} dihitung 2×` : ""})</>
                    : s.entry_unit !== s.unit
                      ? <>{qtyText(s.recorded)} {s.entry_unit} → <b>{dayText(s.quantity)} {s.unit}</b></>
                      : <b>{qtyText(s.quantity)} {s.unit}</b>}
                  {s.rate !== undefined && <> × {rupiah(s.rate)}{s.own_rate ? " (tarif sendiri)" : ""}</>}
                </div>
                )}
                {s.amount !== undefined && <div className="display mono" style={{ fontSize: 20 }}>{rupiah(s.amount)}</div>}
              </div>
            ))}
            {person.total_amount !== undefined && (
              <div style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 12, padding: 12 }}>
                <div style={{ fontSize: 11.5, fontWeight: 800, textTransform: "uppercase" }}>
                  {data.period.run ? `Masuk ${data.period.run.name}` : "Total dari catatan"}</div>
                <div className="mono" style={{ fontSize: 13, marginTop: 3 }}>
                  {rupiah(person.total_amount)}
                  {person.payroll?.loan_deduction && Number(person.payroll.loan_deduction) > 0 && <> − kasbon {rupiah(person.payroll.loan_deduction)}</>}
                </div>
                {person.payroll?.net_amount !== undefined
                  ? <div className="display mono" style={{ fontSize: 20 }}>{rupiah(person.payroll.net_amount)}</div>
                  : <div style={{ fontSize: 12.5 }}>Payroll periode ini belum dibuat.</div>}
                {person.payroll && <div style={{ fontSize: 11.5 }}>gaji bersih di payroll (semua baris slip)</div>}
              </div>
            )}
          </div>
          <div style={{ ...small, marginTop: 10 }}>
            Angka di sini sama dengan payroll dan slip. <span style={{ color: "var(--hazard-dark)", fontWeight: 700 }}>Oranye</span> = kurang dari
            hitungan penuh menurut aturan; <span style={{ color: "var(--action)", fontWeight: 700 }}>biru</span> = diubah dengan alasan.
            {canWrite && " Klik angka «Dihitung» untuk mengubah satu tanggal (alasan wajib)."}
          </div>
          {person.summary.filter((s) => s.source === "bagi_hasil").map((s) => (                   /* G43-2b */
            <FuelPanel key={`fuel-${s.code}`} s={s} fills={(person.fuel ?? []).filter((f) => f.code === s.code)}
                       employee={person.id} period={spanOf(s, data.period)} canWrite={canWrite} tools={toolsFor(s.code)}
                       onDone={after} onError={(m) => { setDone(null); setError(m); }} />
          ))}
          {person.summary.filter((s) => s.source === "hari_kerja").map((s) => (
            <WorkdayPanel key={`days-${s.code}`} s={s} days={person.days.filter((d) => d.code === s.code)}
                          employee={person.id} period={spanOf(s, data.period)} canWrite={canWrite}
                          onDone={after} onError={(m) => { setDone(null); setError(m); }} />
          ))}
          <SignatureRow boxes={data.signatures ?? []} />                                          {/* G43-3b */}
        </>
      )}
    </div>
  );
}
