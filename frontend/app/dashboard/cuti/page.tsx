"use client";
// =============================================================================
// /dashboard/cuti — Cuti & Izin for HR (G7, 28 Oct 2026).
//
//   Requests from the workers' phones wait for their site manager (mandor / atasan)
//   or HR. HR can decide any of them, cancel approved leave, see the doctor's
//   letter, and record a paper form (approved straight away).
//   G27-8: the form records a ½ hari too (cuti tahunan = paid, ½ day off the balance; izin tanpa upah = ½ day cut),
//   listed under the table with "Batalkan" (backend leave/half_day.py).
//   G33-3: a ½ hari asked on the phone is in the same list, to approve, reject or cancel like any request.
// =============================================================================
import { Employee, hrApi, readErrors } from "@/lib/api/hr";
import {
  AnnualBalance, CALENDAR_KINDS, HalfDayRow, HrLeaveList, Leave, LeaveKind, LeaveMc, LeaveTab, LEAVE_STATUS_STYLE,
  daysText, defaultEnd, hrLeaveApi, periodText,
} from "@/lib/api/leave";
import { AnnualEffect, JarLines, useAnnualPreview } from "@/components/AnnualLeft";              // G36-1
import PhoneLeave from "@/components/PhoneLeave";                                          // G34-2
import AnnualBalances from "@/components/AnnualBalances";                                  // G41c
import { dateTimeWIB, todayISO } from "@/lib/format";
import { useView } from "@/lib/useView";                                                  // G34-2
import { AlertTriangle, ChevronLeft, FilePlus2, Info, Loader2, Paperclip, Search, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/context/AuthContext";
import { isStaff } from "@/lib/staff";                                                        // G38-1
import { useAreaLevel } from "@/components/StaffReadOnly";                                  // G39-2

const TABS: { key: LeaveTab; label: string }[] = [
  { key: "pending", label: "Menunggu" },
  { key: "waiting_hr", label: "Cek surat dokter" },                     // G25-5b-1: shown when used
  { key: "approved", label: "Disetujui" }, { key: "rejected", label: "Ditolak" },
  { key: "cancelled", label: "Dibatalkan" }, { key: "all", label: "Semua" },
];

const overlay = { position: "fixed", inset: 0, background: "rgba(1,61,90,0.45)", zIndex: 50, display: "flex",
                  alignItems: "center", justifyContent: "center", padding: 16 } as const;

function Pill({ l }: { l: Leave }) {
  const s = LEAVE_STATUS_STYLE[l.status];
  return <span className="pill" style={{ background: s.bg, color: s.fg }}>{l.status_label}</span>;
}

// ── reject / cancel with a note ──
function NoteDialog({ leave, action, onClose, onDone }: {
  leave: Leave; action: "reject" | "cancel"; onClose: () => void; onDone: (msg: string) => void;
}) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    setBusy(true);
    try { await hrLeaveApi.decide(leave.id, action, note); onDone(`${leave.employee.full_name}: ${action === "reject" ? "ditolak" : "dibatalkan"}.`); }
    catch (err) { setError(readErrors(err).summary); setBusy(false); }
  };
  return (
    <div style={overlay} onClick={onClose}>
      <div className="card" style={{ width: 420, maxWidth: "100%", padding: 20 }} onClick={(e) => e.stopPropagation()}>
        <div style={{ fontSize: 17, fontWeight: 800, color: "var(--midnight)" }}>
          {action === "reject" ? "Tolak pengajuan" : "Batalkan cuti"}
        </div>
        <div style={{ fontSize: 13.5, color: "var(--steel)", margin: "4px 0 12px" }}>
          {leave.employee.full_name} · {leave.label} · {periodText(leave.start_date, leave.end_date)}
          {action === "cancel" && leave.status === "approved" ? (leave.half ? ". Hari itu kembali dihitung menurut tap dan aturan biasa." : ". Hari-hari itu kembali dihitung tidak hadir jika tidak absen.") : ""}
        </div>
        <textarea className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} style={{ width: "100%" }}
                  placeholder={action === "reject" ? "Alasan penolakan (wajib)" : "Catatan (boleh kosong)"} autoFocus />
        {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 14 }}>
          <button className="btn-ghost" onClick={onClose}>Kembali</button>
          <button className="btn-rust" disabled={busy || (action === "reject" && !note.trim())} onClick={go}
                  style={{ background: "var(--danger)" }}>
            {action === "reject" ? "Tolak" : "Batalkan cuti"}
          </button>
        </div>
      </div>
    </div>
  );
}

