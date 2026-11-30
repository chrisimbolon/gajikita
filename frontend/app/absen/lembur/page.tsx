"use client";
// =============================================================================
// /absen/lembur — lembur on the phone (G25-1, 30 Nov 2026).
//
//   Every worker: "Perintah lembur untuk saya": the orders he is on, with Setuju / Tidak setuju
//   (UU No. 27/2026 Pasal 116 ayat 1 huruf a: the worker's consent).
//   An atasan (SPV) also gets "Tim saya": order lembur for his crew (up to 7 days after the work), "Lembur tanpa
//   perintah" of his crew with one tap for a susulan, and his orders with each person's answer. A pump operator's
//   lembur can be "Pompa": an incentive, not lembur hours. Hours show as the payroll pays them (blok 15/45).
// =============================================================================
import { minutesText } from "@/lib/api/attendance";
import { periodText } from "@/lib/api/leave";
import {
  CONSENT_TEXT, CrewMember, MyOvertime, OrderBody, OvertimeHome, PayAs, TeamOrder, Unmatched, teamOvertimeApi,
} from "@/lib/api/teamOvertime";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { todayISO } from "@/lib/format";
import { paidMinutes } from "@/lib/overtimeInput";
import { ArrowLeft, Check, Loader2, Plus, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }

const clock = (iso: string | null) =>
  iso ? new Date(iso).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jakarta" }) : "--";
const span = (s: string, e: string) => periodText(s, e);
const planText = (o: { planned_start: string | null; planned_end: string | null }) =>
  o.planned_start ? `rencana ${o.planned_start}–${o.planned_end}` : "";

const card: React.CSSProperties = { padding: 16, marginBottom: 14 };
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };

function PompaTag() {
  return <span style={{ background: "#EFE9F8", color: "#5B3F94", borderRadius: 999, padding: "1px 8px", fontSize: 12, fontWeight: 700 }}>
    Pompa: insentif</span>;
}

