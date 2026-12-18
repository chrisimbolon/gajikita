"use client";
// =============================================================================
// Pengajuan kasbon dari HP, HR's side (G29-3, 9 Des 2026), on Payroll → Pinjaman & kasbon. Mirrors
// backend/apps/payroll/kasbon.py (HrKasbonListView / DecideView / PayView).
//   Setujui & cairkan  = yes, and the money is handed over now (date, tunai / transfer): the kasbon is created and
//                        the draft payroll deducts it.
//   Setujui saja       = yes; "Cairkan" later, when the money is handed over. Nothing is deducted before that.
//   Tolak              = no, with a reason the worker reads on his phone.
// HR also sees the person's draft pay for that month and the kasbon already in it, and a warning over the limit.
// =============================================================================
import { HrKasbonList, HrKasbonRow, KASBON_COLOR, PayVia, hrKasbonApi, kasbonAmount } from "@/lib/api/kasbon";
import { readErrors } from "@/lib/api/hr";
import { periodText } from "@/lib/api/leave";
import { rupiah } from "@/lib/format";
import { useView } from "@/lib/useView";                                                  // G34-2
import { Check, HandCoins, Loader2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

type Open = { id: string; mode: "pay" | "approve_pay" | "approve" | "reject" } | null;      // G29-4: "approve"
const digits = (t: string) => t.replace(/\D/g, "").replace(/^0+/, "").slice(0, 9);
const dotted = (t: string) => (t ? new Intl.NumberFormat("id-ID").format(Number(t)) : "");
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const btn: React.CSSProperties = { padding: "5px 12px", fontSize: 13, display: "inline-flex", alignItems: "center", gap: 5 };

const what = (r: HrKasbonRow) =>
  `${r.kind === "cicilan" ? "Pinjaman cicilan" : "Kasbon"} ${kasbonAmount(r)}` +          // G29-4: as approved
  (r.kind === "cicilan" && r.installment ? ` · ${r.months}× ±${rupiah(r.installment)}` : "");

function Row({ r, today, busy, open, setOpen, act }: {
  r: HrKasbonRow; today: string; busy: boolean; open: Open; setOpen: (o: Open) => void;
  act: (f: () => Promise<HrKasbonList>) => void;
}) {
  const mine = open?.id === r.id ? open.mode : null;
  const phone = useView() === "phone";
  const [showPay, setShowPay] = useState(false);                   // G34-2: his pay is not on a phone's screen unasked
  const [paidOn, setPaidOn] = useState(today);
  const [via, setVia] = useState<PayVia>("tunai");
  const [note, setNote] = useState("");
  const asked = String(Math.round(Number(r.amount)));
  const [amount, setAmount] = useState(asked);                     // G29-4: the exact amount finance approves
  useEffect(() => { setPaidOn(today); setNote(""); setAmount(asked); }, [mine, today, asked]);
  const amountBad = !(Number(amount) >= 10000) || Number(amount) > Number(asked);
  const amountField = (
    <label><div className="label">Jumlah disetujui</div>
      <input className="input" inputMode="numeric" value={dotted(amount)} style={{ width: 150 }}
             onChange={(e) => setAmount(digits(e.target.value))} />
      {Number(amount) > Number(asked) && <div style={{ fontSize: 12, color: "var(--danger)" }}>Tidak boleh lebih dari yang diajukan.</div>}
    </label>
  );
  const amountArg = () => (amount === asked ? undefined : amount);
  const payForm = (go: () => Promise<HrKasbonList>, label: string, withAmount = false) => (
    <div className="kasbon-form" style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap", marginTop: 8 }}>
      {withAmount && amountField}
      <label><div className="label">Tanggal uang diserahkan</div>
        <input className="input" type="date" value={paidOn} min={r.asked_on} max={today} onChange={(e) => setPaidOn(e.target.value)} /></label>
      <label><div className="label">Lewat</div>
        <select className="input" value={via} onChange={(e) => setVia(e.target.value as PayVia)}>
          <option value="tunai">Tunai</option><option value="transfer">Transfer</option>
        </select></label>
      <button className="btn-rust" disabled={busy || !paidOn || (withAmount && amountBad)} onClick={() => act(go)} style={btn}><Check size={14} /> {label}</button>
      <button className="btn-ghost" disabled={busy} onClick={() => setOpen(null)} style={btn}>Batal</button>
    </div>
  );

  return (
    <div className="kasbon-row" style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 700 }}>{r.employee.full_name} <span style={{ ...small, fontWeight: 400 }}>{r.employee.employee_no}</span></div>
          <div style={{ fontSize: 14 }}>{what(r)}{r.reason ? ` · ${r.reason}` : ""}</div>
          <div style={small}>
            Diajukan {periodText(r.asked_on, r.asked_on)}
            {r.atasan_by ? ` · atasan ${r.atasan_by}: disetujui${r.atasan_note ? ` (${r.atasan_note})` : ""}` : ""}
            {r.status === "atasan" && r.atasan ? ` · menunggu atasan (${r.atasan})` : ""}
          </div>
          {r.estimate && phone && !showPay && (
            <button type="button" className="kasbon-pay" onClick={() => setShowPay(true)}>Lihat gaji bersih bulan ini</button>
          )}
          {r.estimate && (!phone || showPay) && (
            <div style={small}>
              {r.estimate.run}: gaji bersih sekarang {rupiah(r.estimate.net)}
              {Number(r.estimate.kasbon) > 0 ? ` (sudah dipotong kasbon/pinjaman ${rupiah(r.estimate.kasbon)})` : ""}
            </div>
          )}
          {r.above_limit && !r.over_limit && r.status !== "paid" && r.status !== "rejected" && (
            <div style={{ fontSize: 13, color: "var(--danger)", fontWeight: 600 }}>Diajukan di atas batas: perlu persetujuan khusus.</div>
          )}
          {r.over_limit && (
            <div style={{ fontSize: 13, color: "var(--danger)", fontWeight: 600 }}>
              {/* G29-4b: this request's amount first, then the limit and what is already taken */}
              Melebihi batas — persetujuan khusus: {rupiah(r.final_amount)}, batas {rupiah(r.limit ?? "0")} sebulan
              {" "}(sudah terpakai {rupiah(r.used ?? "0")}).
            </div>
          )}
          {r.status === "paid" && (
            <div style={{ fontSize: 13, color: KASBON_COLOR.paid }}>
              Dicairkan {r.paid_on ? periodText(r.paid_on, r.paid_on) : ""} ({r.via}){r.deduct_month ? ` · dipotong gaji ${r.deduct_month}` : ""}
            </div>
          )}
          {r.status === "rejected" && r.decision_note && <div style={{ fontSize: 13, color: "var(--danger)" }}>Ditolak: {r.decision_note}</div>}
        </div>
        <div className="kasbon-side" style={{ textAlign: "right" }}>
          <div style={{ color: KASBON_COLOR[r.status], fontWeight: 700, fontSize: 13 }}>{r.status_text}</div>
          {!mine && (
            <div className="kasbon-buttons" style={{ display: "flex", gap: 6, marginTop: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
              {r.can_approve && <button className="btn-rust" disabled={busy} style={btn} onClick={() => setOpen({ id: r.id, mode: "approve_pay" })}>
                <Check size={14} /> Setujui &amp; cairkan</button>}
              {r.can_approve && <button className="btn-ghost" disabled={busy} style={btn}
                onClick={() => setOpen({ id: r.id, mode: "approve" })}>Setujui saja</button>}
              {r.can_pay && <button className="btn-rust" disabled={busy} style={btn} onClick={() => setOpen({ id: r.id, mode: "pay" })}>
                <HandCoins size={14} /> Cairkan</button>}
              {r.can_reject && <button className="btn-ghost" disabled={busy} style={btn} onClick={() => setOpen({ id: r.id, mode: "reject" })}>
                <X size={14} /> Tolak</button>}
            </div>
          )}
        </div>
      </div>
      {mine === "approve_pay" && payForm(() => hrKasbonApi.decide(r.id, "approved", "", { paid_on: paidOn, via }, amountArg()),
                                         "Setujui & cairkan", true)}
      {mine === "approve" && (
        <div className="kasbon-form" style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap", marginTop: 8 }}>
          {amountField}
          <button className="btn-rust" disabled={busy || amountBad} style={btn}
                  onClick={() => act(() => hrKasbonApi.decide(r.id, "approved", "", undefined, amountArg()))}><Check size={14} /> Setujui</button>
          <button className="btn-ghost" disabled={busy} onClick={() => setOpen(null)} style={btn}>Batal</button>
          <span style={small}>Cairkan nanti, saat uangnya diserahkan.</span>
        </div>
      )}
      {mine === "pay" && payForm(() => hrKasbonApi.pay(r.id, paidOn, via), "Cairkan")}
      {mine === "reject" && (
        <div className="kasbon-form" style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginTop: 8 }}>
          <input className="input" value={note} maxLength={200} placeholder="Alasan ditolak (dibaca karyawan di HP)" style={{ flex: 1, minWidth: 240 }}
                 onChange={(e) => setNote(e.target.value)} />
          <button className="btn-rust" disabled={busy || note.trim().length < 2} style={btn}
                  onClick={() => act(() => hrKasbonApi.decide(r.id, "rejected", note.trim()))}>Tolak</button>
          <button className="btn-ghost" disabled={busy} onClick={() => setOpen(null)} style={btn}>Batal</button>
        </div>
      )}
    </div>
  );
}

