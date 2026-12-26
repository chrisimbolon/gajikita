"use client";
// =============================================================================
// === frontend/components/Contracts.tsx ===
// G43-3b (26 Des 2026): kontrak & masa percobaan on screen (backend G43-3a). Design kontrak_pengingat_rancangan.png.
//   ContractsCard   Ringkasan: «Kontrak & masa percobaan · perlu diputuskan» (red = past and not decided, amber =
//                   contract soon, blue = masa percobaan soon). Shown when the company switched it on and someone
//                   is on the list; a staff role reads it without buttons.
//   DecisionDialog  Perpanjang / Jadikan tetap / Tidak diperpanjang / Lolos / Tidak lolos. «Tidak diperpanjang»
//                   fills Tanggal keluar and goes on to Hak akhir (uang kompensasi, «Kontrak (PKWT) berakhir»).
//   ContractBox     Karyawan: «Riwayat kontrak», the law warnings, the latest step with «Batalkan».
// SeeGaji reminds, HR decides: nothing changes until HR presses a button here.
// =============================================================================
import { readErrors, type Employee } from "@/lib/api/hr";
import {
  contractsApi, dayText, endAfterMonths, nextDay, whenText, type ContractAction, type ContractRow, type ContractsDue,
} from "@/lib/api/contracts";
import { todayISO } from "@/lib/format";
import { AlertTriangle, Loader2, Undo2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

const LEVEL = {
  late: { line: "var(--danger)", bg: "var(--danger-light)", ink: "var(--danger)" },
  soon: { line: "var(--marigold)", bg: "var(--hazard-light)", ink: "var(--marigold-ink)" },
  probation: { line: "var(--action)", bg: "var(--info-soft)", ink: "var(--action)" },
} as const;
const small = { padding: "6px 11px", fontSize: 12.5 } as const;
const dangerBtn = { ...small, color: "var(--danger)", borderColor: "#F1B9B3" } as const;

export interface DecisionTarget {
  id: string; name: string; kind: "contract" | "probation"; date: string | null; term_no?: number | null; total?: string;
}
type Choice = Exclude<ContractAction, "undo">;
const TITLES: Record<Choice, string> = {
  extend: "Perpanjang kontrak", permanent: "Jadikan karyawan tetap", end: "Tidak diperpanjang",
  probation_pass: "Lolos masa percobaan", probation_fail: "Tidak lolos masa percobaan",
};

// ── Ringkasan ──
export function ContractsCard() {
  const [data, setData] = useState<ContractsDue | null>(null);
  const [open, setOpen] = useState<{ row: ContractRow; action: Choice } | null>(null);
  const [done, setDone] = useState<{ text: string; finalPay?: string } | null>(null);
  const load = useCallback(() => {
    contractsApi.due().then(setData).catch(() => setData(null));        // a role without «Detail karyawan»: no card
  }, []);
  useEffect(() => { load(); }, [load]);

  if (!data || !data.enabled || (data.rows.length === 0 && !done)) return null;
  const people = new Set(data.rows.map((r) => r.id)).size;
  return (
    <div style={{ background: "#FFFFFF", border: "1px solid #D5E0E8", borderRadius: 16, padding: "16px 18px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
        <div style={{ fontSize: 17, fontWeight: 800, color: "var(--midnight)" }}>Kontrak & masa percobaan · perlu diputuskan</div>
        <div style={{ fontSize: 13, color: "var(--steel)" }}>
          {people} orang · kontrak {data.contract_days} hari, masa percobaan {data.probation_days} hari ke depan
        </div>
      </div>
      {done && (
        <div style={{ marginTop: 8, fontSize: 13.5, fontWeight: 700, color: "var(--workshop)" }}>
          {done.text}{" "}
          {done.finalPay && <Link href={`/dashboard/karyawan/hak-akhir?id=${done.finalPay}`}>Buka Hak akhir karyawan →</Link>}
        </div>
      )}
      {data.rows.map((r) => (
        <ContractLine key={`${r.id}-${r.kind}`} row={r} canDecide={data.can_decide} onPick={(action) => setOpen({ row: r, action })} />
      ))}
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 10, lineHeight: 1.5 }}>
        Merah = sudah lewat, belum diputuskan. Kuning = kontrak segera habis. Biru = masa percobaan segera selesai.
        {data.can_decide ? " Tidak ada yang berubah sebelum Anda memilih." : " Yang memutuskan HR."}
      </div>
      {open && (
        <DecisionDialog target={{ id: open.row.id, name: open.row.name, kind: open.row.kind, date: open.row.date,
                                  term_no: open.row.term_no, total: open.row.total }}
                        action={open.action} onClose={() => setOpen(null)}
                        onDone={(text, emp, finalPay) => { setOpen(null); setDone({ text, finalPay }); load(); void emp; }} />
      )}
    </div>
  );
}

function ContractLine({ row, canDecide, onPick }: { row: ContractRow; canDecide: boolean; onPick: (a: Choice) => void }) {
  const c = row.level === "late" ? LEVEL.late : row.kind === "probation" ? LEVEL.probation : LEVEL.soon;
  const sub = row.kind === "contract"
    ? `Kontrak (PKWT) · kontrak ke-${row.term_no ?? 1}${row.total ? ` · ${row.total}` : ""}`
    : `Masa percobaan${row.join_date ? ` · masuk ${dayText(row.join_date)}` : ""}`;
  return (
    <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap", padding: "11px 12px", marginTop: 8,
                  borderRadius: 11, background: c.bg, borderLeft: `4px solid ${c.line}` }}>
      <div style={{ flex: "1 1 220px", minWidth: 0 }}>
        <div style={{ fontWeight: 800, fontSize: 14.5 }}>{row.name}{row.position ? ` · ${row.position}` : ""}</div>
        <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 2 }}>
          {sub}{row.level === "late" ? " · masih tercatat bekerja" : ""}
        </div>
      </div>
      <div style={{ textAlign: "right", minWidth: 118 }}>
        <div className="mono" style={{ fontWeight: 800, fontSize: 13.5, color: c.ink }}>{dayText(row.date)}</div>
        <div style={{ fontSize: 12, color: "var(--steel)" }}>
          {row.kind === "contract" ? "kontrak habis" : "percobaan selesai"} · {whenText(row.days)}
        </div>
      </div>
      {canDecide && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
          {row.kind === "contract" ? (<>
            <button className="btn-rust" style={small} onClick={() => onPick("extend")}>Perpanjang</button>
            <button className="btn-ghost" style={small} onClick={() => onPick("permanent")}>Jadikan tetap</button>
            <button className="btn-ghost" style={dangerBtn} onClick={() => onPick("end")}>Tidak diperpanjang</button>
          </>) : (<>
            <button className="btn-rust" style={small} onClick={() => onPick("probation_pass")}>Lolos</button>
            <button className="btn-ghost" style={dangerBtn} onClick={() => onPick("probation_fail")}>Tidak lolos</button>
          </>)}
        </div>
      )}
    </div>
  );
}