// ── my orders: Setuju / Tidak setuju ──
function MyOrder({ m, onDone }: { m: MyOvertime; onDone: (h: OvertimeHome) => void }) {
  const [saying, setSaying] = useState<"no" | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [again, setAgain] = useState(false);
  const o = m.order;
  const answer = async (a: "yes" | "no") => {
    setBusy(true); setError(null);
    try { onDone(await teamOvertimeApi.answer(m.id, a, reason)); setSaying(null); setAgain(false); }
    catch (err) { setError(errorMessage(err, "Jawaban gagal dikirim. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };
  const open = m.can_answer && (m.consent === "pending" || again);
  return (
    <div style={{ padding: "12px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{o.work}</div>
          <div style={{ fontSize: 13.5 }}>{span(o.start_date, o.end_date)}{planText(o) ? ` · ${planText(o)}` : ""}</div>
          <div style={small}>Dari {o.issued_by}{o.site ? ` · ${o.site.name}` : ""} · SPL {o.number}</div>
          {m.pay_as === "incentive" && <div style={{ marginTop: 4 }}><PompaTag /></div>}
        </div>
        <span style={{ color: CONSENT_TEXT[m.consent].color, fontWeight: 700, fontSize: 13, whiteSpace: "nowrap" }}>
          {CONSENT_TEXT[m.consent].text}</span>
      </div>
      {open && saying === null && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
          <button className="btn-ghost" disabled={busy} onClick={() => setSaying("no")}
                  style={{ padding: "12px 0", display: "flex", alignItems: "center", justifyContent: "center", gap: 6 }}>
            <X size={16} /> Tidak setuju</button>
          <button className="btn-rust" disabled={busy} onClick={() => answer("yes")} style={{ padding: "12px 0", justifyContent: "center" }}>
            {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Check size={16} />} Setuju</button>
        </div>
      )}
      {open && saying === "no" && (
        <div style={{ marginTop: 10 }}>
          <textarea className="input" rows={2} value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)}
                    placeholder="Alasan (boleh kosong), mis. sedang sakit" style={field} />
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 8 }}>
            <button className="btn-ghost" disabled={busy} onClick={() => setSaying(null)} style={{ padding: "12px 0" }}>Batal</button>
            <button className="btn-rust" disabled={busy} onClick={() => answer("no")}
                    style={{ padding: "12px 0", justifyContent: "center", background: "var(--danger)" }}>Kirim: tidak setuju</button>
          </div>
        </div>
      )}
      {!open && m.can_answer && (
        <button onClick={() => setAgain(true)} style={{ background: "none", border: "none", color: "var(--steel)", fontSize: 13, padding: 0, marginTop: 6 }}>
          Ubah jawaban</button>
      )}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}

// ── the atasan's form: new order, susulan, or change ──
interface Draft { id: string | null; body: OrderBody }

function blankOrder(date: string, people: string[] = []): OrderBody {
  return { start_date: date, end_date: date, work: "", site: null, planned_start: null, planned_end: null, note: "",
           people: people.map((employee) => ({ employee, pay_as: "overtime" as PayAs })) };
}

function fromOrder(o: TeamOrder): OrderBody {
  return { start_date: o.start_date, end_date: o.end_date, work: o.work, site: o.site?.id ?? null,
           planned_start: o.planned_start, planned_end: o.planned_end, note: o.note,
           people: o.people.map((p) => ({ employee: p.id, pay_as: p.pay_as })) };
}

function OrderForm({ draft, home, onClose, onDone }: {
  draft: Draft; home: OvertimeHome; onClose: () => void; onDone: (h: OvertimeHome) => void;
}) {
  const team = home.team!;
  const [b, setB] = useState<OrderBody>(draft.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof OrderBody>(k: K, v: OrderBody[K]) => setB({ ...b, [k]: v });
  const picked = (id: string) => b.people.find((p) => p.employee === id);
  const toggle = (c: CrewMember) => set("people", picked(c.id) ? b.people.filter((p) => p.employee !== c.id)
                                                                   : [...b.people, { employee: c.id, pay_as: "overtime" }]);
  const payAs = (id: string, v: PayAs) => set("people", b.people.map((p) => (p.employee === id ? { ...p, pay_as: v } : p)));
  const save = async () => {
    setBusy(true); setError(null);
    const body = { ...b, end_date: b.end_date < b.start_date ? b.start_date : b.end_date };
    try { onDone(draft.id ? await teamOvertimeApi.update(draft.id, body) : await teamOvertimeApi.create(body)); }
    catch (err) { setError(errorMessage(err, "Perintah lembur gagal dikirim. Periksa sinyal lalu coba lagi.")); }
    finally { setBusy(false); }
  };

  return (
    <div className="card" style={{ ...card, borderColor: "var(--midnight)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div className="label" style={{ margin: 0 }}>{draft.id ? "Ubah perintah lembur" : "Perintah lembur baru"}</div>
        <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, margin: "10px 0" }}>
        <label><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Tanggal</div>
          <input className="input" type="date" value={b.start_date} min={team.earliest} max={team.latest} style={field}
                 onChange={(e) => setB({ ...b, start_date: e.target.value, end_date: e.target.value > b.end_date ? e.target.value : b.end_date })} /></label>
        <label><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Sampai</div>
          <input className="input" type="date" value={b.end_date} min={b.start_date} max={team.latest} style={field}
                 onChange={(e) => set("end_date", e.target.value)} /></label>
      </div>
      <div style={small}>Susulan paling lambat 7 hari setelah lembur (mulai {span(team.earliest, team.earliest)}).</div>
      <label style={{ display: "block", margin: "10px 0" }}><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Pekerjaan</div>
        <input className="input" value={b.work} maxLength={200} placeholder="mis. Cor lantai 2 proyek X" style={field}
               onChange={(e) => set("work", e.target.value)} /></label>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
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

      <div style={{ fontSize: 13, fontWeight: 600, margin: "12px 0 4px" }}>Tim ({b.people.length} dipilih)</div>
      {team.crew.map((c) => {
        const p = picked(c.id);
        return (
          <div key={c.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
            <label style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 15, color: c.overtime_eligible ? undefined : "var(--steel)" }}>
              <input type="checkbox" disabled={!c.overtime_eligible} checked={!!p} onChange={() => toggle(c)} style={{ width: 20, height: 20 }} />
              <span>{c.full_name}{!c.overtime_eligible && <span style={small}> · tidak berhak upah lembur</span>}</span>
            </label>
            {p && c.overtime_or_incentive && (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, marginTop: 6, marginLeft: 30 }}>
                {([["overtime", "Lab: jam lembur"], ["incentive", "Pompa: insentif"]] as [PayAs, string][]).map(([v, label]) => (
                  <button key={v} onClick={() => payAs(c.id, v)} style={{
                    padding: "8px 6px", borderRadius: 10, fontSize: 13.5, fontWeight: 700,
                    border: p.pay_as === v ? "2px solid var(--midnight)" : "1px solid var(--line)",
                    background: p.pay_as === v ? "var(--midnight-soft)" : "#FFFFFF", color: "var(--midnight)" }}>{label}</button>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <label style={{ display: "block", marginTop: 10 }}><div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>Catatan (boleh kosong)</div>
        <input className="input" value={b.note} maxLength={300} style={field} onChange={(e) => set("note", e.target.value)} /></label>

      {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 10 }}>{error}</div>}
      <button className="btn-marigold" disabled={busy || !b.work.trim() || b.people.length === 0} onClick={save}
              style={{ width: "100%", justifyContent: "center", padding: "14px 0", fontSize: 16, borderRadius: 14, marginTop: 12 }}>
        {busy ? <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /> : null} {draft.id ? "Simpan" : "Kirim perintah"}
      </button>
      <div style={{ ...small, textAlign: "center", marginTop: 6 }}>Tiap orang menjawab Setuju / Tidak setuju di HP-nya.</div>
    </div>
  );
}

function TeamOrderRow({ o, onEdit, onCancel }: { o: TeamOrder; onEdit: () => void; onCancel: () => void }) {
  return (
    <div style={{ padding: "12px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ fontWeight: 700, fontSize: 15 }}>{o.work}</div>
      <div style={{ fontSize: 13.5 }}>{span(o.start_date, o.end_date)}{planText(o) ? ` · ${planText(o)}` : ""}</div>
      <div style={small}>SPL {o.number} · dari {o.issued_by}{o.from_phone ? " (HP)" : ""}{o.site ? ` · ${o.site.name}` : ""}</div>
      <div style={{ marginTop: 6 }}>
        {o.people.map((p) => (
          <div key={p.id} style={{ fontSize: 13.5, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span>{p.full_name}</span>
            <span style={{ color: CONSENT_TEXT[p.consent].color, fontWeight: 700 }}>{CONSENT_TEXT[p.consent].text}</span>
            {p.pay_as === "incentive" && <PompaTag />}
          </div>
        ))}
      </div>
      {o.can_change ? (
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          <button className="btn-ghost" onClick={onEdit} style={{ padding: "8px 14px" }}>Ubah</button>
          <button className="btn-ghost" onClick={onCancel} style={{ padding: "8px 14px" }}>Batalkan</button>
        </div>
      ) : o.change_note ? <div style={{ ...small, marginTop: 6 }}>{o.change_note}</div> : null}
    </div>
  );
}

function UnmatchedRow({ u, home, onSusulan }: { u: Unmatched; home: OvertimeHome; onSusulan: () => void }) {
  const r = home.team!.rules;
  const flatRest = u.rest_day && r.overtime_mode === "flat";
  const paid = flatRest ? "1 hari libur" : minutesText(paidMinutes(u.minutes, r.overtime_mode, r.overtime_rounding));
  return (
    <div style={{ padding: "10px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
      <div>
        <div style={{ fontWeight: 700, fontSize: 14.5 }}>{u.employee.full_name}</div>
        <div style={{ fontSize: 13.5 }}>{span(u.date, u.date)}{u.rest_day ? " · libur" : ""} · {clock(u.in)}–{clock(u.out)}</div>
        <div style={small}>Lembur <b>{paid}</b>{paid !== minutesText(u.minutes) ? ` (finger ${minutesText(u.minutes)})` : ""}</div>
      </div>
      <button className="btn-ghost" onClick={onSusulan} style={{ padding: "8px 12px", fontSize: 13, whiteSpace: "nowrap" }}>Buat susulan</button>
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

  const done = (h: OvertimeHome) => {
    setHome(h); setDraft(null);
    if (h.message) setNotice({ tone: "ok", text: h.message });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const cancelOrder = async (o: TeamOrder) => {
    const note = window.prompt(`Batalkan perintah lembur SPL ${o.number}? Tulis alasannya (boleh kosong):`, "");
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
  const waiting = home.mine.filter((m) => m.consent === "pending").length;
  const team = home.team;

  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Lembur</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{home.employee.full_name}{home.atasan ? ` · atasan: ${home.atasan}` : ""}</div>
        {waiting > 0 && (
          <div style={{ marginTop: 12, background: "rgba(255,255,255,0.10)", borderRadius: 10, padding: "10px 12px", fontSize: 14 }}>
            <b style={{ color: "var(--marigold)" }}>{waiting}</b> perintah lembur menunggu jawaban Anda
          </div>
        )}
      </div>

      {notice && (
        <div style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "var(--danger-light)",
                      color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 6, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {draft && team && <OrderForm key={draft.id ?? "new"} draft={draft} home={home} onClose={() => setDraft(null)} onDone={done} />}

      {team && !draft && (
        <div className="card" style={card}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <div className="label" style={{ margin: 0 }}>Tim saya ({team.crew.length} orang)</div>
            <button className="btn-rust" onClick={() => setDraft({ id: null, body: blankOrder(todayISO()) })}
                    style={{ padding: "8px 12px", fontSize: 13.5, display: "flex", alignItems: "center", gap: 6 }}>
              <Plus size={15} /> Perintah lembur</button>
          </div>

          <div style={{ fontSize: 13, fontWeight: 700, margin: "14px 0 2px" }}>Lembur tanpa perintah (7 hari terakhir)</div>
          {team.unmatched.length === 0 ? <div style={small}>Tidak ada.</div> : team.unmatched.map((u) => (
            <UnmatchedRow key={`${u.employee.id}-${u.date}`} u={u} home={home}
                          onSusulan={() => setDraft({ id: null, body: blankOrder(u.date, [u.employee.id]) })} />
          ))}

          <div style={{ fontSize: 13, fontWeight: 700, margin: "14px 0 2px" }}>Perintah lembur tim</div>
          {team.orders.length === 0 ? <div style={small}>Belum ada.</div> : team.orders.map((o) => (
            <TeamOrderRow key={o.id} o={o} onEdit={() => setDraft({ id: o.id, body: fromOrder(o) })} onCancel={() => cancelOrder(o)} />
          ))}
        </div>
      )}

      <div className="card" style={card}>
        <div className="label" style={{ marginBottom: 2 }}>Perintah lembur untuk saya</div>
        <div style={small}>UU No. 27/2026 Pasal 116 ayat 1: lembur perlu persetujuan Anda.</div>
        {home.mine.length === 0 ? <div style={{ ...small, marginTop: 8 }}>Belum ada.</div>
          : home.mine.map((m) => <MyOrder key={m.id} m={m} onDone={done} />)}
      </div>
    </div>
  );
}