// ── the paper form ──
function PaperFormDialog({ data, onClose, onDone }: { data: HrLeaveList; onClose: () => void; onDone: (msg: string) => void }) {
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [employee, setEmployee] = useState("");
  const [balance, setBalance] = useState<AnnualBalance | null>(null);
  const [kind, setKind] = useState<LeaveKind>("annual");
  const [special, setSpecial] = useState("");
  const [start, setStart] = useState(todayISO());
  const [end, setEnd] = useState(todayISO());
  const [reason, setReason] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [half, setHalf] = useState(false);                                // G27-8: ½ hari (cuti tahunan / izin tanpa upah)
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<{ fields: Record<string, string>; summary: string } | null>(null);
  const canHalf = kind === "annual" || kind === "unpaid";
  const isHalf = half && canHalf;

  useEffect(() => { hrApi.employees().then((list) => setEmployees(list.filter((e) => e.status === "active"))).catch(() => {}); }, []);
  useEffect(() => {
    setBalance(null);
    if (employee) hrLeaveApi.balance(employee).then(setBalance).catch(() => {});
  }, [employee]);

  const effect = useAnnualPreview((s, e, h) => hrLeaveApi.preview(employee, s, e, h), !!employee && kind === "annual",
                                  start, isHalf ? start : end, isHalf, employee);                      // G36-1

  const save = async () => {
    setBusy(true);
    setErrors(null);
    if (isHalf) {                                                                           // G27-8
      try {
        const r = await hrLeaveApi.halfDay({ employee, date: start, kind: kind === "annual" ? "paid" : "unpaid", reason });
        onDone(r.message);
      } catch (err) {
        setErrors(readErrors(err));
        setBusy(false);
      }
      return;
    }
    try {
      const l = await hrLeaveApi.record(employee, {
        kind, special_reason: special, start_date: start, end_date: end < start ? start : end, reason,
        attachment: file ? { blob: file, name: file.name } : null,
      });
      const notes = l.notes ?? [];                                                         // G14-2.2
      onDone(`${l.employee.full_name}: ${l.label} ${periodText(l.start_date, l.end_date)} (${l.days} hari ${
        l.calendar_days ? "kalender" : "kerja"}) dicatat dan disetujui.${notes.length ? ` Catatan: ${notes.join(" ")}` : ""}`);
    } catch (err) {
      setErrors(readErrors(err));
      setBusy(false);
    }
  };

  const field = (name: string) => errors?.fields[name] &&
    <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors.fields[name]}</div>;

  return (
    <div style={overlay} onClick={onClose}>
      <div className="card" style={{ width: 520, maxWidth: "100%", padding: 22, maxHeight: "92vh", overflowY: "auto" }} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div style={{ fontSize: 18, fontWeight: 800, color: "var(--midnight)" }}>Catat formulir cuti</div>
          <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none" }}><X size={18} /></button>
        </div>
        <div style={{ fontSize: 13.5, color: "var(--steel)", margin: "4px 0 16px" }}>
          Dari formulir kertas yang sudah ditandatangani atasan. Langsung disetujui.
        </div>

        <label style={{ display: "block", marginBottom: 12 }}>
          <div className="label">Karyawan</div>
          <select className="input" value={employee} onChange={(e) => setEmployee(e.target.value)} style={{ width: "100%" }}>
            <option value="">Pilih karyawan…</option>
            {employees.map((e) => <option key={e.id} value={e.id}>{e.full_name} ({e.employee_no})</option>)}
          </select>
          {field("employee")}
        </label>

        <label style={{ display: "block", marginBottom: 12 }}>
          <div className="label">Jenis</div>
          <select className="input" value={kind} style={{ width: "100%" }}
                  onChange={(e) => {
                    const k = e.target.value as LeaveKind;
                    setKind(k);
                    if (CALENDAR_KINDS.includes(k)) setEnd(defaultEnd(k, start));      // G14-2
                  }}>
            {data.kinds.map((k) => <option key={k.value} value={k.value}>{k.value === "unpaid" ? "Izin tanpa upah (UL)" : `${k.label}${k.paid ? "" : " (tidak dibayar)"}`}</option>)}
          </select>
          {kind === "annual" && balance && (
            <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
              {balance.mode === "jar" && (balance.entitled > 0 || balance.needs_opening) ? <JarLines a={balance} />   /* G36-1 */
                : balance.zeroed_on ? `Sisa cuti tahunan ${balance.year}: 0 (aturan baru: mulai dari 0)`            /* G41c */
                : balance.long_rest_year ? `Tahun ${balance.year} ada istirahat panjang: tidak ada cuti tahunan (Pasal 118 ayat 4)`
                : balance.entitled > 0 ? `Sisa cuti tahunan ${balance.year}: ${String(balance.left).replace(".", ",")} dari ${balance.entitled} hari`
                                       : `Belum berhak cuti tahunan (mulai ${periodText(balance.from_date, balance.from_date)})`}
            </div>
          )}
          {/* G14-2: what the law gives, in one line */}
          {kind === "maternity" && (
            <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
              3 bulan dibayar penuh. Bisa diperpanjang sampai 6 bulan dengan surat dokter: bulan ke-4 penuh, bulan ke-5
              dan ke-6 dibayar {data.maternity_extension_pay ?? 75}%. Dihitung hari kalender.
            </div>
          )}
          {kind === "miscarry" && (
            <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
              1,5 bulan dibayar penuh, atau sesuai surat dokter / bidan. Dihitung hari kalender.
            </div>
          )}
          {kind === "long_rest" && balance?.long_rest && (
            <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
              {balance.long_rest.from_date
                ? `Sisa istirahat panjang ${balance.long_rest.left} dari ${balance.long_rest.days} hari kalender (berhak sejak ${
                    periodText(balance.long_rest.from_date, balance.long_rest.from_date)}). Tahun ini tidak ada cuti tahunan.`
                : `Belum berhak istirahat panjang (mulai ${balance.long_rest.next_date
                    ? periodText(balance.long_rest.next_date, balance.long_rest.next_date) : "-"}, setelah 5 tahun bekerja).`}
            </div>
          )}
        </label>

        {canHalf && (                                                                        /* G27-8 */
          <div style={{ marginBottom: 12 }}>
            <div className="label">Lama</div>
            <div style={{ display: "flex", gap: 6 }}>
              {[{ v: false, t: kind === "unpaid" ? "1 hari UL atau lebih" : "1 hari atau lebih" },
                { v: true, t: kind === "unpaid" ? "½ hari UL" : "½ hari" }].map((o) => (
                <button key={o.t} type="button" onClick={() => setHalf(o.v)} className={half === o.v ? "btn-rust" : "btn-ghost"}
                        style={{ padding: "6px 14px", fontSize: 13.5 }}>{o.t}</button>
              ))}
            </div>
            {isHalf && (
              <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
                {kind === "annual"
                  ? "Dibayar penuh, memakai ½ hari cuti tahunan. Terlambat / pulang cepat hari itu tidak dihitung."
                  : "Gaji dipotong ½ hari. Terlambat / pulang cepat hari itu tidak dihitung."}
              </div>
            )}
          </div>
        )}

        {kind === "special" && (
          <label style={{ display: "block", marginBottom: 12 }}>
            <div className="label">Alasan cuti khusus</div>
            <select className="input" value={special} onChange={(e) => setSpecial(e.target.value)} style={{ width: "100%" }}>
              <option value="">Pilih…</option>
              {data.special_reasons.map((r) => <option key={r.value} value={r.value}>{r.label} ({r.days} hari)</option>)}
            </select>
            {field("special_reason")}
          </label>
        )}

        <div style={{ display: "grid", gridTemplateColumns: isHalf ? "1fr" : "1fr 1fr", gap: 10, marginBottom: 12 }}>
          <label>
            <div className="label">{isHalf ? "Tanggal" : "Mulai"}</div>
            <input className="input" type="date" value={start} style={{ width: "100%" }}
                   onChange={(e) => {
                     const v = e.target.value;
                     setStart(v);
                     if (CALENDAR_KINDS.includes(kind)) setEnd(defaultEnd(kind, v));               // G14-2
                     else if (v > end) setEnd(v);
                   }} />
            {field("start_date")}
          </label>
          {!isHalf && (
            <label>
              <div className="label">Sampai</div>
              <input className="input" type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} style={{ width: "100%" }} />
              {field("end_date")}
            </label>
          )}
        </div>
        {kind === "annual" && <AnnualEffect p={effect} start={start} />}

        <label style={{ display: "block", marginBottom: 12 }}>
          <div className="label">{isHalf ? "Alasan (wajib)" : "Keterangan"}</div>
          <input className="input" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} style={{ width: "100%" }}
                 placeholder={isHalf ? "mis. Antar orang tua ke dokter" : undefined} />
        </label>

        {!isHalf && (
          <label style={{ display: "block", marginBottom: 4 }}>
            <div className="label">Lampiran (surat dokter / scan formulir, JPG/PNG/PDF, maks. 5 MB)</div>
            <input type="file" accept="image/*,application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            {field("attachment")}
          </label>
        )}

        {errors?.summary && (isHalf || !Object.keys(errors.fields).length) && (
          <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 10 }}>{errors.summary}</div>
        )}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 18 }}>
          <button className="btn-ghost" onClick={onClose}>Batal</button>
          <button className="btn-rust" disabled={busy || !employee || (kind === "special" && !special) || (isHalf && reason.trim().length < 2)}
                  onClick={save}>
            {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />} {isHalf ? "Simpan ½ hari" : "Simpan & setujui"}
          </button>
        </div>
      </div>
    </div>
  );
}