export default function KasbonRequests({ onChanged }: { onChanged?: () => void }) {
  const [data, setData] = useState<HrKasbonList | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<Open>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(async () => {
    try { setData(await hrKasbonApi.list(showAll ? "all" : "open")); }
    catch (err) { setMsg({ ok: false, text: readErrors(err).summary }); }
  }, [showAll]);
  useEffect(() => { load(); }, [load]);

  const act = async (f: () => Promise<HrKasbonList>) => {
    setBusy(true); setMsg(null);
    try {
      const d = await f();
      setOpen(null);
      setMsg({ ok: true, text: d.message ?? "Tersimpan." });
      setData(showAll ? await hrKasbonApi.list("all") : d);
      onChanged?.();                                   // a hand-over adds a kasbon to the list below
    } catch (err) { setMsg({ ok: false, text: readErrors(err).summary }); }
    finally { setBusy(false); }
  };

  if (!data) return null;
  if (!data.rules.enabled && data.rows.length === 0 && !showAll) {
    return (
      <div style={{ ...small, marginBottom: 12 }}>
        Pengajuan kasbon dari HP: <b>belum dibuka</b>.{" "}
        <Link href="/dashboard/payroll/pengaturan" style={{ fontWeight: 600 }}>Atur di Pengaturan payroll →</Link>
      </div>
    );
  }

  return (
    <div className="card" style={{ marginBottom: 14, borderLeft: data.to_handle ? "4px solid var(--marigold)" : undefined }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
        <div>
          <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)" }}>
            Pengajuan dari HP {data.to_handle > 0 && <span style={{ background: "var(--marigold)", borderRadius: 999, padding: "1px 9px",
                                                                     fontSize: 13, marginLeft: 6 }}>{data.to_handle}</span>}
          </div>
          <div style={small}>
            Disetujui = belum dipotong. Dipotong dari gaji setelah <b>dicairkan</b> (uangnya diserahkan): masuk payroll bulan itu.
            {!data.rules.enabled && " Pengajuan baru sedang ditutup (Pengaturan payroll)."}
            {data.counts.atasan > 0 && ` ${data.counts.atasan} masih menunggu atasan.`}
          </div>
        </div>
        <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13.5 }}>
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Tampilkan yang sudah selesai
        </label>
      </div>
      {msg && <div role="status" className="kasbon-msg" style={{ fontSize: 13.5, fontWeight: 700, marginTop: 8, color: msg.ok ? "var(--workshop)" : "var(--danger)" }}>{msg.text}</div>}
      {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite", marginTop: 6 }} />}
      {data.rows.length === 0
        ? <div style={{ ...small, marginTop: 8 }}>Tidak ada pengajuan yang menunggu.</div>
        : data.rows.map((r) => <Row key={r.id} r={r} today={data.today} busy={busy} open={open} setOpen={setOpen} act={act} />)}
    </div>
  );
}
