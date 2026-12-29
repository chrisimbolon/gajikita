"use client";
// =============================================================================
// === frontend/components/MealBox.tsx ===
// G46b (29 Des 2026): «Uang makan» of one person on one day: Sesuai aturan perusahaan / Tidak ada uang makan / Ditentukan
// HR, and «Terapkan juga ke…» for the crew of that night. The same box in Ringkasan (HR) and in the day panel of Absensi
// and Perlu Tinjau (also Staf HR: counts only; the server sends them no rupiah). It shows what the slip becomes from a
// dry run of the very save (backend attendance/meal_choice.py), and only then «Simpan».
//   summary   the day as the page already knows it: the box then asks the server only when HR opens it
//   onSaved   after a save: the page reloads its numbers
// Give it a key of person + date, so a half-filled form never moves to another day.
// =============================================================================
import { useAreaLevel } from "@/components/StaffReadOnly";
import { readErrors } from "@/lib/api/hr";
import { MealAnswer, MealChoice, MealDay, MealMode, MealPerson, MealSaved, mealsApi } from "@/lib/api/meals";
import { dateTimeWIB, dmy, rupiah } from "@/lib/format";
import { AlertTriangle, ArrowLeft, Check, Loader2, Minus, Plus, Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export type MealSummary = Pick<MealPerson, "ruled" | "count" | "out" | "waiting"> & { choice: MealChoice | null; locked: boolean };

const AMBER = "#6A4400", LINE = "rgba(1,61,90,0.15)";
const spin = { animation: "spin 1s linear infinite" } as const;
const small = { padding: "7px 13px", fontSize: 13 } as const;
const HINT: Record<MealMode, string> = { rule: "", none: "Siapa yang sudah menanggung?", set: "Berapa kali?" };

export default function MealBox({ employeeId, date, summary, stamp, onSaved }: {
  employeeId: string; date: string; summary?: MealSummary; stamp?: string; onSaved: (done: MealSaved) => void;
}) {
  const level = useAreaLevel("tinjau");                      // Akses pengguna: Perlu Tinjau. The server checks it again
  const [day, setDay] = useState<MealDay | null>(null);
  const [view, setView] = useState<"show" | "edit" | "team">("show");
  const [mode, setMode] = useState<MealMode>("rule");
  const [count, setCount] = useState(1);
  const [paidBy, setPaidBy] = useState("");
  const [note, setNote] = useState("");
  const [team, setTeam] = useState<string[]>([]);
  const [preview, setPreview] = useState<MealSaved | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const seq = useRef(0);
  const known = !!summary;

  // without a summary (the day panel) the box reads the day itself, and again when the day changed (stamp)
  useEffect(() => {
    if (known || level === "none") return;
    let live = true;
    mealsApi.day(employeeId, date).then((d) => { if (live) setDay(d); }).catch(() => undefined);   // no box, the panel works
    return () => { live = false; };
  }, [employeeId, date, stamp, known, level]);

  const me = day?.person;
  const choice = summary ? summary.choice : me?.choice ?? null;
  const ruled = summary?.ruled ?? me?.ruled ?? 0, now = summary?.count ?? me?.count ?? 0;
  const out = summary?.out ?? me?.out, waiting = summary?.waiting ?? me?.waiting ?? false;
  const blocked = summary?.locked ? "Payroll-nya sudah dikunci." : me?.blocked ?? "";

  // what the form says, or null while something is missing (the server asks for the same)
  const needsNote = mode === "set" || (mode === "none" && paidBy === "other");
  const ready = mode === "rule" || ((mode === "set" || !!paidBy) && (!needsNote || !!note.trim()));
  const same = mode === (choice?.mode ?? "rule") && (mode === "rule" || (note.trim() === (choice?.note ?? "")
    && (mode === "set" ? count === choice?.count : paidBy === choice?.paid_by)));
  const answer: MealAnswer = { mode, count: mode === "set" ? count : null, paid_by: mode === "none" ? paidBy : "", note: mode === "rule" ? "" : note.trim() };
  const key = view === "edit" && ready && !same ? JSON.stringify(answer) : "";
  useEffect(() => {
    setPreview(null);
    const mine = ++seq.current;
    if (!key) return;
    const t = setTimeout(() => {
      mealsApi.save(date, [employeeId], JSON.parse(key), true)
        .then((p) => { if (seq.current === mine) { setPreview(p); setError(null); } })
        .catch((e) => { if (seq.current === mine) setError(readErrors(e).summary); });
    }, 350);
    return () => clearTimeout(t);
  }, [key, date, employeeId]);

  if (level === "none" || (!summary && !me)) return null;
  if (me && !summary && !me.present && !choice) return null;                    // nobody came: nothing to decide

  const open = async () => {
    setBusy(true); setError(null); setSaid(null);
    try {
      const d = await mealsApi.day(employeeId, date);                           // always fresh: somebody else may have answered
      const c = d.person.choice;
      setDay(d); setMode(c?.mode ?? "rule"); setCount(c?.count || Math.max(1, d.person.ruled)); setPaidBy(c?.paid_by ?? "");
      setNote(c?.note ?? ""); setTeam([]);
      if (d.person.blocked) setError(d.person.blocked); else setView("edit");
    } catch (e) { setError(readErrors(e).summary); }
    finally { setBusy(false); }
  };
  const save = async (what: MealAnswer, people: string[]) => {
    setBusy(true); setError(null);
    try {
      const done = await mealsApi.save(date, people, what);
      setView("show"); setSaid(done.message);
      if (!known) setDay(await mealsApi.day(employeeId, date));
      if (done.changed) onSaved(done);
    } catch (e) { setError(readErrors(e).summary); }
    finally { setBusy(false); }
  };

  const box = { border: "1.5px solid #E9C98C", background: "#FFFBF3", borderRadius: 14, padding: "12px 14px" } as const;
  const title = (right: React.ReactNode) => (
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 10, color: AMBER, fontWeight: 800, fontSize: 14.5 }}>
      <span>Uang makan</span>{right}</div>
  );
  const errorLine = error && <div role="alert" style={{ color: "var(--danger)", fontWeight: 700, fontSize: 13, marginTop: 8 }}>{error}</div>;

  if (view === "show" || !day) {
    return (
      <div style={box} data-mealbox>
        {title(<span style={{ fontSize: 16 }}>{now}×</span>)}
        {choice ? (
          <div style={{ fontSize: 13, color: "var(--ink-soft)", marginTop: 4, lineHeight: 1.5 }}>
            <span className="pill" style={{ background: "#E7F1FB", color: "#0B4A7A", fontWeight: 700 }}>Keputusan HR</span> aturan: {ruled}×
            <div style={{ marginTop: 4 }}>
              {choice.paid_by_label && <>Ditanggung: {choice.paid_by_label}. </>}{choice.note && <>«{choice.note}»</>}
              {(choice.by || choice.at) && <div style={{ fontSize: 12, color: "var(--steel)" }}>{[choice.by && `oleh ${choice.by}`, choice.at && dateTimeWIB(choice.at)].filter(Boolean).join(", ")}</div>}
            </div>
          </div>
        ) : (
          <div style={{ fontSize: 13, color: "var(--steel)", marginTop: 3 }}>
            {waiting ? "Menunggu lembur hari ini disetujui." : `Sesuai aturan perusahaan${out ? `: pulang ${out}` : ""}.`}</div>
        )}
        {blocked ? <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 6 }}>{blocked}</div> : level === "edit" && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
            <button type="button" className="btn-ghost" disabled={busy} onClick={open} style={small}>
              {busy && <Loader2 size={13} style={spin} />} {choice ? "Ubah" : "Ubah uang makan"}</button>
            {choice && <button type="button" className="btn-ghost" disabled={busy} style={small}
                               onClick={() => save({ mode: "rule", count: null, paid_by: "", note: "" }, [employeeId])}>Kembali ke aturan</button>}
          </div>
        )}
        {said && <div role="status" style={{ color: "var(--workshop)", fontWeight: 700, fontSize: 13, marginTop: 8 }}>{said}</div>}
        {errorLine}
      </div>
    );
  }

  const label = (m: MealMode) => day.modes.find((x) => x.key === m)?.label ?? m;
  const result = (p: MealPerson) => (mode === "rule" ? p.ruled : mode === "none" ? 0 : count);

  if (view === "team") {
    // whom it can be about: no meal -> who gets one (or waits for it); the rule -> who has an answer; a number -> who came
    const rows = day.team.filter((p) => (mode === "none" ? p.count > 0 || p.ruled > 0 || p.waiting : mode === "rule" ? !!p.choice : p.present));
    const free = rows.filter((p) => !p.blocked && (mode === "rule" || !p.choice)).map((p) => p.employee);
    const all = free.length > 0 && free.every((id) => team.includes(id));
    const line = (p: MealPerson, fixed: boolean) => {
      const on = fixed || team.includes(p.employee);
      return (
        <label key={p.employee} style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 0", borderTop: `1px solid ${LINE}`, fontSize: 13.5,
                                         cursor: fixed || p.blocked ? "default" : "pointer", opacity: p.blocked ? 0.6 : 1 }}>
          <input type="checkbox" checked={on} disabled={fixed || !!p.blocked || busy}
                 onChange={() => setTeam(on ? team.filter((x) => x !== p.employee) : [...team, p.employee])} />
          <span style={{ flex: 1, minWidth: 0 }}>
            <b>{p.name}</b>
            <span style={{ display: "block", fontSize: 12, color: "var(--steel)" }}>
              {p.blocked || [fixed && "orang ini", p.out ? `pulang ${p.out}` : "tanpa tap pulang", p.waiting && "menunggu lembur disetujui",
                             p.choice && `sudah diputuskan HR: ${p.count}×`].filter(Boolean).join(" · ")}</span>
          </span>
          <span style={{ whiteSpace: "nowrap", color: "var(--steel)" }}>{p.count}×{on && <b style={{ color: result(p) < p.count ? "#8A1A11" : AMBER }}> → {result(p)}×</b>}</span>
        </label>
      );
    };
    return (
      <div style={box} data-mealbox>
        {title(<span style={{ fontSize: 12.5, fontWeight: 600 }}>{dmy(date)}</span>)}
        <div style={{ fontSize: 13, margin: "4px 0 8px" }}>
          <b>{label(mode)}{mode === "set" ? ` · ${count}×` : mode === "none" ? ` · ${day.payers.find((p) => p.key === paidBy)?.label}` : ""}</b>
          {note.trim() && mode !== "rule" ? ` · «${note.trim()}»` : ""}</div>
        {line(day.person, true)}
        <div style={{ maxHeight: 340, overflowY: "auto" }}>{rows.map((p) => line(p, false))}</div>
        {rows.length === 0 && <div style={{ fontSize: 13, color: "var(--steel)", padding: "8px 0", borderTop: `1px solid ${LINE}` }}>
          Tidak ada orang lain {mode === "none" ? "yang dapat uang makan" : mode === "rule" ? "dengan keputusan HR" : "yang hadir"} hari itu.</div>}
        {rows.some((p) => p.choice) && mode !== "rule" && <div style={{ fontSize: 12, color: "var(--steel)", padding: "6px 0" }}>
          «Pilih semua» melewati yang sudah diputuskan HR. Centang sendiri bila mau diganti.</div>}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
          <button type="button" className="btn-rust" disabled={busy} style={small} onClick={() => save(answer, [employeeId, ...team])}>
            {busy ? <Loader2 size={13} style={spin} /> : <Check size={13} />} Simpan untuk {team.length + 1} orang</button>
          {free.length > 0 && <button type="button" className="btn-ghost" disabled={busy} style={small} onClick={() => setTeam(all ? [] : Array.from(new Set([...team, ...free])))}>
            {all ? "Kosongkan" : "Pilih semua"}</button>}
          <button type="button" className="btn-ghost" disabled={busy} style={small} onClick={() => { setView("edit"); setError(null); }}><ArrowLeft size={13} /> Kembali</button>
        </div>
        {errorLine}
      </div>
    );
  }

  const slip = preview?.people[0]?.slip;
  const net = slip?.net_before !== undefined && slip?.net_after !== undefined ? Number(slip.net_after) - Number(slip.net_before) : null;
  return (
    <div style={box} data-mealbox>
      {title(<span style={{ fontSize: 12.5, fontWeight: 600 }}>Aturan: {day.person.ruled}×{day.person.waiting ? " (menunggu lembur)" : ""}</span>)}
      <div role="radiogroup" aria-label="Uang makan">
        {day.modes.map((m) => {
          const on = mode === m.key, off = m.key === "set" && !day.person.present;
          return (
            <div key={m.key} style={{ border: on ? "2px solid var(--midnight)" : `1px solid ${LINE}`, background: on ? "#F2F7FB" : "#fff", borderRadius: 10,
                                      padding: on ? "8px 10px" : "9px 11px", marginTop: 8, opacity: off ? 0.55 : 1 }}>
              <label style={{ display: "flex", gap: 9, alignItems: "flex-start", fontSize: 13.5, cursor: off ? "default" : "pointer" }}>
                <input type="radio" name={`meal-${employeeId}-${date}`} checked={on} disabled={off || busy} style={{ marginTop: 3 }}
                       onChange={() => { setMode(m.key); setError(null); }} />
                <span><b>{m.label}</b>
                  <span style={{ display: "block", fontSize: 12.5, color: "var(--steel)" }}>
                    {m.key === "rule" ? `${day.person.ruled}×${day.person.out ? ` (pulang ${day.person.out})` : ""}` : off ? "Tidak masuk hari itu." : `${m.key === "none" ? "0×. " : ""}${HINT[m.key]}`}</span></span>
              </label>
              {on && m.key === "none" && (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, margin: "7px 0 2px 24px" }}>
                  {day.payers.map((p) => (
                    <button key={p.key} type="button" aria-pressed={paidBy === p.key} disabled={busy} onClick={() => setPaidBy(p.key)}
                            style={{ border: `1px solid ${paidBy === p.key ? "var(--midnight)" : "#C9D7E1"}`, background: paidBy === p.key ? "var(--midnight)" : "#fff",
                                     color: paidBy === p.key ? "#fff" : "var(--midnight)", borderRadius: 999, padding: "5px 12px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>{p.label}</button>
                  ))}
                </div>
              )}
              {on && m.key === "set" && (
                <div style={{ display: "inline-flex", alignItems: "center", gap: 4, margin: "7px 0 2px 24px" }}>
                  <button type="button" className="btn-ghost" aria-label="Kurangi" disabled={busy || count <= 1} onClick={() => setCount(count - 1)} style={{ padding: "6px 11px" }}><Minus size={14} /></button>
                  <b aria-live="polite" style={{ minWidth: 44, textAlign: "center", fontSize: 16 }}>{count}×</b>
                  <button type="button" className="btn-ghost" aria-label="Tambah" disabled={busy || count >= day.max} onClick={() => setCount(count + 1)} style={{ padding: "6px 11px" }}><Plus size={14} /></button>
                </div>
              )}
            </div>
          );
        })}
      </div>
      {mode !== "rule" && (
        <label style={{ display: "block", fontSize: 12.5, fontWeight: 700, marginTop: 10 }}>
          Catatan <span style={{ fontWeight: 400, color: "var(--steel)" }}>({needsNote ? "wajib" : "boleh kosong"})</span>
          <input className="input" value={note} maxLength={200} disabled={busy} onChange={(e) => setNote(e.target.value)}
                 placeholder={mode === "none" ? "mis. nasi kotak dari Pak SPV" : "mis. customer beli satu kali"} style={{ marginTop: 4, fontSize: 13.5 }} />
        </label>
      )}
      {key && !error && (
        <div style={{ background: "#EAF2F8", color: "#123E78", borderRadius: 9, padding: "8px 11px", fontSize: 13, marginTop: 10 }}>
          {!preview ? <><Loader2 size={13} style={{ ...spin, verticalAlign: "-2px" }} /> Menghitung…</>
            : !slip ? `Hari ini ${now}× → ${preview.people[0]?.after ?? now}×. Belum ada payroll untuk periode ini.`
            : slip.fixed_total ? <span style={{ color: "var(--hazard-dark)" }}><AlertTriangle size={13} style={{ verticalAlign: "-2px" }} /> Total uang makan orang ini diisi manual di {slip.run}.
                Total itu yang dibayar, sampai isian manualnya dikosongkan.</span>
            : <>{slip.run}: uang makan <b>{slip.meals_before}× → {slip.meals_after}×</b>{net !== null && <>, bersih <b>{net > 0 ? "+" : net < 0 ? "−" : ""} {rupiah(String(Math.abs(net)))}</b></>}</>}
        </div>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
        <button type="button" className="btn-rust" disabled={busy || !ready || same} style={small} onClick={() => save(answer, [employeeId])}>
          {busy ? <Loader2 size={13} style={spin} /> : <Check size={13} />} Simpan</button>
        <button type="button" className="btn-ghost" disabled={busy || !ready} style={small} onClick={() => { setTeam([]); setError(null); setView("team"); }}><Users size={13} /> Terapkan juga ke…</button>
        <button type="button" className="btn-ghost" disabled={busy} style={small} onClick={() => { setView("show"); setError(null); }}>Batal</button>
      </div>
      {errorLine}
    </div>
  );
}