// ── the decision ──
export function DecisionDialog({ target, action, onClose, onDone }: {
  target: DecisionTarget; action: Choice; onClose: () => void;
  onDone: (message: string, employee: Employee, finalPayEmployee?: string) => void;
}) {
  const afterEnd = target.date ? nextDay(target.date) : todayISO();
  const [start, setStart] = useState(afterEnd);
  const [end, setEnd] = useState(target.date ? endAfterMonths(afterEnd, 12) : "");
  const [lastDay, setLastDay] = useState(action === "end" ? (target.date ?? todayISO()) : action === "probation_fail" ? todayISO() : "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true); setError(null);
    const body = action === "extend" ? { start, end, note } : action === "permanent" ? { start, note }
      : action === "end" || action === "probation_fail" ? { last_day: lastDay, note } : { note };
    try {
      const r = await contractsApi.decide(target.id, action, body);
      const warned = r.warnings.map((w) => `Perhatian: ${w.text}`).join(" ");     // e.g. past the 5-year limit
      onDone(warned ? `${r.message} ${warned}` : r.message, r.employee, r.next?.final_pay?.employee);
    } catch (err) {
      setError(readErrors(err).summary || "Belum tersimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  };

  const nextTerm = (target.term_no ?? 1) + 1;
  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(1,61,90,0.45)", zIndex: 50, display: "flex", alignItems: "center",
                  justifyContent: "center", padding: 16 }} onClick={onClose}>
      <div className="card" style={{ width: 460, maxWidth: "100%", maxHeight: "92vh", overflowY: "auto", padding: 20 }}
           onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
          <div style={{ fontSize: 17, fontWeight: 800, color: "var(--midnight)" }}>{TITLES[action]} · {target.name}</div>
          <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
        </div>

        {action === "extend" && (<>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 12 }}>
            <div><label className="label">Kontrak ke-{nextTerm} mulai</label>
              <input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></div>
            <div><label className="label">Sampai</label>
              <input className="input" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></div>
          </div>
          <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
            {[[6, "6 bulan"], [12, "1 tahun"], [24, "2 tahun"]].map(([n, label]) => (
              <button key={label} className="btn-ghost" style={small} disabled={!start}
                      onClick={() => setEnd(endAfterMonths(start, n as number))}>{label}</button>
            ))}
          </div>
        </>)}

        {action === "permanent" && (<>
          <label className="label" style={{ marginTop: 12 }}>Tetap (PKWTT) mulai</label>
          <input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 6, lineHeight: 1.5 }}>
            «Kontrak sampai» dikosongkan; riwayat kontrak tetap tersimpan.
          </div>
        </>)}

        {(action === "end" || action === "probation_fail") && (<>
          <label className="label" style={{ marginTop: 12 }}>Hari terakhir bekerja</label>
          <input className="input" type="date" value={lastDay} onChange={(e) => setLastDay(e.target.value)} />
          <div style={{ fontSize: 13, lineHeight: 1.55, marginTop: 8 }}>
            Mengisi <b>Tanggal keluar</b>. Payroll menghitung sampai tanggal ini.
          </div>
          {action === "end" && (
            <div style={{ background: "var(--info-soft)", border: "1px solid var(--info-line)", borderRadius: 10, padding: "9px 11px",
                          marginTop: 8, fontSize: 12.8, lineHeight: 1.5 }}>
              Berikutnya: <b>Hak akhir karyawan</b>, dengan alasan «Kontrak (PKWT) berakhir»; uang kompensasi dihitung di sana.
            </div>
          )}
        </>)}

        {action === "probation_pass" && (
          <div style={{ fontSize: 13.5, lineHeight: 1.55, marginTop: 12 }}>
            Masa percobaan {target.date ? `sampai ${dayText(target.date)} ` : ""}dinyatakan lolos. Hilang dari daftar pengingat.
          </div>
        )}

        <label className="label" style={{ marginTop: 12 }}>Catatan (no. surat, boleh kosong)</label>
        <input className="input" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)}
               placeholder={action === "extend" ? "PKWT/2027/014" : ""} />

        {error && <div style={{ color: "var(--danger)", fontSize: 13, fontWeight: 600, marginTop: 10 }}>{error}</div>}
        <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
          <button className="btn-rust" onClick={submit} disabled={busy}>
            {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />}
            {action === "extend" ? "Simpan perpanjangan" : action === "end" ? "Simpan & lanjut ke Hak akhir"
              : action === "permanent" ? "Jadikan tetap" : action === "probation_pass" ? "Ya, lolos" : "Simpan"}
          </button>
          <button className="btn-ghost" onClick={onClose}>Batal</button>
        </div>
      </div>
    </div>
  );
}

