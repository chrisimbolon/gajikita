"use client";
// =============================================================================
// /absen/lembur — lembur on the phone (G25-1, 30 Nov 2026; G25-1b, Anthony's call 30 Nov evening).
//
//   Every worker:
//     "Rencana lembur dari atasan": his atasan's open rencana with "Ikut lembur" (= request + consent, UU No.
//     27/2026 Pasal 116 ayat 1 huruf a) / "Batal ikut" while the atasan hasn't decided, then "Disetujui" /
//     "Ditolak". A rencana changed after he said yes asks "Masih ikut?".
//     "Lembur saya": his SPLs (HR's, with Setuju / Tidak setuju; the atasan's "Catat dari log", which needs no answer).
//   An atasan (SPV) also gets "Tim saya":
//     "Rencana lembur" (today or later) -> who asked -> Setujui (Lab / Pompa) / Tolak -> "Kirim ke HR".
//     "Lembur tanpa pengajuan" (his crew, 7 days, overtime in the finger, no accepted SPL) with "Catat dari log".
//   Hours show as the payroll pays them (blok 15/45). No rupiah.
// =============================================================================
import { minutesText } from "@/lib/api/attendance";
import { periodText } from "@/lib/api/leave";
import {
  APPROVAL_TEXT, CONSENT_TEXT, CrewMember, MyOvertime, OrderBody, OvertimeHome, PayAs, PlanCard, TeamOrder, TeamPerson,
  TermsBody, Unmatched, teamOvertimeApi,
} from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { paidMinutes } from "@/lib/overtimeInput";
import { ArrowLeft, Check, ClipboardList, Hand, Loader2, Plus, Send, X } from "lucide-react";
import TeamVerify from "@/components/TeamVerify";                                         // G25-2
import TeamDL from "@/components/TeamDL";                                                 // G25-3
import MyDL from "@/components/MyDL";                                                     // G25-3b
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }
type Done = (h: OvertimeHome) => void;

const clock = (iso: string | null) =>
  iso ? new Date(iso).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta" }) : "--";
const span = (s: string, e: string) => periodText(s, e);
const planText = (o: { planned_start: string | null; planned_end: string | null }) =>
  o.planned_start ? `rencana ${o.planned_start}–${o.planned_end}` : "";
const spin = <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />;

const card: React.CSSProperties = { padding: 16, marginBottom: 14 };
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };
const row: React.CSSProperties = { padding: "12px 0", borderTop: "1px solid var(--line)" };
const two: React.CSSProperties = { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 };
const big: React.CSSProperties = { padding: "12px 0", justifyContent: "center", display: "flex", alignItems: "center", gap: 6 };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0, marginTop: 6 };

function PompaTag() {
  return <span style={{ background: "#EFE9F8", color: "#5B3F94", borderRadius: 999, padding: "1px 8px", fontSize: 12, fontWeight: 700 }}>
    Pompa: insentif</span>;
}

function Tag({ text, color }: { text: string; color: string }) {
  return <span style={{ color, fontWeight: 700, fontSize: 13, whiteSpace: "nowrap" }}>{text}</span>;
}

function Head({ o, from = true }: { o: TeamOrder | PlanCard | MyOvertime["order"]; from?: boolean }) {
  return (
    <div>
      <div style={{ fontWeight: 700, fontSize: 15 }}>{o.work}</div>
      <div style={{ fontSize: 13.5 }}>{span(o.start_date, o.end_date)}{planText(o) ? ` · ${planText(o)}` : ""}</div>
      <div style={small}>
        {o.kind === "plan" ? "Rencana" : "SPL"} {o.number}{from ? ` · dari ${o.issued_by}` : ""}{o.site ? ` · ${o.site.name}` : ""}
        {o.note ? ` · ${o.note}` : ""}
      </div>
    </div>
  );
}