/** G27-8: the ½ days HR recorded this year, newest first, each with "Batalkan" (the day goes back to belum ditinjau). */
function HalfDays({ reload, onDone, onError }: { reload: number; onDone: (msg: string) => void; onError: (msg: string) => void }) {
  const [rows, setRows] = useState<HalfDayRow[] | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => {
    hrLeaveApi.halfDays().then((r) => { setRows(r.rows); setYear(r.year); }).catch(() => setRows([]));
  }, [reload]);
  if (!rows || rows.length === 0) return null;
  return (
    <div className="card" style={{ padding: 0, marginTop: 14 }}>
      <div style={{ padding: "12px 16px", fontWeight: 800, color: "var(--midnight)" }}>
        ½ hari {year} <span style={{ fontWeight: 400, color: "var(--steel)", fontSize: 13 }}>· cuti tahunan dibayar / izin tanpa upah (UL), dicatat HR atau disetujui dari HP</span>
      </div>
      <table className="data-table">
        <thead><tr><th>Karyawan</th><th>Jenis</th><th>Tanggal</th><th>Alasan</th><th>Oleh</th><th></th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td><div style={{ fontWeight: 600 }}>{r.employee.full_name}</div>
                <div className="mono" style={{ fontSize: 12, color: "var(--steel)" }}>{r.employee.employee_no}</div></td>
              <td>{r.label}{r.kind === "unpaid" && <div style={{ fontSize: 12, color: "var(--hazard-dark)" }}>potong ½ hari</div>}</td>
              <td style={{ whiteSpace: "nowrap" }}>{periodText(r.date, r.date)}</td>
              <td style={{ fontSize: 13, maxWidth: 280 }}>{r.reason || "-"}</td>
              <td style={{ fontSize: 12.5, color: "var(--steel)" }}>{r.decided_by || "-"}{r.phone && <div style={{ fontSize: 12 }}>dari HP</div>}</td>
              <td style={{ textAlign: "right" }}>
                {r.locked ? <span style={{ fontSize: 12, color: "var(--steel)" }}>payroll dikunci</span> : (
                  <button className="btn-ghost" disabled={busy === r.id} style={{ padding: "6px 12px", fontSize: 13 }}
                          onClick={async () => {
                            setBusy(r.id);
                            try { onDone((await hrLeaveApi.cancelHalfDay(r.id)).message); }
                            catch (err) { onError(readErrors(err).summary); }
                            finally { setBusy(null); }
                          }}>Batalkan</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AttachmentViewer({ leave, onClose }: { leave: Leave; onClose: () => void }) {
  const [file, setFile] = useState<{ url: string; isPdf: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let made: string | null = null;
    hrLeaveApi.attachment(leave.id).then((f) => { made = f.url; setFile(f); }).catch((err) => setError(readErrors(err).summary));
    return () => { if (made) URL.revokeObjectURL(made); };
  }, [leave.id]);
  return (
    <div style={overlay} onClick={onClose}>
      <div className="card" style={{ width: 760, maxWidth: "100%", padding: 14 }} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
          <div style={{ fontWeight: 700 }}>{leave.employee.full_name} · {leave.label} · {periodText(leave.start_date, leave.end_date)}</div>
          <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none" }}><X size={18} /></button>
        </div>
        {error && <div style={{ color: "var(--danger)" }}>{error}</div>}
        {!file && !error && <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />}
        {file && (file.isPdf
          ? <iframe src={file.url} title="Lampiran" style={{ width: "100%", height: "75vh", border: "none" }} />
          : <img src={file.url} alt="Lampiran" style={{ maxWidth: "100%", maxHeight: "75vh", display: "block", margin: "0 auto" }} />)}
      </div>
    </div>
  );
}

/** G34-2: on a phone first what waits, as cards with big buttons; the full list below stays one tap away. */
export default function CutiPage() {
  const phone = useView() === "phone";
  const [all, setAll] = useState(false);
  const [viewing, setViewing] = useState<Leave | null>(null);
  if (!phone) return <CutiTable />;
  if (all) {
    return (
      <>
        <button type="button" className="btn-ghost decide-wide" onClick={() => setAll(false)} style={{ margin: "0 0 14px" }}>
          <ChevronLeft size={17} /> Kembali ke yang menunggu
        </button>
        <CutiTable />
      </>
    );
  }
  return (
    <>
      <PhoneLeave onAll={() => setAll(true)} onView={setViewing} />
      {viewing && <AttachmentViewer leave={viewing} onClose={() => setViewing(null)} />}
    </>
  );
}

function CutiTable() {
  const staff = isStaff(useAuth().orgRole);                                                 // G38-1
  const [tab, setTab] = useState<LeaveTab>("pending");
  const [q, setQ] = useState("");
  const [data, setData] = useState<HrLeaveList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [noteFor, setNoteFor] = useState<{ leave: Leave; action: "reject" | "cancel" } | null>(null);
  const [paper, setPaper] = useState(false);
  const [viewing, setViewing] = useState<Leave | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [halfReload, setHalfReload] = useState(0);                                          // G27-8
  const [sisa, setSisa] = useState(false);                                                  // G41c: «Sisa cuti»
  // G39-2: the role decides: Cuti «Tidak» = only Sisa cuti; Sisa cuti «Tidak» = no tab; Catat formulir = «Ubah»
  const cutiLevel = useAreaLevel("cuti");
  const sisaOpen = useAreaLevel("sisa_cuti") !== "none";
  const rulesOpen = useAreaLevel("pengaturan_cuti") !== "none";
  const onlySisa = cutiLevel === "none";
  const showSisa = (sisa || onlySisa) && sisaOpen;

  const load = useCallback(async (t: LeaveTab, query: string) => {
    setLoading(true);
    try { setData(await hrLeaveApi.list(t, query)); setError(null); }
    catch (err) { setError(readErrors(err).summary); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => {
    if (onlySisa) { setLoading(false); return; }                                           // G39-2: not hers to read
    const timer = window.setTimeout(() => load(tab, q.trim()), q ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [tab, q, load, onlySisa]);

  const done = async (msg: string) => {
    setNoteFor(null); setPaper(false); setFlash(msg);
    setHalfReload((n) => n + 1);                                                             // G27-8
    await load(tab, q.trim());
  };

  const approve = async (l: Leave, mc: LeaveMc = "") => {
    setBusyId(l.id);
    try {
      const r = await hrLeaveApi.decide(l.id, "approve", "", mc);
      await done(`${l.employee.full_name}: ${r.label} disetujui${mc === "none" ? " — hari sakitnya tidak dibayar (UL)" : ""}.`);
    }
    catch (err) { setFlash(null); setError(readErrors(err).summary); }
    finally { setBusyId(null); }
  };
  // G25-5b-1: the doctor's letter came late (or was not there after all): change it on approved sick leave
  const changeMc = async (l: Leave, mc: LeaveMc) => {
    setBusyId(l.id);
    try {
      await hrLeaveApi.decide(l.id, "mc", "", mc);
      await done(`${l.employee.full_name}: ${mc === "ok" ? "surat dokter ada, hari sakit dibayar" : "tanpa surat dokter, hari sakit tidak dibayar (UL)"}. Hitung ulang payroll yang belum dikunci.`);
    }
    catch (err) { setFlash(null); setError(readErrors(err).summary); }
    finally { setBusyId(null); }
  };
  const checksMc = (l: Leave) => l.kind === "sick" && (!!data?.sick_needs_hr || !!l.waiting_hr || !!l.mc);

  return (
    <div>
      <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between", marginBottom: 14, gap: 12, flexWrap: "wrap" }}>
        <div>
          <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Cuti & Izin</h1>
          <p style={{ color: "var(--steel)", margin: 0, fontSize: 14, maxWidth: 640 }}>
            Pengajuan dari HP karyawan menunggu atasannya (mandor) atau HR. Cuti yang disetujui tampil di Absensi
            sebagai cuti, bukan tidak hadir.
            {data?.sick_needs_hr && " Sakit dari HP: setelah atasan setuju, HR memeriksa surat dokter asli (tanpa surat dokter = tidak dibayar)."}
          </p>
          {rulesOpen && <Link href="/dashboard/cuti/pengaturan" style={{ fontSize: 13.5, fontWeight: 600 }}>Pengaturan cuti →</Link>}{/* G38-3, G39-2 */}
        </div>
        {cutiLevel === "edit" && <button className="btn-rust" onClick={() => setPaper(true)} disabled={!data}
                style={{ display: "flex", alignItems: "center", gap: 6 }}><FilePlus2 size={16} /> Catat formulir</button>}
      </div>

      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginBottom: 12 }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {!onlySisa && TABS.filter((t) => t.key !== "waiting_hr" || data?.sick_needs_hr || (data?.counts.waiting_hr ?? 0) > 0).map((t) => {
            const on = !showSisa && tab === t.key;
            const n = data && t.key !== "all" ? (t.key === "waiting_hr" ? data.counts.waiting_hr ?? 0 : data.counts[t.key]) : null;
            return (
              <button key={t.key} onClick={() => { setSisa(false); setTab(t.key); }} style={{
                padding: "7px 14px", borderRadius: 999, fontSize: 13.5, fontWeight: 700, cursor: "pointer",
                border: on ? "1px solid var(--midnight)" : "1px solid var(--line)",
                background: on ? "var(--midnight)" : "#FFFFFF", color: on ? "#FFFFFF" : "var(--ink)",
              }}>
                {t.label}
                {n !== null && n > 0 && (
                  <span style={{ marginLeft: 6, padding: "0 7px", borderRadius: 999, fontSize: 12,
                                 background: t.key === "pending" || t.key === "waiting_hr" ? "var(--marigold)" : on ? "rgba(255,255,255,0.2)" : "var(--paper-2)",
                                 color: t.key === "pending" || t.key === "waiting_hr" ? "var(--midnight)" : "inherit" }}>{n}</span>
                )}
              </button>
            );
          })}
          {sisaOpen && <button onClick={() => setSisa(true)} style={{                                      /* G41c */
            padding: "7px 14px", borderRadius: 999, fontSize: 13.5, fontWeight: 700, cursor: "pointer",
            border: showSisa ? "1px solid var(--midnight)" : "1px solid var(--line)",
            background: showSisa ? "var(--midnight)" : "#FFFFFF", color: showSisa ? "#FFFFFF" : "var(--ink)",
          }}>Sisa cuti</button>}
        </div>
        <div style={{ position: "relative" }}>
          <Search size={15} style={{ position: "absolute", left: 10, top: 11, color: "var(--steel)" }} />
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cari nama / no. karyawan"
                 style={{ paddingLeft: 32, width: 240 }} />
        </div>
      </div>

      {flash && <div style={{ background: "var(--workshop-lt)", color: "var(--workshop)", padding: "10px 14px", borderRadius: 8,
                              fontWeight: 600, fontSize: 14, marginBottom: 12 }}>{flash}</div>}
      {error && <div className="card" style={{ color: "var(--danger)", marginBottom: 12 }}>{error}</div>}

      {showSisa ? <AnnualBalances q={q} /> : loading && !data ? (
        <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /></div>
      ) : data && data.requests.length === 0 ? (
        <div className="card" style={{ color: "var(--steel)", fontSize: 14 }}>
          {tab === "pending" ? "Tidak ada pengajuan yang menunggu."
            : tab === "waiting_hr" ? "Tidak ada sakit yang menunggu cek surat dokter." : "Belum ada data."}
        </div>
      ) : data && (
        <div className="card" style={{ padding: 0, opacity: loading ? 0.6 : 1 }}>
          <table className="data-table">
            <thead><tr><th>Karyawan</th><th>Jenis</th><th>Tanggal</th><th>Hari</th><th>Keterangan</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {data.requests.map((l) => (
                <tr key={l.id}>
                  <td><div style={{ fontWeight: 600 }}>{l.employee.full_name}</div>
                    <div className="mono" style={{ fontSize: 12, color: "var(--steel)" }}>{l.employee.employee_no}</div></td>
                  <td><div>{l.label}</div>
                    {!l.paid && <div style={{ fontSize: 12, color: "var(--hazard-dark)" }}>tidak dibayar</div>}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{periodText(l.start_date, l.end_date)}</td>
                  <td>{daysText(l)}{l.calendar_days && <div style={{ fontSize: 12, color: "var(--steel)" }}>hari kalender</div>}</td>
                  <td style={{ fontSize: 13, maxWidth: 260 }}>
                    {l.reason || <span style={{ color: "var(--steel)" }}>-</span>}
                    {l.has_attachment && (
                      <button onClick={() => setViewing(l)} style={{ display: "flex", alignItems: "center", gap: 4, background: "none",
                                                                     border: "none", color: "var(--rust)", padding: 0, marginTop: 4, fontSize: 13 }}>
                        <Paperclip size={13} /> Lihat lampiran
                      </button>
                    )}
                    {(l.notes ?? []).map((n) => (                                                  // G14-2
                      <div key={n} style={{ color: "#2563A8", fontSize: 12.5, marginTop: 4 }}>
                        <Info size={12} style={{ verticalAlign: "-1px" }} /> {n}
                      </div>
                    ))}
                    {l.sick_note_missing && (
                      <div style={{ color: "var(--hazard-dark)", fontSize: 12.5, marginTop: 4 }}>
                        <AlertTriangle size={12} style={{ verticalAlign: "-1px" }} /> Sakit &gt; 2 hari tanpa surat dokter
                      </div>
                    )}
                  </td>
                  <td>
                    <Pill l={l} />
                    <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 4 }}>
                      {l.status === "pending"
                        ? (l.waiting_hr ? `Disetujui ${l.supervisor_ok_by ?? "atasan"}${l.supervisor_ok_at ? ` · ${dateTimeWIB(l.supervisor_ok_at)}` : ""}`
                                        : `Menunggu ${l.approver ?? "HR"}`)
                        : `${l.decided_by ?? ""}${l.decided_at ? ` · ${dateTimeWIB(l.decided_at)}` : ""}`}
                    </div>
                    {l.status === "approved" && l.kind === "sick" && l.mc && (                       /* G25-5b-1 */
                      <div style={{ fontSize: 12, color: l.mc === "none" ? "var(--hazard-dark)" : "var(--workshop)" }}>{l.mc_label}</div>
                    )}
                    {l.source === "form" && <div style={{ fontSize: 12, color: "var(--steel)" }}>Formulir kertas</div>}
                    {l.decision_note && l.status !== "pending" && (
                      <div style={{ fontSize: 12, color: "var(--ink-soft)" }}>&ldquo;{l.decision_note}&rdquo;</div>
                    )}
                  </td>
                  <td style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                    {l.status === "pending" && !checksMc(l) && (
                      <>
                        <button className="btn-ghost" onClick={() => setNoteFor({ leave: l, action: "reject" })}
                                style={{ padding: "6px 12px", fontSize: 13, marginRight: 6 }}>Tolak</button>
                        <button className="btn-rust" disabled={busyId === l.id} onClick={() => approve(l)}
                                style={{ padding: "6px 12px", fontSize: 13 }}>Setujui</button>
                      </>
                    )}
                    {l.status === "pending" && checksMc(l) && (                                     /* G25-5b-1 */
                      <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-end" }}>
                        <button className="btn-rust" disabled={busyId === l.id} onClick={() => approve(l, "ok")}
                                style={{ padding: "6px 12px", fontSize: 13 }}>Setujui · surat dokter ada</button>
                        <button className="btn-ghost" disabled={busyId === l.id} onClick={() => approve(l, "none")}
                                style={{ padding: "6px 12px", fontSize: 13, color: "var(--hazard-dark)" }}>Setujui · tanpa surat dokter (UL)</button>
                        <button className="btn-ghost" onClick={() => setNoteFor({ leave: l, action: "reject" })}
                                style={{ padding: "6px 12px", fontSize: 13 }}>Tolak</button>
                      </div>
                    )}
                    {l.status === "approved" && (
                      <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-end" }}>
                        <button className="btn-ghost" onClick={() => setNoteFor({ leave: l, action: "cancel" })}
                                style={{ padding: "6px 12px", fontSize: 13 }}>Batalkan</button>
                        {checksMc(l) && (                                                               /* G25-5b-1 */
                          <button className="btn-ghost" disabled={busyId === l.id} onClick={() => changeMc(l, l.mc === "none" ? "ok" : "none")}
                                  style={{ padding: "4px 10px", fontSize: 12.5 }}>
                            {l.mc === "none" ? "Surat dokter sudah ada" : "Tandai tanpa surat dokter"}</button>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!showSisa && !onlySisa && <HalfDays reload={halfReload} onDone={done} onError={(m) => { setFlash(null); setError(m); }} />}

      {noteFor && <NoteDialog leave={noteFor.leave} action={noteFor.action} onClose={() => setNoteFor(null)} onDone={done} />}
      {paper && data && <PaperFormDialog data={data} onClose={() => setPaper(false)} onDone={done} />}
      {viewing && <AttachmentViewer leave={viewing} onClose={() => setViewing(null)} />}
    </div>
  );
}