// ── Karyawan ──
export function ContractBox({ employee, canDecide, onDecided }: {
  employee: Employee; canDecide: boolean; onDecided: (e: Employee, message: string) => void;
}) {
  const info = employee.contract;
  const [open, setOpen] = useState<Choice | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; finalPay?: string } | null>(null);
  if (!info) return null;
  const active = employee.status === "active" && !employee.end_date;
  const pkwt = employee.employment_type === "pkwt";
  const probation = !!employee.probation_end_date && !employee.probation_result;
  const last = info.steps[info.steps.length - 1];
  const show = info.terms.length > 0 || info.warnings.length > 0 || info.steps.length > 0;
  if (!show && !(canDecide && active && (pkwt || probation))) return null;

  const undo = async () => {
    if (!last || !window.confirm(`Batalkan «${last.label.toLowerCase()}»? Data kembali seperti sebelum langkah itu.`)) return;
    setBusy(true); setMsg(null);
    try {
      const r = await contractsApi.decide(employee.id, "undo");
      setMsg({ ok: true, text: r.message });
      onDecided(r.employee, r.message);
    } catch (err) {
      setMsg({ ok: false, text: readErrors(err).summary });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ marginBottom: 12 }}>
      {info.terms.length > 0 && (
        <div style={{ background: "var(--info-soft)", border: "1px solid var(--info-line)", borderRadius: 10, padding: "10px 12px",
                      fontSize: 13, lineHeight: 1.6 }}>
          <b>Riwayat kontrak</b>
          {info.terms.map((t) => (
            <div key={t.no}>{t.no} · {dayText(t.start)} – {t.end ? dayText(t.end) : "(belum diisi)"}{t.text ? ` · ${t.text}` : ""}</div>
          ))}
          {info.total && <div style={{ color: "var(--steel)" }}>Total PKWT: {info.total} (PP 35/2021 Pasal 8).</div>}
        </div>
      )}
      {info.warnings.length > 0 && (
        <div style={{ background: "var(--hazard-light)", border: "1px solid #F3D29B", borderRadius: 10, padding: "9px 12px", marginTop: 8,
                      fontSize: 12.8, lineHeight: 1.5, color: "var(--marigold-ink)" }}>
          <AlertTriangle size={13} style={{ verticalAlign: "-2px" }} /> <b>Cek aturan (peringatan saja):</b>
          {info.warnings.map((w) => <div key={w.code}>• {w.text}</div>)}
        </div>
      )}
      {last && (
        <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 8, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span>Terakhir: {last.label}{last.start ? ` mulai ${dayText(last.start)}` : ""}{last.end ? ` sampai ${dayText(last.end)}` : ""}
            {last.note ? ` · ${last.note}` : ""} · {last.by || "HR"}</span>
          {canDecide && info.can_undo && (
            <button className="btn-ghost" style={small} onClick={undo} disabled={busy}><Undo2 size={13} style={{ verticalAlign: "-2px" }} /> Batalkan</button>
          )}
        </div>
      )}
      {canDecide && active && pkwt && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
          <button className="btn-ghost" style={small} onClick={() => setOpen("extend")}>Perpanjang</button>
          <button className="btn-ghost" style={small} onClick={() => setOpen("permanent")}>Jadikan tetap</button>
          <button className="btn-ghost" style={dangerBtn} onClick={() => setOpen("end")}>Tidak diperpanjang</button>
        </div>
      )}
      {canDecide && active && probation && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginTop: 8, fontSize: 12.5 }}>
          <span style={{ color: "var(--steel)" }}>Masa percobaan sampai {dayText(employee.probation_end_date)}:</span>
          <button className="btn-ghost" style={small} onClick={() => setOpen("probation_pass")}>Lolos</button>
          <button className="btn-ghost" style={dangerBtn} onClick={() => setOpen("probation_fail")}>Tidak lolos</button>
        </div>
      )}
      {msg && (
        <div style={{ marginTop: 6, fontSize: 13, fontWeight: 600, color: msg.ok ? "var(--workshop)" : "var(--danger)" }}>
          {msg.text}{" "}
          {msg.finalPay && <Link href={`/dashboard/karyawan/hak-akhir?id=${msg.finalPay}`}>Buka Hak akhir karyawan →</Link>}
        </div>
      )}
      {open && (
        <DecisionDialog target={{ id: employee.id, name: employee.full_name,
                                  kind: open.startsWith("probation") ? "probation" : "contract",
                                  date: open.startsWith("probation") ? employee.probation_end_date : employee.contract_end_date ?? null,
                                  term_no: info.term_no, total: info.total }}
                        action={open} onClose={() => setOpen(null)}
                        onDone={(text, emp, finalPay) => { setOpen(null); setMsg({ ok: true, text, finalPay }); onDecided(emp, text); }} />
      )}
    </div>
  );
}
