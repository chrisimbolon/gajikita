"use client";
// =============================================================================
// DayResolveBox — "Apa yang terjadi hari ini?" (G28-2, 8 Des 2026), inside the DayPanel.
// HR picks what happened in plain words; the box shows "Akibatnya" (the day's rupiah before → after, lembur,
// uang makan, sisa cuti) from a dry run of the very save (G28-1), and only then "Simpan". The old buttons
// (Setujui / Tolak / Ubah jam / Batalkan keputusan) stay under "Lanjutan" in the DayPanel for one release.
// =============================================================================
import { minutesText } from "@/lib/api/attendance";
import { Choice, DayEffect, LeaveKind, LeaveLength, Mc, ResolveAnswer, ResolveBody, ResolveDay, dayResolveApi,
         signedRupiah } from "@/lib/api/dayResolve";
import { readErrors } from "@/lib/api/hr";
import { ArrowRight, Check, Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/context/AuthContext";
import { isStaff } from "@/lib/staff";                                                        // G38-2

const LEMBUR_CHOICES: Choice[] = ["rule", "times", "forgive"];
/** "Izin tanpa upah (UL)" -> "izin tanpa upah (UL)": inside a sentence, with the UL still in capitals. */
const inSentence = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
const spin = { animation: "spin 1s linear infinite" };

function reasonPlaceholder(c: Choice | ""): string {
  switch (c) {
    case "times": return "mis. lupa finger pulang, dicek mandor";
    case "forgive": return "mis. belanja alat genset, disuruh atasan";
    case "away": return "mis. belanja alat TMS, antar dokumen ke BP Kawasan";
    case "leave": return "mis. sakit, antar orang tua";
    case "wrong_tap": return "mis. titip absen, bukan orangnya";
    default: return "opsional";
  }
}

interface Props {
  unknown?: boolean;                                            // G55: this day's machine file isn't in yet
  employeeId: string;
  date: string;
  onSaved: (dayId: string | null) => void;
}

export default function DayResolveBox({ employeeId, date, unknown, onSaved }: Props) {
  const staff = isStaff(useAuth().orgRole);                    // G38-2: Staf HR decides with days and minutes, no rupiah
  const [data, setData] = useState<(ResolveDay & { effect: DayEffect }) | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [choice, setChoice] = useState<Choice | "">("");
  const [reason, setReason] = useState("");
  const [clockIn, setClockIn] = useState("");
  const [clockOut, setClockOut] = useState("");
  const [leaveKind, setLeaveKind] = useState<LeaveKind | "">("");
  const [leaveLength, setLeaveLength] = useState<LeaveLength>("full");
  const [mc, setMc] = useState<Mc>("");
  const [payOt, setPayOt] = useState(true);
  const [preview, setPreview] = useState<ResolveAnswer | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);          // no dry run until HR changes something
  const seq = useRef(0);

  const fill = (d: ResolveDay & { effect: DayEffect }) => {
    setData(d);
    const c = d.current.choice;
    const own = c && c !== "period" && c !== "pending" ? (c as Choice) : "";
    setChoice(own);
    setReason(own ? d.facts.reason.replace(/^½ hari: /, "") : "");
    setClockIn(d.facts.hr_in ?? d.facts.in ?? "");
    setClockOut(d.facts.hr_out ?? d.facts.out ?? "");
    setLeaveKind(d.current.leave_kind || "");
    setLeaveLength(d.current.leave_length === "half" ? "half" : "full");
    setMc(d.current.mc || "");
    setPayOt(true);
    setPreview(null);
    setPreviewError(null);
    setTouched(false);
  };

  const load = () => {
    setLoadError(null);
    dayResolveApi.get(employeeId, date).then(fill).catch((err) => setLoadError(readErrors(err).summary));
  };
  useEffect(load, [employeeId, date]);                     // eslint-disable-line react-hooks/exhaustive-deps

  // G28-4c: a ½ day of cuti / izin keeps its lembur too
  const lemburChoice = !!choice && (LEMBUR_CHOICES.includes(choice)
    || (choice === "leave" && leaveLength === "half" && !!leaveKind && leaveKind !== "sick"));
  // what the form says right now, or null while something required is missing
  const body: ResolveBody | null = (() => {
    if (!data || !choice) return null;
    if (choice !== "rule" && reason.trim().length < 2) return null;        // G28-4b: "UL" is a reason
    if (choice === "times" && !clockIn && !clockOut) return null;
    if (choice === "leave" && (!leaveKind || (leaveKind === "sick" && !mc))) return null;
    return {
      employee: employeeId, date, choice, reason: reason.trim(),
      clock_in: choice === "times" ? clockIn || null : null, clock_out: choice === "times" ? clockOut || null : null,
      overtime: lemburChoice && !payOt ? 0 : null,
      leave_kind: choice === "leave" ? leaveKind : "", leave_length: leaveKind === "sick" ? "full" : leaveLength,
      mc: choice === "leave" && leaveKind === "sick" ? mc : "",
    };
  })();
  const key = body ? JSON.stringify(body) : "";

  // "Akibatnya": a dry run of the very save, a moment after HR stops typing
  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    setSaved(null);
    if (!body || !touched) return;
    const mine = ++seq.current;
    setPreviewing(true);
    const t = setTimeout(() => {
      dayResolveApi.send({ ...body, dry_run: true })
        .then((a) => { if (seq.current === mine) setPreview(a); })
        .catch((err) => { if (seq.current === mine) setPreviewError(readErrors(err).summary); })
        .finally(() => { if (seq.current === mine) setPreviewing(false); });
    }, 400);
    return () => clearTimeout(t);
  }, [key, touched]);                                                // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    if (!body || !preview) return;
    setSaving(true);
    setPreviewError(null);
    try {
      const a = await dayResolveApi.send({ ...body, dry_run: false });
      const msg = staff ? `Tersimpan: ${a.after.status_label}` : `Tersimpan: ${a.after.status_label} · ${signedRupiah(a.after.rupiah)}`;
      onSaved(a.day.day_id);
      const fresh = await dayResolveApi.get(employeeId, date);
      fill(fresh);
      setSaved(msg);
    } catch (err) {
      setPreviewError(readErrors(err).summary);
    } finally {
      setSaving(false);
    }
  };

  function touch<T>(set: (v: T) => void, v: T) { setTouched(true); set(v); }

  if (loadError) return <div style={{ color: "var(--danger)", fontSize: 13.5 }}>{loadError}</div>;
  if (!data) return <Loader2 size={18} style={spin} />;

  const f = data.facts;
  const currentLabel = data.choices.find((c) => c.key === data.current.choice)?.label;
  const eligible = data.employee.overtime_eligible;
  const showLembur = lemburChoice && (choice === "times" || f.overtime_proposed > 0);

  return (
    <div>
      <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 2 }}>Apa yang terjadi hari ini?</div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginBottom: 10 }}>
        {/* G55: the machine file isn't in yet: no "Tidak hadir", no rupiah, for a day nobody knows */}
        Sekarang: <b>{currentLabel ?? "Belum diputuskan"}</b> · {unknown ? "Belum ada data dari mesin finger" : data.effect.status_label}
        {!staff && !unknown && <>{" · "}
        <b style={{ color: Number(data.effect.rupiah) < 0 ? "var(--danger)" : "inherit", whiteSpace: "nowrap" }}>{signedRupiah(data.effect.rupiah)}</b></>}
      </div>

      {data.blocked ? (
        <div style={{ background: "var(--paper)", borderRadius: 6, padding: "10px 12px", fontSize: 13.5 }}>{data.blocked}</div>
      ) : (
        <>
          <div role="radiogroup" style={{ display: "grid", gap: 4 }}>
            {data.choices.map((c) => (
              <label key={c.key} title={c.why ?? undefined}
                     style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13.5, padding: "6px 8px", borderRadius: 6,
                              cursor: c.ok ? "pointer" : "not-allowed", opacity: c.ok ? 1 : 0.5,
                              background: choice === c.key ? "var(--paper)" : "transparent" }}>
                <input type="radio" name={`resolve-${employeeId}-${date}`} checked={choice === c.key} disabled={!c.ok}
                       onChange={() => touch(setChoice, c.key)} style={{ marginTop: 3 }} />
                <span>
                  {c.label}
                  {!c.ok && c.why && <span style={{ display: "block", fontSize: 12, color: "var(--steel)" }}>{c.why}</span>}
                </span>
              </label>
            ))}
          </div>

          {choice === "times" && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 10 }}>
              <div><label className="label">Jam masuk</label>
                <input className="input" type="time" value={clockIn} onChange={(e) => touch(setClockIn, e.target.value)} /></div>
              <div><label className="label">Jam pulang</label>
                <input className="input" type="time" value={clockOut} onChange={(e) => touch(setClockOut, e.target.value)} /></div>
              <div style={{ gridColumn: "1 / -1", fontSize: 12, color: "var(--steel)" }}>
                Pulang lebih awal dari masuk = besok pagi (lembur malam).
              </div>
            </div>
          )}

          {choice === "leave" && (
            <div style={{ marginTop: 10, display: "grid", gap: 8 }}>
              <div>
                <label className="label">Jenis</label>
                <select className="input" value={leaveKind}
                        onChange={(e) => { touch(setLeaveKind, e.target.value as LeaveKind | ""); touch(setMc, ""); }}>
                  <option value="">Pilih…</option>
                  {data.leave_kinds.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
                </select>
              </div>
              {leaveKind && leaveKind !== "sick" && (
                <div style={{ display: "flex", gap: 6 }}>
                  {(["full", "half"] as LeaveLength[]).map((l) => (
                    <button key={l} type="button" className={leaveLength === l ? "btn-rust" : "btn-ghost"}
                            onClick={() => touch(setLeaveLength, l)} style={{ padding: "6px 12px", fontSize: 13 }}>
                      {l === "full" ? "1 hari" : "½ hari"}{leaveKind === "unpaid" ? " UL" : ""}{/* G33-2 */}
                    </button>
                  ))}
                </div>
              )}
              {leaveKind === "sick" && (
                <div style={{ display: "grid", gap: 4, fontSize: 13.5 }}>
                  <span style={{ fontWeight: 600 }}>Ada surat dokter?</span>
                  <label style={{ display: "flex", gap: 8 }}>
                    <input type="radio" checked={mc === "ok"} onChange={() => touch(setMc, "ok")} /> Ada — dibayar
                  </label>
                  <label style={{ display: "flex", gap: 8 }}>
                    <input type="radio" checked={mc === "none"} onChange={() => touch(setMc, "none")} /> Tidak ada — tidak dibayar
                  </label>
                </div>
              )}
              {data.has_taps && leaveLength === "full" && leaveKind && (
                <div style={{ fontSize: 12, color: "var(--steel)" }}>Tap hari ini diabaikan: hari ini dihitung sebagai {
                  inSentence(data.leave_kinds.find((k) => k.key === leaveKind)?.label ?? "")}.</div>
              )}
            </div>
          )}

          {showLembur && (
            <div style={{ marginTop: 10, fontSize: 13.5 }}>
              {eligible ? (
                <>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>
                    Lembur {choice === "times" ? "dari jam yang diisi" : `dari tap ${minutesText(f.overtime_proposed)}`}
                  </div>
                  <div style={{ display: "flex", gap: 14 }}>
                    <label style={{ display: "flex", gap: 6 }}>
                      <input type="radio" checked={payOt} onChange={() => touch(setPayOt, true)} /> Bayar
                    </label>
                    <label style={{ display: "flex", gap: 6 }}>
                      <input type="radio" checked={!payOt} onChange={() => touch(setPayOt, false)} /> Tidak dibayar
                    </label>
                  </div>
                  {f.overtime_cap != null && !f.rest_day && (
                    <div style={{ fontSize: 12, color: "var(--steel)" }}>Paling banyak {minutesText(f.overtime_cap)} per hari kerja (Pengaturan payroll).</div>
                  )}
                </>
              ) : preview ? null : (                       /* G28-2b: Akibatnya says it once */
                <div style={{ color: "var(--steel)" }}>
                  {data.employee.full_name} tidak berhak upah lembur{f.overtime_proposed > 0 ? `: lembur ${minutesText(f.overtime_proposed)} dari tap tidak dibayar` : ""}.
                  Ubah di Karyawan → Berhak Upah Lembur kalau memang berhak.
                </div>
              )}
            </div>
          )}

          {choice && (
            <div style={{ marginTop: 10 }}>
              <label className="label">Alasan{choice === "rule" ? " (opsional)" : " (wajib)"}</label>
              <input className="input" value={reason} onChange={(e) => touch(setReason, e.target.value)} placeholder={reasonPlaceholder(choice)} />
            </div>
          )}

          {/* Akibatnya */}
          {(previewing || preview || previewError) && (
            <div style={{ marginTop: 12, background: previewError ? "var(--hazard-light)" : "var(--paper)", borderRadius: 6,
                          padding: "10px 12px", fontSize: 13.5 }}>
              {previewError ? previewError : preview ? (
                <>
                  <div style={{ fontWeight: 700, marginBottom: 4 }}>Akibatnya</div>
                  {staff ? (                                                          /* G38-2 */
                    <div>{preview.before.status_label} <ArrowRight size={14} style={{ verticalAlign: "-2px" }} /> <b>{preview.after.status_label}</b></div>
                  ) : (
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <span>{signedRupiah(preview.before.rupiah)}</span>
                    <ArrowRight size={14} />
                    <b style={{ color: Number(preview.after.rupiah) < 0 ? "var(--danger)" : "inherit" }}>{signedRupiah(preview.after.rupiah)}</b>
                    {Number(preview.delta) !== 0 && (
                      <span style={{ color: "var(--steel)" }}>(selisih {signedRupiah(preview.delta)})</span>
                    )}
                  </div>
                  )}
                  {preview.consequences.length > 0 && (
                    <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                      {preview.consequences.map((c) => <li key={c}>{c}</li>)}
                    </ul>
                  )}
                </>
              ) : <><Loader2 size={14} style={spin} /> Menghitung…</>}
            </div>
          )}

          {choice && (
            <button className="btn-rust" onClick={save} disabled={!preview || previewing || saving}
                    style={{ width: "100%", justifyContent: "center", marginTop: 10 }}>
              {saving ? <Loader2 size={15} style={spin} /> : <Check size={15} />} Simpan
            </button>
          )}
          {saved && <div style={{ color: "var(--ok, #2e7d32)", fontSize: 13.5, marginTop: 8 }}>{saved}</div>}
        </>
      )}
    </div>
  );
}