// a person's status on an SPL or a rencana, as the worker and the SPV read it
function status(p: { approval: MyOvertime["approval"]; consent: MyOvertime["consent"]; consent_via: string }) {
  if (p.approval !== "approved") return APPROVAL_TEXT[p.approval];
  if (p.consent === "yes" && p.consent_via === "atasan") return { text: "Dicatat atasan", color: "#2E7D4F" };
  if (p.consent === "yes" && p.consent_via === "phone") return { text: "Ikut, disetujui", color: "#2E7D4F" };
  return CONSENT_TEXT[p.consent];
}

// ── Setuju / Tidak setuju (HR's SPL; or "Masih ikut?" after a rencana changed) ──
function Answer({ m, onDone, question }: { m: MyOvertime; onDone: Done; question?: string }) {
  const [saying, setSaying] = useState<"no" | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const answer = async (a: "yes" | "no") => {
    setBusy(true); setError(null);
    try { onDone(await teamOvertimeApi.answer(m.id, a, reason)); setSaying(null); }
    catch (err) { setError(errorMessage(err, "Jawaban gagal dikirim. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };
  return (
    <div style={{ marginTop: 10 }}>
      {question && <div style={{ fontSize: 13.5, fontWeight: 600, marginBottom: 6 }}>{question}</div>}
      {saying === null ? (
        <div style={two}>
          <button className="btn-ghost" disabled={busy} onClick={() => setSaying("no")} style={big}><X size={16} /> Tidak</button>
          <button className="btn-rust" disabled={busy} onClick={() => answer("yes")} style={big}>{busy ? spin : <Check size={16} />} Setuju</button>
        </div>
      ) : (
        <div>
          <textarea className="input" rows={2} value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)}
                    placeholder="Alasan (boleh kosong), mis. sedang sakit" style={field} />
          <div style={{ ...two, marginTop: 8 }}>
            <button className="btn-ghost" disabled={busy} onClick={() => setSaying(null)} style={big}>Batal</button>
            <button className="btn-rust" disabled={busy} onClick={() => answer("no")} style={{ ...big, background: "var(--danger)" }}>
              Kirim: tidak</button>
          </div>
        </div>
      )}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}

// ── the worker: my atasan's rencana ──
function PlanJoin({ p, onDone }: { p: PlanCard; onDone: Done }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (f: () => Promise<OvertimeHome>, fail: string) => {
    setBusy(true); setError(null);
    try { onDone(await f()); }
    catch (err) { setError(errorMessage(err, fail)); }
    finally { setBusy(false); }
  };
  const my = p.my;
  const st = my ? (my.consent === "no" ? CONSENT_TEXT.no : APPROVAL_TEXT[my.approval]) : null;
  return (
    <div style={row}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <Head o={p} />
        {st && <Tag {...st} />}
      </div>
      {my?.approval === "approved" && my.pay_as === "incentive" && <div style={{ marginTop: 4 }}><PompaTag /></div>}
      {my?.approval === "rejected" && my.approval_note && <div style={{ ...small, marginTop: 4 }}>Alasan: {my.approval_note}</div>}
      {my?.can_answer && <Answer m={my} onDone={onDone} question="Rencana ini diubah atasan. Masih ikut?" />}
      {p.can_join && (
        <button className="btn-rust" disabled={busy} onClick={() => act(() => teamOvertimeApi.join(p.id), "Gagal mengirim. Periksa sinyal lalu coba lagi.")}
                style={{ ...big, width: "100%", marginTop: 10, fontSize: 15 }}>
          {busy ? spin : <Hand size={16} />} Ikut lembur</button>
      )}
      {p.can_leave && !my?.can_answer && (
        <button onClick={() => act(() => teamOvertimeApi.leave(p.id), "Gagal membatalkan. Coba lagi.")} disabled={busy} style={linkBtn}>
          Batal ikut</button>
      )}
      {my?.approval === "approved" && !my.can_answer && <div style={{ ...small, marginTop: 6 }}>Kalau batal ikut, beri tahu atasan Anda.</div>}
      {!my && !p.can_join && p.join_note && <div style={{ ...small, marginTop: 6 }}>{p.join_note}</div>}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}

// ── the worker: my SPLs ──
function MyRow({ m, onDone }: { m: MyOvertime; onDone: Done }) {
  const [again, setAgain] = useState(false);
  const st = status(m);
  const ask = m.can_answer && (m.consent === "pending" || again);
  return (
    <div style={row}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <Head o={m.order} />
        <Tag {...st} />
      </div>
      {m.pay_as === "incentive" && m.approval === "approved" && <div style={{ marginTop: 4 }}><PompaTag /></div>}
      {m.approval === "rejected" && m.approval_note && <div style={{ ...small, marginTop: 4 }}>Alasan: {m.approval_note}</div>}
      {ask && <Answer m={m} onDone={(h) => { setAgain(false); onDone(h); }} />}
      {!ask && m.can_answer && m.order.kind === "order" && (
        <button onClick={() => setAgain(true)} style={linkBtn}>Ubah jawaban</button>
      )}
    </div>
  );
}

// ── the atasan: a rencana (terms only) ──
interface PlanDraft { mode: "plan"; id: string | null; body: TermsBody }
interface LogDraft { mode: "log"; id: string | null; body: OrderBody }
type Draft = PlanDraft | LogDraft;

const blankTerms = (date: string): TermsBody =>
  ({ start_date: date, end_date: date, work: "", site: null, planned_start: null, planned_end: null, note: "" });

function termsOf(o: TeamOrder): TermsBody {
  return { start_date: o.start_date, end_date: o.end_date, work: o.work, site: o.site?.id ?? null,
           planned_start: o.planned_start, planned_end: o.planned_end, note: o.note };
}

function Terms<T extends TermsBody>({ b, setB, home, min, max }: {
  b: T; setB: (b: T) => void; home: OvertimeHome; min: string; max: string;
}) {
  const team = home.team!;
  const set = <K extends keyof TermsBody>(k: K, v: TermsBody[K]) => setB({ ...b, [k]: v });
  return (
    <>
      <div style={{ ...two, margin: "10px 0" }}>
        <label><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Tanggal</div>
          <input className="input" type="date" value={b.start_date} min={min} max={max} style={field}
                 onChange={(e) => setB({ ...b, start_date: e.target.value, end_date: e.target.value > b.end_date ? e.target.value : b.end_date })} /></label>
        <label><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Sampai</div>
          <input className="input" type="date" value={b.end_date} min={b.start_date} max={max} style={field}
                 onChange={(e) => set("end_date", e.target.value)} /></label>
      </div>
      <label style={{ display: "block", margin: "10px 0" }}><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Pekerjaan</div>
        <input className="input" value={b.work} maxLength={200} placeholder="mis. Cor lantai 2 proyek X" style={field}
               onChange={(e) => set("work", e.target.value)} /></label>
      <div style={two}>
        <label><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Rencana mulai</div>
          <input className="input" type="time" value={b.planned_start ?? ""} style={field} onChange={(e) => set("planned_start", e.target.value || null)} /></label>
        <label><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Rencana selesai</div>
          <input className="input" type="time" value={b.planned_end ?? ""} style={field} onChange={(e) => set("planned_end", e.target.value || null)} /></label>
      </div>
      <div style={{ ...small, marginTop: 4 }}>Jam rencana hanya catatan; yang dibayar jam di mesin finger.</div>
      {team.sites.length > 0 && (
        <label style={{ display: "block", marginTop: 10 }}><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Lokasi (boleh kosong)</div>
          <select className="input" value={b.site ?? ""} style={field} onChange={(e) => set("site", e.target.value || null)}>
            <option value="">-</option>
            {team.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select></label>
      )}
      <label style={{ display: "block", marginTop: 10 }}><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Catatan (boleh kosong)</div>
        <input className="input" value={b.note} maxLength={300} style={field} onChange={(e) => set("note", e.target.value)} /></label>
    </>
  );
}

function FormShell({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className="card" style={{ ...card, borderColor: "var(--midnight)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div className="label" style={{ margin: 0 }}>{title}</div>
        <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
      </div>
      {children}
    </div>
  );
}

function SaveButton({ busy, disabled, onClick, text, hint, error }: {
  busy: boolean; disabled: boolean; onClick: () => void; text: string; hint: string; error: string | null;
}) {
  return (
    <>
      {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 10 }}>{error}</div>}
      <button className="btn-marigold" disabled={busy || disabled} onClick={onClick}
              style={{ width: "100%", justifyContent: "center", padding: "14px 0", fontSize: 16, borderRadius: 14, marginTop: 12 }}>
        {busy ? <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /> : null} {text}
      </button>
      <div style={{ ...small, textAlign: "center", marginTop: 6 }}>{hint}</div>
    </>
  );
}

function PlanForm({ draft, home, onClose, onDone }: { draft: PlanDraft; home: OvertimeHome; onClose: () => void; onDone: Done }) {
  const team = home.team!;
  const [b, setB] = useState<TermsBody>(draft.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true); setError(null);
    const body = { ...b, end_date: b.end_date < b.start_date ? b.start_date : b.end_date };
    try { onDone(draft.id ? await teamOvertimeApi.updatePlan(draft.id, body) : await teamOvertimeApi.createPlan(body)); }
    catch (err) { setError(errorMessage(err, "Rencana lembur gagal dikirim. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };
  return (
    <FormShell title={draft.id ? "Ubah rencana lembur" : "Rencana lembur baru"} onClose={onClose}>
      <Terms b={b} setB={setB} home={home} min={team.today} max={team.latest} />
      <SaveButton busy={busy} disabled={!b.work.trim()} onClick={save} error={error}
                  text={draft.id ? "Simpan" : "Kirim ke tim"}
                  hint={draft.id ? "Kalau tanggal, pekerjaan, jam atau lokasi diubah, yang sudah ikut ditanya lagi."
                                 : "Tim Anda melihatnya di HP dan klik \"Ikut lembur\". Tetap info juga di grup WA."} />
    </FormShell>
  );
}

// ── the atasan: "Catat dari log" (lembur already worked, nobody asked) ──
function blankLog(date: string, people: string[] = []): OrderBody {
  return { ...blankTerms(date), people: people.map((employee) => ({ employee, pay_as: "overtime" as PayAs })) };
}

function logOf(o: TeamOrder): OrderBody {
  return { ...termsOf(o), people: o.people.map((p) => ({ employee: p.id, pay_as: p.pay_as })) };
}

function PayAsPicker({ value, onPick }: { value: PayAs; onPick: (v: PayAs) => void }) {
  return (
    <div style={{ ...two, gap: 6, marginTop: 6 }}>
      {([["overtime", "Lab: jam lembur"], ["incentive", "Pompa: insentif"]] as [PayAs, string][]).map(([v, label]) => (
        <button key={v} onClick={() => onPick(v)} style={{
          padding: "8px 6px", borderRadius: 10, fontSize: 13.5, fontWeight: 700,
          border: value === v ? "2px solid var(--midnight)" : "1px solid var(--line)",
          background: value === v ? "var(--midnight-soft)" : "#FFFFFF", color: "var(--midnight)" }}>{label}</button>
      ))}
    </div>
  );
}

function LogForm({ draft, home, onClose, onDone }: { draft: LogDraft; home: OvertimeHome; onClose: () => void; onDone: Done }) {
  const team = home.team!;
  const [b, setB] = useState<OrderBody>(draft.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picked = (id: string) => b.people.find((p) => p.employee === id);
  const toggle = (c: CrewMember) => setB({ ...b, people: picked(c.id) ? b.people.filter((p) => p.employee !== c.id)
                                                                       : [...b.people, { employee: c.id, pay_as: "overtime" }] });
  const payAs = (id: string, v: PayAs) => setB({ ...b, people: b.people.map((p) => (p.employee === id ? { ...p, pay_as: v } : p)) });
  const save = async () => {
    setBusy(true); setError(null);
    const body = { ...b, end_date: b.end_date < b.start_date ? b.start_date : b.end_date };
    try { onDone(draft.id ? await teamOvertimeApi.update(draft.id, body) : await teamOvertimeApi.create(body)); }
    catch (err) { setError(errorMessage(err, "Catatan lembur gagal dikirim. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };
  return (
    <FormShell title={draft.id ? "Ubah catatan lembur" : "Catat lembur dari log"} onClose={onClose}>
      <div style={{ ...small, marginTop: 8 }}>
        Untuk lembur yang <b>sudah terjadi</b> tanpa pengajuan, paling lambat {team.susulan_days} hari setelahnya.
        Catatan Anda dihitung sebagai persetujuan karyawan.
      </div>
      <Terms b={b} setB={setB} home={home} min={team.earliest} max={team.today} />
      <div style={{ fontSize: 13, fontWeight: 600, margin: "12px 0 4px" }}>Tim ({b.people.length} dipilih)</div>
      {team.crew.map((c) => {
        const p = picked(c.id);
        return (
          <div key={c.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
            <label style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 15, color: c.overtime_eligible ? undefined : "var(--steel)" }}>
              <input type="checkbox" disabled={!c.overtime_eligible} checked={!!p} onChange={() => toggle(c)} style={{ width: 20, height: 20 }} />
              <span>{c.full_name}{!c.overtime_eligible && <span style={small}> · tidak berhak upah lembur</span>}</span>
            </label>
            {p && c.overtime_or_incentive && <div style={{ marginLeft: 30 }}><PayAsPicker value={p.pay_as} onPick={(v) => payAs(c.id, v)} /></div>}
          </div>
        );
      })}
      <SaveButton busy={busy} disabled={!b.work.trim() || b.people.length === 0} onClick={save} error={error}
                  text={draft.id ? "Simpan" : "Catat lembur"} hint="Jam yang dibayar tetap dari mesin finger." />
    </FormShell>
  );
}

// ── the atasan: one person who asked on his rencana ──
function Asker({ p, plan, onDecide, busy }: {
  p: TeamPerson; plan: TeamOrder; busy: boolean;
  onDecide: (p: TeamPerson, decision: "approved" | "rejected", payAs: PayAs, note: string) => void;
}) {
  const [payAs, setPayAs] = useState<PayAs>(p.pay_as);
  const st = status(p);
  const reject = () => {
    const note = window.prompt(`Tolak ${p.full_name} di rencana ${plan.number}? Alasan (boleh kosong, terlihat di HP-nya):`, "");
    if (note !== null) onDecide(p, "rejected", "overtime", note);
  };
  const open = plan.can_change;
  return (
    <div style={{ padding: "8px 0", borderTop: "1px dashed var(--line)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span style={{ fontSize: 14.5, fontWeight: 600 }}>{p.full_name}</span>
        <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
          {p.approval === "approved" && p.pay_as === "incentive" && <PompaTag />}
          <Tag {...st} />
        </span>
      </div>
      {p.approval === "rejected" && p.approval_note && <div style={small}>Alasan: {p.approval_note}</div>}
      {open && p.approval === "approved" && p.dual && (
        <PayAsPicker value={p.pay_as} onPick={(v) => { if (v !== p.pay_as) onDecide(p, "approved", v, ""); }} />
      )}
      {open && p.approval === "pending" && (
        <>
          {p.dual && <PayAsPicker value={payAs} onPick={setPayAs} />}
          <div style={{ ...two, marginTop: 8 }}>
            <button className="btn-ghost" disabled={busy} onClick={reject} style={{ padding: "10px 0" }}>Tolak</button>
            <button className="btn-rust" disabled={busy || !p.eligible} onClick={() => onDecide(p, "approved", payAs, "")}
                    style={{ padding: "10px 0", justifyContent: "center" }}>Setujui</button>
          </div>
        </>
      )}
      {open && p.approval !== "pending" && (
        <button style={linkBtn} disabled={busy}
                onClick={() => (p.approval === "approved" ? reject() : onDecide(p, "approved", p.dual ? payAs : "overtime", ""))}>
          {p.approval === "approved" ? "Batalkan persetujuan (tolak)" : "Setujui juga"}</button>
      )}
    </div>
  );
}

function TeamPlan({ o, onEdit, onCancel, onDone }: { o: TeamOrder; onEdit: () => void; onCancel: () => void; onDone: Done }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (f: () => Promise<OvertimeHome>) => {
    setBusy(true); setError(null);
    try { onDone(await f()); }
    catch (err) { setError(errorMessage(err, "Gagal menyimpan. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };
  const decide = (p: TeamPerson, decision: "approved" | "rejected", payAs: PayAs, note: string) =>
    run(() => teamOvertimeApi.decide(o.id, [{ employee: p.id, decision, pay_as: payAs, note }]));
  const waiting = o.people.filter((p) => p.approval === "pending");
  const approveAll = () => run(() => teamOvertimeApi.decide(o.id, waiting.filter((p) => p.eligible)
    .map((p) => ({ employee: p.id, decision: "approved" as const, pay_as: p.pay_as, note: "" }))));
  const accepted = o.people.filter((p) => p.approval === "approved").length;
  return (
    <div style={row}>
      <Head o={o} from={false} />
      <div style={{ fontSize: 13, marginTop: 4, color: o.sent_at ? "#2E7D4F" : "#9A6700", fontWeight: 600 }}>
        {o.sent_at ? `Dikirim ke HR · ${accepted} orang` : `${o.people.length} ikut · ${accepted} disetujui · ${o.waiting} menunggu Anda`}
      </div>
      {o.people.length === 0 ? <div style={{ ...small, marginTop: 6 }}>Belum ada yang klik &quot;Ikut lembur&quot;.</div>
        : o.people.map((p) => <Asker key={p.id} p={p} plan={o} busy={busy} onDecide={decide} />)}
      {o.can_change && waiting.length > 1 && (
        <button className="btn-ghost" disabled={busy} onClick={approveAll} style={{ ...big, width: "100%", marginTop: 8 }}>
          <Check size={15} /> Setujui semua yang menunggu ({waiting.length})</button>
      )}
      {o.can_send && (
        <button className="btn-marigold" disabled={busy} onClick={() => run(() => teamOvertimeApi.send(o.id))}
                style={{ ...big, width: "100%", marginTop: 10, borderRadius: 12 }}>
          {busy ? spin : <Send size={16} />} Kirim ke HR ({accepted} orang)</button>
      )}
      {o.can_change && !o.can_send && !o.sent_at && o.send_note && o.people.length > 0 &&      /* G25-2: not on a fresh rencana */
        <div style={{ ...small, marginTop: 6 }}>{o.send_note}</div>}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
      {o.can_change ? (
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          {o.can_edit && <button className="btn-ghost" onClick={onEdit} style={{ padding: "8px 14px" }}>Ubah</button>}
          <button className="btn-ghost" onClick={onCancel} style={{ padding: "8px 14px" }}>Batalkan</button>
        </div>
      ) : o.change_note ? <div style={{ ...small, marginTop: 6 }}>{o.change_note}</div> : null}
    </div>
  );
}

function TeamRecord({ o, onEdit, onCancel }: { o: TeamOrder; onEdit: () => void; onCancel: () => void }) {
  return (
    <div style={row}>
      <Head o={o} />
      <div style={{ marginTop: 6 }}>
        {o.people.map((p) => (
          <div key={p.id} style={{ fontSize: 13.5, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span>{p.full_name}</span>
            <Tag {...status(p)} />
            {p.pay_as === "incentive" && <PompaTag />}
          </div>
        ))}
      </div>
      {o.can_change ? (
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          {o.can_edit && <button className="btn-ghost" onClick={onEdit} style={{ padding: "8px 14px" }}>Ubah</button>}
          <button className="btn-ghost" onClick={onCancel} style={{ padding: "8px 14px" }}>Batalkan</button>
        </div>
      ) : o.change_note ? <div style={{ ...small, marginTop: 6 }}>{o.change_note}</div> : null}
    </div>
  );
}

function UnmatchedRow({ u, home, onLog }: { u: Unmatched; home: OvertimeHome; onLog: () => void }) {
  const r = home.team!.rules;
  const flatRest = u.rest_day && r.overtime_mode === "flat";
  const paid = flatRest ? "1 hari libur" : minutesText(paidMinutes(u.minutes, r.overtime_mode, r.overtime_rounding));
  return (
    <div style={{ padding: "10px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
      <div>
        <div style={{ fontWeight: 700, fontSize: 14.5 }}>{u.employee.full_name}</div>
        <div style={{ fontSize: 13.5 }}>{span(u.date, u.date)}{u.rest_day ? " · libur" : ""} · {clock(u.in)}–{clock(u.out)}</div>
        <div style={small}>Lembur <b>{paid}</b>{paid !== minutesText(u.minutes) ? ` (finger ${minutesText(u.minutes)})` : ""}</div>
        {u.asked != null && <div style={{ fontSize: 13, color: "#9A6700", fontWeight: 600 }}>Ikut rencana {u.asked}: belum Anda putuskan</div>}
      </div>
      {u.asked == null && (
        <button className="btn-ghost" onClick={onLog} style={{ padding: "8px 12px", fontSize: 13, whiteSpace: "nowrap" }}>Catat dari log</button>
      )}
    </div>
  );
}

export default function LemburPage() {
  const [home, setHome] = useState<OvertimeHome | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);

  const load = useCallback(async () => {
    try { setHome(await teamOvertimeApi.home()); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Data lembur tidak bisa dimuat. Periksa sinyal.") }); }
  }, []);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/absen/masuk"; return; }
    load();
  }, [load]);

  const done: Done = (h) => {
    setHome(h); setDraft(null);
    if (h.message) setNotice({ tone: "ok", text: h.message });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const cancelOrder = async (o: TeamOrder) => {
    const what = o.kind === "plan" ? `rencana lembur ${o.number}` : `catatan lembur SPL ${o.number}`;
    const note = window.prompt(`Batalkan ${what}? Tulis alasannya (boleh kosong):`, "");
    if (note === null) return;
    try { done(await teamOvertimeApi.cancel(o.id, note)); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Gagal membatalkan. Coba lagi.") }); }
  };

  if (!home) {
    return (
      <div style={{ paddingTop: 80, textAlign: "center", color: "var(--steel)" }}>
        {notice ? notice.text : <Loader2 size={22} style={{ animation: "spin 1s linear infinite" }} />}
        <div style={{ marginTop: 16 }}><Link href="/absen">Kembali ke absen</Link></div>
      </div>
    );
  }
  const team = home.team;
  const toAnswer = home.mine.filter((m) => m.can_answer && m.consent === "pending").length
    + home.plans.filter((p) => p.my?.can_answer).length;
  const toJoin = home.plans.filter((p) => p.can_join && !p.my).length;
  const myPlans = team ? team.orders.filter((o) => o.kind === "plan" && o.is_mine) : [];
  const records = team ? team.orders.filter((o) => !myPlans.includes(o)) : [];
  const toDecide = myPlans.reduce((n, o) => n + (o.can_change ? o.waiting : 0), 0);
  const toVerify = (team?.verify ?? []).filter((r) => r.state === "open" && r.can_verify).length;       // G25-2
  const toDL = (team?.dl?.waiting ?? []).filter((r) => r.can_decide).length;                            // G25-3b

  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Lembur</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{home.employee.full_name}{home.atasan ? ` · atasan: ${home.atasan}` : ""}</div>
        {(toAnswer + toJoin + toDecide + toVerify + toDL) > 0 && (
          <div style={{ marginTop: 12, background: "rgba(255,255,255,0.10)", borderRadius: 10, padding: "10px 12px", fontSize: 14, display: "grid", gap: 4 }}>
            {toJoin > 0 && <div><b style={{ color: "var(--marigold)" }}>{toJoin}</b> rencana lembur baru dari atasan</div>}
            {toAnswer > 0 && <div><b style={{ color: "var(--marigold)" }}>{toAnswer}</b> perlu Anda jawab</div>}
            {toDecide > 0 && <div><b style={{ color: "var(--marigold)" }}>{toDecide}</b> orang menunggu keputusan Anda</div>}
            {toVerify > 0 && <div><b style={{ color: "var(--marigold)" }}>{toVerify}</b> hari lembur perlu diverifikasi</div>}
            {toDL > 0 && <div><b style={{ color: "var(--marigold)" }}>{toDL}</b> pengajuan tugas luar menunggu Anda</div>}
          </div>
        )}
      </div>

      {notice && (
        <div style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "var(--danger-light)",
                      color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 6, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {draft?.mode === "plan" && team && <PlanForm key={draft.id ?? "new-plan"} draft={draft} home={home} onClose={() => setDraft(null)} onDone={done} />}
      {draft?.mode === "log" && team && <LogForm key={draft.id ?? "new-log"} draft={draft} home={home} onClose={() => setDraft(null)} onDone={done} />}

      {team && !draft && (
        <div className="card" style={card}>
          <div className="label" style={{ margin: 0 }}>Tim saya ({team.crew.length} orang)</div>
          <div style={{ ...two, marginTop: 10 }}>
            <button className="btn-rust" onClick={() => setDraft({ mode: "plan", id: null, body: blankTerms(team.today) })}
                    style={{ ...big, fontSize: 14 }}><Plus size={15} /> Rencana lembur</button>
            <button className="btn-ghost" onClick={() => setDraft({ mode: "log", id: null, body: blankLog(team.today) })}
                    style={{ ...big, fontSize: 14 }}><ClipboardList size={15} /> Catat dari log</button>
          </div>

          <div style={{ fontSize: 13, fontWeight: 700, margin: "16px 0 2px" }}>Rencana lembur saya</div>
          {myPlans.length === 0 ? <div style={small}>Belum ada. Buat rencana, lalu tim Anda klik &quot;Ikut lembur&quot; di HP-nya.</div>
            : myPlans.map((o) => (
              <TeamPlan key={o.id} o={o} onDone={done} onCancel={() => cancelOrder(o)}
                        onEdit={() => setDraft({ mode: "plan", id: o.id, body: termsOf(o) })} />
            ))}

          {team.verify && <TeamVerify rows={team.verify} days={team.verify_days ?? 35} onDone={done} />}
          <TeamDL home={home} onDone={done} />
          <div style={{ fontSize: 13, fontWeight: 700, margin: "16px 0 2px" }}>Lembur tanpa pengajuan ({team.susulan_days} hari terakhir)</div>
          {team.unmatched.length === 0 ? <div style={small}>Tidak ada.</div> : team.unmatched.map((u) => (
            <UnmatchedRow key={`${u.employee.id}-${u.date}`} u={u} home={home}
                          onLog={() => setDraft({ mode: "log", id: null, body: blankLog(u.date, [u.employee.id]) })} />
          ))}

          <div style={{ fontSize: 13, fontWeight: 700, margin: "16px 0 2px" }}>Catatan lembur dan SPL tim</div>
          {records.length === 0 ? <div style={small}>Belum ada.</div> : records.map((o) => (
            <TeamRecord key={o.id} o={o} onCancel={() => cancelOrder(o)}
                        onEdit={() => setDraft(o.kind === "plan" ? { mode: "plan", id: o.id, body: termsOf(o) }
                                                                 : { mode: "log", id: o.id, body: logOf(o) })} />
          ))}
        </div>
      )}

      {(home.plans.length > 0 || home.atasan) && (
        <div className="card" style={card}>
          <div className="label" style={{ marginBottom: 2 }}>Rencana lembur dari atasan</div>
          <div style={small}>Mau lembur? Klik &quot;Ikut lembur&quot; sebelum kerja. Atasan Anda yang memutuskan.</div>
          {home.plans.length === 0 ? <div style={{ ...small, marginTop: 8 }}>Belum ada rencana lembur.</div>
            : home.plans.map((p) => <PlanJoin key={p.id} p={p} onDone={done} />)}
        </div>
      )}

      <MyDL home={home} onDone={done} />                                                    {/* G25-3b */}

      <div className="card" style={card}>
        <div className="label" style={{ marginBottom: 2 }}>Lembur saya</div>
        <div style={small}>UU No. 27/2026 Pasal 116 ayat 1: lembur perlu persetujuan Anda.</div>
        {home.mine.length === 0 ? <div style={{ ...small, marginTop: 8 }}>Belum ada.</div>
          : home.mine.map((m) => <MyRow key={m.id} m={m} onDone={done} />)}
      </div>
    </div>
  );
}
