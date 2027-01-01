"use client";
// =============================================================================
// /dashboard/karyawan — HR's Employees page (G2b, 27 Oct 2026).
// List + search on the left; a panel on the right to add or edit one
// employee and to turn on their phone + PIN login.
// G38-1 (22 Des 2026): a Staf HR (tanpa uang) sees the same page without money: no wage column, no pay / BPJS / tax /
// bank / NIK / NPWP fields, no Excel import, no PIN on screen (only "Kirim PIN ke email"), no Ringkasan or Hak akhir.
// A new person they add has no wage yet ("Upah belum diisi", for HR). The server refuses all of it anyway.
// =============================================================================
import {
  EMPLOYMENT_TYPE_LABEL, Employee, EmployeeInput, MEAL_RULE_OPTIONS, PAY_TYPE_LABEL, PTKP_OPTIONS, Shift, Site, hrApi, readErrors,
} from "@/lib/api/hr";
import { BulkPhoneResult } from "@/lib/api/hr";                                          // G25-0
import PinSlips from "@/components/PinSlips";                                            // G25-0
import { hhmm, rupiah, todayISO } from "@/lib/format";
import { useView } from "@/lib/useView";                                               // G34-1
import EmployeeImport from "@/components/EmployeeImportWizard";     // G9d: template or the company's own file
import { MAIN_MACHINE_NAME, Machine, machineApi } from "@/lib/api/machines";   // G12f.1b
import ExemptionCard from "@/components/ExemptionCard";                         // G12i
import { FileSpreadsheet, KeyRound, Loader2, Mail, Plus, Save, Search, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { nextEmployeeNo } from "@/lib/employeeNo";                                          // G48b
import Link from "next/link";                                                       // G16-4
import { ringkasanHref } from "@/lib/api/ringkasan";                                // G21-2
import { useAuth } from "@/context/AuthContext";
import { isStaff } from "@/lib/staff";                                              // G38-1
import { ReadOnly, useAreaLevel } from "@/components/StaffReadOnly";                 // G39-2
import { ContractBox } from "@/components/Contracts";                               // G43-3b
import { dayText } from "@/lib/api/contracts";

// G38-1: the only fields a Staf HR sends (backend STAFF_FIELDS minus the read-only ones)
const STAFF_KEYS = ["employee_no", "full_name", "position", "gender", "join_date", "employment_type", "phone",
                    "fingerprint_id", "probation_end_date", "sites", "default_site", "default_shift", "mandor"] as const;
/** G38-1: the wage is still empty — HR has to fill it in before payroll. */
const payMissing = (e: Employee) => e.status === "active" && (e.pay_missing ?? Number(e.base_rate || 0) <= 0);

type Form = Omit<EmployeeInput, "end_date" | "probation_end_date" | "contract_end_date">
  & { end_date: string; probation_end_date: string; contract_end_date: string };                    // G43-3b
// G17-8.1: someone with a Tanggal keluar in the past has left, even while the status still says Aktif
const hasLeft = (e: { status: string; end_date: string | null }) => e.status === "resigned" || (!!e.end_date && e.end_date < todayISO());

// G54 (1 Jan 2027): the list opens on the people who work here; who left is one click (or a search) away. A person
// moves to «Sudah keluar» the day after their Tanggal keluar. Payroll has its own rule: the period they worked in.
type Tab = "active" | "left" | "all";

// G9e: how money and NPWP read in the form (stored as plain digits)
const RP = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });
function moneyText(value: string): string {
  if (value === "" || value == null) return "";
  const n = Math.trunc(Number(value));
  return Number.isFinite(n) ? RP.format(n) : value;
}
/** 15 digits -> 12.345.678.9-012.345 (the old NPWP); 16 digits (NIK as NPWP) stay as they are. */
function npwpText(value: string): string {
  const d = (value ?? "").replace(/\D/g, "");
  if (d.length !== 15) return d;
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}.${d.slice(8, 9)}-${d.slice(9, 12)}.${d.slice(12)}`;
}

const blank = (): Form => ({
  employee_no: "", full_name: "", position: "", fingerprint_id: "", probation_end_date: "", contract_end_date: "", nik: "", npwp: "", ptkp_status: "TK/0", gender: "", ptkp_checked: false, join_date: todayISO(), end_date: "",
  employment_type: "pkwtt", pay_type: "monthly", base_rate: "0", fixed_allowance: "0", overtime_eligible: true, overtime_or_incentive: false, bpjs_tk_enrolled: true, meal_rule: "",
  jht_by_company: false, pph21_by_company: false, pph21_gross_up: true, attendance_bonus: "0", bpjs_wage: null, jp_enrolled: false,                       // G13-3
  bank_name: "", bank_account_no: "",
  bank_account_name: "", bpjs_kesehatan_no: "", bpjs_tk_no: "", phone: "", sites: [], default_site: null,
  default_shift: null, mandor: null, status: "active",
  email: "",                                                                                        // G31-1
});

const fromEmployee = (e: Employee): Form => ({
  employee_no: e.employee_no, full_name: e.full_name, position: e.position, fingerprint_id: e.fingerprint_id,
  probation_end_date: e.probation_end_date ?? "", contract_end_date: e.contract_end_date ?? "", nik: e.nik, npwp: e.npwp, ptkp_status: e.ptkp_status, gender: e.gender ?? "", ptkp_checked: !!e.ptkp_checked,
  join_date: e.join_date, end_date: e.end_date ?? "", employment_type: e.employment_type, pay_type: e.pay_type,
  base_rate: e.base_rate, fixed_allowance: e.fixed_allowance, overtime_eligible: e.overtime_eligible,
  overtime_or_incentive: !!e.overtime_or_incentive,                                                // G25-1
  bpjs_tk_enrolled: e.bpjs_tk_enrolled, meal_rule: e.meal_rule ?? "",
  jht_by_company: !!e.jht_by_company, pph21_by_company: !!e.pph21_by_company, pph21_gross_up: e.pph21_gross_up ?? true, attendance_bonus: e.attendance_bonus ?? "0",
  bpjs_wage: e.bpjs_wage ?? null, jp_enrolled: !!e.jp_enrolled,                                   // G16-1
  bank_name: e.bank_name, bank_account_no: e.bank_account_no,
  bank_account_name: e.bank_account_name, bpjs_kesehatan_no: e.bpjs_kesehatan_no, bpjs_tk_no: e.bpjs_tk_no,
  phone: e.phone, sites: e.sites.map(String), default_site: e.default_site, default_shift: e.default_shift,
  mandor: e.mandor, status: e.status,
  email: e.email ?? "",                                                                             // G31-1
});

function loginPill(e: Employee) {
  if (!e.has_login) return <span className="pill" style={{ background: "var(--paper-2)", color: "var(--steel)" }}>Belum</span>;
  if (e.login_locked) return <span className="pill due"><span className="dot" />Terkunci</span>;
  if (e.must_change_pin) return <span className="pill soon"><span className="dot" />PIN baru</span>;
  return <span className="pill ok"><span className="dot" />Aktif</span>;
}

export default function KaryawanPage() {
  const staff = isStaff(useAuth().orgRole);                                        // G38-1
  // G39-2: «Detail karyawan» of the role: Tidak = the list only (a name opens nothing, no «Tambah»), Lihat = the
  // panel read-only, Ubah = as before (HR: always Ubah)
  const detail = useAreaLevel("karyawan_detail");
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [shifts, setShifts] = useState<Shift[]>([]);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<Tab>("active");                                    // G54
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Employee | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const [machines, setMachines] = useState<Machine[]>([]);       // G12f.1b: fingerprint machines besides Mesin utama
  const [picked, setPicked] = useState<Set<string>>(new Set());     // G25-0: people ticked for a bulk action
  const [slips, setSlips] = useState<BulkPhoneResult | null>(null);  // G25-0: PINs shown once

  const load = useCallback(async () => {
    try {
      const [e, s, sh] = await Promise.all([hrApi.employees(), hrApi.sites(), hrApi.shifts()]);
      setEmployees(e); setSites(s); setShifts(sh); setPageError(null);
      machineApi.list().then((l) => setMachines(l.machines)).catch(() => setMachines([]));
    } catch (err) {
      setPageError(readErrors(err).summary);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const siteName = useMemo(() => Object.fromEntries(sites.map((s) => [s.id, s.name])), [sites]);
  const empName = useMemo(() => Object.fromEntries(employees.map((e) => [e.id, e.full_name])), [employees]);   // G25-0
  const togglePick = (id: string) => setPicked((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const left = employees.filter(hasLeft).length;
  const activeCount = employees.length - left;
  const view: Tab = left > 0 ? tab : "active";              // G54: nobody has left = no tabs, the page as it was
  const searching = q.trim() !== "";
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return view === "all" ? employees : employees.filter((e) => hasLeft(e) === (view === "left"));
    // G54: a search always looks at everybody, so somebody who left is never "gone"
    return employees.filter((e) => e.full_name.toLowerCase().includes(t) || e.employee_no.toLowerCase().includes(t)
      || e.phone.includes(t));
  }, [employees, q, view]);

  const onSaved = (emp: Employee) => {
    setEmployees((cur) => {
      const rest = cur.filter((e) => e.id !== emp.id);
      return [...rest, emp].sort((a, b) => a.full_name.localeCompare(b.full_name));
    });
    setEditing(emp);
  };

  const phone = useView() === "phone";
  const short = !!editing || phone;                  // G34-1: no room (and no pay) in the list on a phone
  return (
    <div>
      <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between", marginBottom: 18, gap: 12, flexWrap: "wrap" }}>
        <div>
          <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Karyawan</h1>
          <p style={{ color: "var(--steel)", margin: 0, fontSize: 14 }}>
            {activeCount} karyawan aktif
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {!staff && (
            <button className="btn-ghost" onClick={() => setImporting(true)} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <FileSpreadsheet size={16} /> Import Excel
            </button>
          )}
          {detail === "edit" && <button className="btn-rust" onClick={() => setEditing("new")}><Plus size={16} /> Tambah Karyawan</button>}
        </div>
      </div>

      {pageError && <div className="card" style={{ color: "var(--danger)", marginBottom: 16 }}>{pageError}</div>}
      {importing && <EmployeeImport onClose={() => setImporting(false)} onDone={() => { setEditing(null); load(); }} />}
      {slips && <PinSlips result={slips} onClose={() => setSlips(null)} />}

      <div className={editing ? "split" : undefined} style={{ display: "grid", gridTemplateColumns: editing ? "minmax(0, 1fr) 440px" : "1fr", gap: 18, alignItems: "start" }}>
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: 14, borderBottom: "1px solid var(--line)", display: "flex", alignItems: "center", gap: 8 }}>
            <Search size={16} style={{ color: "var(--steel)" }} />
            <input className="input" style={{ border: "none", background: "transparent", padding: 4 }}
                   placeholder="Cari nama, no. karyawan atau no. HP" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {left > 0 && (                                                                   /* G54 */
            <div style={{ padding: "10px 14px", borderBottom: "1px solid var(--line)", display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              {([["active", "Aktif", activeCount], ["left", "Sudah keluar", left], ["all", "Semua", employees.length]] as const).map(([key, label, count]) => {
                const on = !searching && view === key;
                return (
                  <button key={key} type="button" className="pill" aria-pressed={on}
                          onClick={() => { setTab(key); setQ(""); setPicked(new Set()); }}   /* never act on people out of sight */
                          style={{ border: `1px solid ${on ? "var(--midnight)" : "var(--line)"}`, cursor: "pointer", fontSize: 13, padding: "5px 12px",
                                   background: on ? "var(--midnight)" : "transparent", color: on ? "#fff" : "var(--ink)" }}>
                    {label} ({count})
                  </button>
                );
              })}
              {searching && <span style={{ fontSize: 12.5, color: "var(--steel)" }}>Mencari di semua karyawan, juga yang sudah keluar.</span>}
            </div>
          )}
          {picked.size > 0 && detail === "edit" && (
            <BulkBar picked={picked} employees={employees} onClear={() => setPicked(new Set())} onDone={load} onSlips={setSlips} staff={staff} />
          )}
          {loading ? (
            <div style={{ padding: 30, textAlign: "center", color: "var(--steel)" }}><Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /></div>
          ) : shown.length === 0 ? (
            <div style={{ padding: 30, color: "var(--steel)", fontSize: 14 }}>
              {employees.length === 0 ? "Belum ada karyawan. Klik \"Tambah Karyawan\" untuk mulai." : searching ? "Tidak ada yang cocok." : "Tidak ada karyawan aktif."}
            </div>
          ) : (
            <table className="data-table">
              <thead>
                <tr><th style={{ width: 34 }}>
                  {detail === "edit" && <input type="checkbox" aria-label="Pilih semua yang tampil" checked={shown.length > 0 && shown.every((e) => picked.has(e.id))}
                         onChange={(ev) => setPicked(ev.target.checked ? new Set(shown.map((e) => e.id)) : new Set())} />}</th>
                  <th>No.</th><th>Nama</th>{!short && !staff && <th>Upah</th>}{!short && <th>Lokasi utama</th>}{!short && <th>Atasan</th>}<th>Login</th></tr>
              </thead>
              <tbody>
                {shown.map((e) => (
                  <tr key={e.id} onClick={() => { if (detail !== "none") setEditing(e); }} style={{ cursor: detail !== "none" ? "pointer" : "default",
                      background: editing !== "new" && editing?.id === e.id ? "var(--paper)" : undefined,
                      opacity: hasLeft(e) ? 0.55 : 1 }}>
                    <td onClick={(ev) => ev.stopPropagation()}>
                      {detail === "edit" && <input type="checkbox" aria-label={`Pilih ${e.full_name}`} checked={picked.has(e.id)} onChange={() => togglePick(e.id)} />}</td>
                    <td className="mono" style={{ fontSize: 13, whiteSpace: "nowrap" }}>{e.employee_no}</td>
                    <td style={{ fontWeight: 600 }}>{e.full_name}{hasLeft(e) ? ` (keluar${e.end_date ? " " + e.end_date.split("-").reverse().join("/") : ""})` : ""}
                      {e.attendance_exempt && (
                        <span title={`Tidak wajib absen: ${e.attendance_exempt.reason}`}
                              style={{ marginLeft: 8, fontSize: 11.5, fontWeight: 700, padding: "1px 7px", borderRadius: 999,
                                       background: "#E7F1FB", color: "var(--midnight)", whiteSpace: "nowrap" }}>
                          DL · {e.attendance_exempt.reason}
                        </span>
                      )}
                      {payMissing(e) && (                                                          /* G38-1 */
                        <span style={{ marginLeft: 8, fontSize: 11.5, fontWeight: 700, padding: "1px 7px", borderRadius: 999,
                                       background: "var(--hazard-light)", color: "var(--marigold-ink)", whiteSpace: "nowrap" }}>
                          Upah belum diisi</span>
                      )}
                      {!staff && (
                        <Link href={ringkasanHref(e.id)} onClick={(ev) => ev.stopPropagation()} title="Ringkasan bulan ini (hari demi hari)"
                              style={{ marginLeft: 8, fontSize: 12, fontWeight: 700, whiteSpace: "nowrap" }}>Ringkasan</Link>
                      )}</td>
                    {!short && !staff && <td style={{ fontSize: 13, whiteSpace: "nowrap" }}>{PAY_TYPE_LABEL[e.pay_type]} · {rupiah(e.base_rate)}</td>}
                    {!short && <td style={{ fontSize: 13 }}>{e.default_site ? siteName[e.default_site] ?? "-" : "-"}</td>}
                    {!short && <td style={{ fontSize: 13 }}>{e.mandor ? empName[e.mandor] ?? "-" : "-"}</td>}
                    <td style={{ whiteSpace: "nowrap" }}>{loginPill(e)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        {editing && (
          <EmployeePanel key={editing === "new" ? "new" : editing.id} employee={editing === "new" ? null : editing}
                         employees={employees} sites={sites} shifts={shifts} machines={machines}
                         onClose={() => setEditing(null)} onSaved={onSaved} staff={staff} readOnly={detail !== "edit"} />
        )}
      </div>
    </div>
  );
}

// ── G25-0 (29 Nov 2026): many people at once ──
// The atasan (SPV) who will order their lembur and approve their izin (G25), and phone login with a sheet of PINs.
function BulkBar({ picked, employees, onClear, onDone, onSlips, staff = false }: {
  picked: Set<string>; employees: Employee[]; onClear: () => void; onDone: () => void; onSlips: (r: BulkPhoneResult) => void;
  staff?: boolean;                                                                   // G38-1: no PIN sheet
}) {
  const [atasan, setAtasan] = useState("");                    // "" = not chosen yet, "-" = remove the atasan
  const [reset, setReset] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const ids = employees.filter((e) => picked.has(e.id)).map((e) => e.id);
  const withLogin = employees.filter((e) => picked.has(e.id) && e.has_login).length;
  const options = employees.filter((e) => e.status === "active" && !hasLeft(e));

  const saveAtasan = async () => {
    if (!atasan) return;
    setBusy(true); setMsg(null);
    try {
      const r = await hrApi.setAtasan(ids, atasan === "-" ? null : atasan);
      const skipped = r.skipped.map((s) => `${s.full_name}: ${s.reason}`).join(" · ");
      setMsg({ ok: r.skipped.length === 0, text: skipped ? `${r.message} ${skipped}` : r.message });
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: readErrors(err).summary });
    } finally {
      setBusy(false);
    }
  };
  const phones = async () => {
    setBusy(true); setMsg(null);
    try {
      onSlips(await hrApi.enablePhones(ids, reset));
      setReset(false);
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: readErrors(err).summary });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ padding: "10px 14px", borderBottom: "1px solid var(--line)", background: "var(--paper)", fontSize: 13.5 }}>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <b>{ids.length} dipilih</b>
        <select className="input" value={atasan} onChange={(e) => setAtasan(e.target.value)} style={{ width: "auto", minWidth: 200, padding: "5px 8px" }}
                aria-label="Atasan (SPV)">
          <option value="">Pilih atasan (SPV)…</option>
          <option value="-">Tanpa atasan (langsung ke HR)</option>
          {options.map((e) => <option key={e.id} value={e.id}>{e.full_name} ({e.employee_no})</option>)}
        </select>
        <button className="btn-ghost" disabled={busy || !atasan} onClick={saveAtasan} style={{ padding: "5px 12px" }}>Atur atasan</button>
        {!staff && <span style={{ color: "var(--line)" }}>|</span>}
        {!staff && <button className="btn-ghost" disabled={busy} onClick={phones} style={{ padding: "5px 12px", display: "flex", alignItems: "center", gap: 6 }}>
          {busy ? <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> : <KeyRound size={14} />} Aktifkan HP
        </button>}
        {!staff && withLogin > 0 && (
          <label style={{ display: "flex", alignItems: "center", gap: 5, color: "var(--steel)" }}>
            <input type="checkbox" checked={reset} onChange={(e) => setReset(e.target.checked)} />
            PIN baru juga untuk {withLogin} yang sudah aktif
          </label>
        )}
        <button className="btn-ghost" onClick={onClear} style={{ padding: "5px 10px", marginLeft: "auto" }}>Batal pilih</button>
      </div>
      {msg && <div style={{ marginTop: 6, color: msg.ok ? "#2E7D4F" : "var(--danger)" }}>{msg.text}</div>}
      <div style={{ marginTop: 4, fontSize: 12, color: "var(--steel)" }}>
        Atasan (SPV) nanti memberi perintah lembur dan menyetujui izin timnya lewat HP.
        {!staff && " PIN dibuat untuk yang punya No. HP dan ditampilkan sekali untuk dicetak."}
      </div>
    </div>
  );
}

// ── the add / edit panel ──
interface PanelProps {
  employee:  Employee | null;
  employees: Employee[];
  sites:     Site[];
  shifts:    Shift[];
  machines:  Machine[];
  onClose:   () => void;
  onSaved:   (e: Employee) => void;
  staff?:    boolean;                                                           // G38-1: without money
  readOnly?: boolean;                                                           // G39-2: «Detail karyawan: Lihat»
}

type MachineIds = Record<string, string>;      // machine id -> this employee's ID on it ("" = none)
const toMachineIds = (rows: Employee["machine_ids"] | undefined): MachineIds =>
  Object.fromEntries((rows ?? []).map((r) => [r.machine, r.fingerprint_id]));

function EmployeePanel({ employee, employees, sites, shifts, machines, onClose, onSaved, staff = false, readOnly = false }: PanelProps) {
  const [form, setForm] = useState<Form>(employee ? fromEmployee(employee)
    : { ...blank(), employee_no: nextEmployeeNo(employees.map((e) => e.employee_no)) });       // G48b: DK36 -> DK37
  const [mids, setMids] = useState<MachineIds>(toMachineIds(employee?.machine_ids));   // G12f.1b
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [moved, setMoved] = useState(0);                       // G17-5.1: days that followed a new shift
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof Form>(key: K, value: Form[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
    setSaved(false);
  };

  const save = async () => {
    setSaving(true); setErrors({}); setSummary(null);
    const full: Partial<EmployeeInput> = { ...form, end_date: form.end_date || null, probation_end_date: form.probation_end_date || null, bpjs_wage: form.bpjs_wage || null, base_rate: form.base_rate || "0",
                                         contract_end_date: form.employment_type === "pkwt" ? (form.contract_end_date || null) : null,   // G43-3b
                                         fixed_allowance: form.fixed_allowance || "0", attendance_bonus: form.attendance_bonus || "0" };
    // G38-1: a Staf HR sends only what they may change (anything else would be refused by the server)
    const body: Partial<EmployeeInput> = staff ? Object.fromEntries(STAFF_KEYS.map((k) => [k, full[k]])) as Partial<EmployeeInput> : full;
    try {
      let emp = employee ? await hrApi.updateEmployee(employee.id, body) : await hrApi.createEmployee(body);
      setMoved(emp.shift_days_moved ?? 0);
      if (employee && machineIdsChanged) {                       // G12f.1b: IDs on the other machines
        try {
          const r = await machineApi.setEmployeeIds(emp.id, shownMachines.map((m) => (
            { machine: m.id, fingerprint_id: (mids[m.id] ?? "").trim() })));
          emp = { ...emp, machine_ids: r.machine_ids };
          setMids(toMachineIds(r.machine_ids));
        } catch (err) {
          onSaved(emp);                                            // the employee data itself is saved
          const r = readErrors(err);
          setErrors({ machine_ids: r.summary });
          setSummary(`Data karyawan tersimpan, tapi ID mesin belum: ${r.summary}`);
          return;
        }
      }
      onSaved(emp);
      setSaved(true);
    } catch (err) {
      const r = readErrors(err);
      setErrors(r.fields); setSummary(r.summary);
    } finally {
      setSaving(false);
    }
  };

  const toggleSite = (id: string) =>
    set("sites", form.sites.includes(id) ? form.sites.filter((s) => s !== id) : [...form.sites, id]);

  const text = (key: keyof Form, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div style={{ marginBottom: 12 }}>
      <label className="label">{label}</label>
      <input className="input" value={String(form[key] ?? "")} onChange={(e) => set(key, e.target.value as never)} {...props}
             style={errors[key] ? { borderColor: "var(--danger)" } : undefined} />
      {errors[key] && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors[key]}</div>}
    </div>
  );

  const money = (key: "base_rate" | "fixed_allowance" | "attendance_bonus" | "bpjs_wage", label: string) => (
    <div style={{ marginBottom: 12 }}>
      <label className="label">{label}</label>
      <div style={{ position: "relative" }}>
        <span style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", color: "var(--steel)",
                       fontSize: 14, pointerEvents: "none" }}>Rp</span>
        <input className="input" inputMode="numeric" aria-label={label} value={moneyText(String(form[key] ?? ""))}
               onChange={(e) => set(key, e.target.value.replace(/\D/g, "").slice(0, 13) as never)}
               style={{ paddingLeft: 40, ...(errors[key] ? { borderColor: "var(--danger)" } : {}) }} />
      </div>
      {errors[key] && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors[key]}</div>}
    </div>
  );

  const npwp = () => (
    <div style={{ marginBottom: 12 }}>
      <label className="label">NPWP</label>
      <input className="input" inputMode="numeric" aria-label="NPWP" placeholder="15 atau 16 angka" value={npwpText(form.npwp)}
             onChange={(e) => set("npwp", e.target.value.replace(/\D/g, "").slice(0, 16))}
             style={errors.npwp ? { borderColor: "var(--danger)" } : undefined} />
      {errors.npwp && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors.npwp}</div>}
    </div>
  );

  const select = (key: keyof Form, label: string, options: [string, string][], allowEmpty = false) => (
    <div style={{ marginBottom: 12 }}>
      <label className="label">{label}</label>
      <select className="input" value={String(form[key] ?? "")}
              onChange={(e) => set(key, (e.target.value || (allowEmpty ? null : "")) as never)}>
        {allowEmpty && <option value="">-</option>}
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
      {errors[key] && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors[key]}</div>}
    </div>
  );

  const section = (title: string) => (
    <div style={{ fontSize: 12, fontWeight: 700, color: "var(--steel)", textTransform: "uppercase", letterSpacing: "0.05em",
                  margin: "18px 0 10px", paddingTop: 12, borderTop: "1px solid var(--line)" }}>{title}</div>
  );

  const activeSites = sites.filter((s) => s.is_active || form.sites.includes(s.id));
  // G12f.1b: active machines, plus an inactive one this person still has an ID on (so it is never lost)
  const shownMachines = machines.filter((m) => m.is_active || (employee?.machine_ids ?? []).some((x) => x.machine === m.id));
  const savedMids = toMachineIds(employee?.machine_ids);
  const machineIdsChanged = shownMachines.some((m) => (mids[m.id] ?? "").trim() !== (savedMids[m.id] ?? ""));
  const setMid = (id: string, value: string) => { setMids((cur) => ({ ...cur, [id]: value })); setSaved(false); };
  const mandorOptions = employees.filter((e) => e.status === "active" && e.id !== employee?.id);

  return (
    <div className="card" style={{ position: "sticky", top: 20, maxHeight: "calc(100vh - 40px)", overflowY: "auto", padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
        <div style={{ fontWeight: 700, fontSize: 17 }}>{employee ? employee.full_name : "Karyawan baru"}</div>
        <button onClick={onClose} aria-label="Tutup" style={{ background: "none", border: "none", color: "var(--steel)" }}><X size={18} /></button>
      </div>
      {readOnly && <div style={{ fontSize: 12.5, color: "var(--steel)", marginBottom: 6 }}>Peran Anda hanya melihat data karyawan.</div>}

      <ReadOnly on={readOnly}>
      {section("Data diri")}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 12px" }}>
        {text("employee_no", "No. karyawan", { placeholder: "mis. K-001" })}
        {!staff && select("ptkp_status", "Status PTKP", PTKP_OPTIONS.map((p): [string, string] => [p, p]))}
      </div>
      {/* G16-2 */}
      {!staff && (
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, margin: "-4px 0 12px" }}>
          <input type="checkbox" checked={!!form.ptkp_checked} onChange={(e) => set("ptkp_checked", e.target.checked)} />
          Status PTKP sudah dicek <span style={{ color: "var(--steel)", fontSize: 12.5 }}>(per 1 Januari)</span>
        </label>
      )}
      {text("full_name", "Nama lengkap")}
      {select("gender", "Jenis kelamin", [["", "Belum diisi"], ["L", "Laki-laki"], ["P", "Perempuan"]])}
      {text("position", "Jabatan", { placeholder: "Driver TM" })}
      {!staff && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 12px" }}>
          {text("nik", "NIK (KTP)", { inputMode: "numeric", maxLength: 16 })}
          {npwp()}
        </div>
      )}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 12px" }}>
        {text("phone", "No. HP", { inputMode: "tel", placeholder: "0812 3456 7890" })}
        {text("fingerprint_id", machines.length ? `ID di ${MAIN_MACHINE_NAME}` : "ID mesin fingerprint", { placeholder: "mis. 15" })}
      </div>
      {/* G31-1: only for "Kirim PIN ke email"; never on reports */}
      {staff ? (                                                                     /* G38-1: the PIN e-mail is HR's */
        <div style={{ marginBottom: 12, fontSize: 13 }}>
          <div className="label">Email (untuk kirim PIN)</div>
          {employee?.email || "Belum diisi"} <span style={{ color: "var(--steel)" }}>· diisi atau diganti oleh HR</span>
        </div>
      ) : text("email", "Email (untuk kirim PIN, boleh kosong)", { type: "email", inputMode: "email", autoComplete: "off", placeholder: "nama@gmail.com" })}
      {machines.length > 0 && (
        <div style={{ marginBottom: 12 }}>
          <label className="label">ID di mesin lain</label>
          {!employee ? (
            <div style={{ fontSize: 13, color: "var(--steel)" }}>Simpan karyawan dulu, lalu isi ID-nya di mesin lain.</div>
          ) : shownMachines.map((m) => (
            <div key={m.id} style={{ display: "grid", gridTemplateColumns: "1fr 130px", gap: 8, alignItems: "center", marginBottom: 6 }}>
              <span style={{ fontSize: 13.5 }}>{m.name}{m.is_active ? "" : " (nonaktif)"}</span>
              <input className="input" aria-label={`ID di ${m.name}`} value={mids[m.id] ?? ""} placeholder="kosong = tidak ada"
                     onChange={(e) => setMid(m.id, e.target.value)}
                     style={errors.machine_ids ? { borderColor: "var(--danger)" } : undefined} />
            </div>
          ))}
          {errors.machine_ids && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors.machine_ids}</div>}
          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 4 }}>
            Nomor orang ini di mesin itu. Boleh sama dengan nomor orang lain di {MAIN_MACHINE_NAME}; disimpan dengan tombol di bawah.
          </div>
        </div>
      )}
      {employee && !staff && (                                                       /* G38-1: changes pay: HR */
        <ExemptionCard employeeId={employee.id}
                       onChanged={(current) => onSaved({ ...employee, attendance_exempt: current })} />
      )}

      {section("Pekerjaan")}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 12px" }}>
        {text("join_date", "Tanggal masuk", { type: "date" })}
        {!staff && text("end_date", "Tanggal keluar", { type: "date" })}
        {select("employment_type", "Hubungan kerja", Object.entries(EMPLOYMENT_TYPE_LABEL))}
        {form.employment_type === "pkwt" && (staff ? (                                /* G43-3b: HR's decision */
          <div style={{ marginBottom: 12, fontSize: 13 }}>
            <div className="label">Kontrak sampai</div>
            {form.contract_end_date ? dayText(form.contract_end_date) : "Belum diisi"} <span style={{ color: "var(--steel)" }}>· diisi HR</span>
          </div>
        ) : text("contract_end_date", "Kontrak sampai", { type: "date" }))}
        {text("probation_end_date", "Masa percobaan sampai", { type: "date" })}
        {!staff && select("pay_type", "Jenis upah", Object.entries(PAY_TYPE_LABEL))}
      </div>
      {employee && (                                                                 /* G43-3b: riwayat, warnings, keputusan */
        <ContractBox employee={employee} canDecide={!staff && !readOnly}
                     onDecided={(emp) => { setForm(fromEmployee(emp)); onSaved(emp); }} />
      )}
      {staff && (                                                                    /* G38-1 */
        <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "-4px 0 12px" }}>
          Upah, lembur, BPJS, pajak dan rekening diisi oleh HR.{employee && payMissing(employee) ? " Upah orang ini belum diisi." : ""}
        </div>
      )}
      {!staff && (<>
      {money("base_rate", form.pay_type === "daily" ? "Upah per hari" : form.pay_type === "piece" ? "Tarif per pekerjaan" : "Gaji pokok sebulan")}
      {money("fixed_allowance", "Tunjangan tetap sebulan")}
      {(() => {                                                         // G18-0: a hint only, saving still works
        const base = Number(form.base_rate || 0), allowance = Number(form.fixed_allowance || 0);
        if (form.pay_type !== "monthly" || base <= 0 || allowance <= 0) return null;
        const share = Math.floor((base * 100) / (base + allowance));
        return share < 75 ? (
          <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "-6px 0 12px" }}>
            Info: gaji pokok {share}% dari gaji pokok + tunjangan tetap. UU No. 27/2026 Pasal 150: paling sedikit 75%.
          </div>
        ) : null;
      })()}
      <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, marginBottom: 12 }}>
        <input type="checkbox" checked={form.overtime_eligible} onChange={(e) => set("overtime_eligible", e.target.checked)} />
        Berhak upah lembur (PP 35/2021)
      </label>
      {form.overtime_eligible && (                                                             /* G25-1 */
        <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 14, marginBottom: 12, marginTop: -4 }}>
          <input type="checkbox" checked={!!form.overtime_or_incentive} onChange={(e) => set("overtime_or_incentive", e.target.checked)} />
          <span>Lembur bisa diganti insentif
            <span style={{ display: "block", fontSize: 12.5, color: "var(--steel)" }}>Mis. operator pompa: atasan memilih per perintah lembur, Lab (jam lembur) atau Pompa (insentif, bukan jam lembur).</span></span>
        </label>
      )}
      <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, marginBottom: 12 }}>
        <input type="checkbox" checked={form.bpjs_tk_enrolled} onChange={(e) => set("bpjs_tk_enrolled", e.target.checked)} />
        Terdaftar BPJS Ketenagakerjaan (JHT 2% dipotong dari gaji)
      </label>
      {/* G13-3: what the company pays instead of the employee */}
      {form.bpjs_tk_enrolled && (
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, margin: "-4px 0 12px 26px" }}>
          <input type="checkbox" checked={!!form.jht_by_company} onChange={(e) => set("jht_by_company", e.target.checked)} />
          JHT 2% ditanggung perusahaan (tidak dipotong dari gaji)
        </label>
      )}
      {/* G16-1: Jaminan Pensiun and the wage reported to BPJS */}
      {form.bpjs_tk_enrolled && (
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, margin: "-4px 0 12px 26px" }}>
          <input type="checkbox" checked={!!form.jp_enrolled} onChange={(e) => set("jp_enrolled", e.target.checked)} />
          Ikut Jaminan Pensiun (JP 1% karyawan + 2% perusahaan)
        </label>
      )}
      {form.bpjs_tk_enrolled && (
        <div style={{ marginLeft: 26 }}>
          {money("bpjs_wage", "Upah dilaporkan ke BPJS")}
          <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "-6px 0 12px" }}>
            Kosong = gaji pokok + tunjangan tetap. Bila diisi, JHT, JKK, JKM dan JP dihitung dari angka ini.
          </div>
        </div>
      )}
      <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, marginBottom: 12 }}>
        <input type="checkbox" checked={!!form.pph21_by_company} onChange={(e) => set("pph21_by_company", e.target.checked)} />
        PPh 21 ditanggung perusahaan <span style={{ color: "var(--steel)", fontSize: 12.5 }}>(dipakai saat PPh 21 dihitung)</span>
      </label>
      {form.pph21_by_company && (                                                                   /* G23-2 */
        <div style={{ marginLeft: 26, marginBottom: 12 }}>
          <div className="label">Cara perusahaan menanggung PPh 21</div>
          <select className="input" style={{ width: "100%" }} value={form.pph21_gross_up === false ? "borne" : "gross_up"}
                  onChange={(e) => set("pph21_gross_up", e.target.value !== "borne")}>
            <option value="gross_up">Tunjangan PPh 21 (gross-up)</option>
            <option value="borne">Dibayar perusahaan, tanpa gross-up</option>
          </select>
          <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
            {form.pph21_gross_up === false
              ? "PPh 21 dihitung dari bruto apa adanya dan dibayar perusahaan. Tidak ada tunjangan PPh di slip; bruto dan gaji diterima tidak berubah."
              : "Tunjangan PPh 21 ditambahkan ke bruto dan dipotong lagi sebagai PPh 21 (gross-up). Gaji diterima tidak berubah."}
          </div>
        </div>
      )}
      {money("attendance_bonus", "Tunjangan kehadiran sebulan (0 = tidak ada)")}
      <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "-6px 0 12px" }}>
        Dibayar hanya kalau sebulan penuh tidak terlambat / pulang cepat, tidak sakit, dan tidak ada hari tanpa upah.
        Kalau hangus, slip gaji menulis alasannya.
      </div>
      {select("meal_rule", "Uang makan", MEAL_RULE_OPTIONS)}
      </>)}
      {select("default_shift", "Shift utama", shifts.filter((s) => s.is_active || s.id === form.default_shift)
        .map((s): [string, string] => [s.id, `${s.name} (${hhmm(s.start_time)}-${hhmm(s.end_time)})`]), true)}
      {select("default_site", "Lokasi utama", activeSites.map((s): [string, string] => [s.id, s.name]), true)}
      <div style={{ marginBottom: 12 }}>
        <label className="label">Boleh absen di lokasi</label>
        {activeSites.length === 0 ? (
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Belum ada lokasi. Tambahkan di menu Lokasi.</div>
        ) : (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {activeSites.map((s) => (
              <label key={s.id} style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13, padding: "5px 10px",
                                         border: "1px solid var(--line)", borderRadius: 999, cursor: "pointer",
                                         background: form.sites.includes(s.id) ? "var(--workshop-lt)" : "transparent" }}>
                <input type="checkbox" checked={form.sites.includes(s.id)} onChange={() => toggleSite(s.id)} /> {s.name}
              </label>
            ))}
          </div>
        )}
        <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 6 }}>
          Kosong = boleh di semua lokasi aktif. Lokasi utama selalu termasuk.
        </div>
      </div>
      {select("mandor", "Atasan (SPV)", mandorOptions.map((e): [string, string] => [e.id, `${e.full_name} (${e.employee_no})`]), true)}
      {!staff && select("status", "Status", [["active", "Aktif"], ["resigned", "Keluar"]])}

      {!staff && (<>
      {section("Bank & BPJS")}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 12px" }}>
        {text("bank_name", "Bank", { placeholder: "BCA" })}
        {text("bank_account_no", "No. rekening", { inputMode: "numeric" })}
      </div>
      {text("bank_account_name", "Nama pemilik rekening")}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 12px" }}>
        {text("bpjs_kesehatan_no", "No. BPJS Kesehatan")}
        {text("bpjs_tk_no", "No. BPJS Ketenagakerjaan")}
      </div>
      </>)}

      {summary && <div style={{ color: "var(--danger)", fontSize: 13.5, margin: "8px 0" }}>{summary}</div>}
      {saved && !summary && <div style={{ color: "var(--workshop)", fontSize: 13.5, margin: "8px 0", fontWeight: 600 }}>
        Tersimpan.{moved > 0 && ` ${moved} hari absensi yang belum dikunci sekarang memakai shift ini. Hitung ulang payroll supaya angkanya ikut berubah.`}
      </div>}
      {!readOnly && <button className="btn-rust" onClick={save} disabled={saving} style={{ width: "100%", justifyContent: "center", marginTop: 6 }}>
        {saving ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={16} />}
        {employee ? "Simpan perubahan" : "Simpan karyawan"}
      </button>}
      </ReadOnly>

      {employee && !readOnly && <LoginBox employee={employee} onSaved={onSaved} staff={staff} />}
      {employee && !staff && (                                                       // G21-2
        <div style={{ marginTop: 22, paddingTop: 16, borderTop: "1px solid var(--line)" }}>
          <div style={{ fontWeight: 700, marginBottom: 4 }}>Ringkasan karyawan</div>
          <div style={{ fontSize: 13, color: "var(--steel)", marginBottom: 10 }}>
            Satu periode hari demi hari: jam, lembur, uang makan, potongan, dan kenapa slipnya begitu.
          </div>
          <Link href={ringkasanHref(employee.id)} className="btn-ghost" style={{ display: "flex", justifyContent: "center", width: "100%" }}>
            Lihat ringkasan
          </Link>
        </div>
      )}
      {employee && !staff && (                                                       // G16-4
        <div style={{ marginTop: 22, paddingTop: 16, borderTop: "1px solid var(--line)" }}>
          <div style={{ fontWeight: 700, marginBottom: 4 }}>Hak akhir</div>
          <div style={{ fontSize: 13, color: "var(--steel)", marginBottom: 10 }}>
            Pesangon, uang penghargaan masa kerja, uang penggantian hak, uang pisah atau kompensasi PKWT menurut
            UU No. 27/2026, dengan PPh 21 final.
          </div>
          <Link href={`/dashboard/karyawan/hak-akhir?id=${employee.id}`} className="btn-ghost"
                style={{ display: "flex", justifyContent: "center", width: "100%" }}>
            Hitung hak akhir
          </Link>
        </div>
      )}
    </div>
  );
}

// G31-1: how an address and a time read in the Login HP box
const maskEmail = (a: string) => { const [l, d] = a.split("@"); return l && d ? `${l[0]}•••@${d}` : "•••"; };
const whenText = (iso: string) => new Date(iso).toLocaleString("id-ID", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

// ── turn on login / reset PIN ──
function LoginBox({ employee, onSaved, staff = false }: { employee: Employee; onSaved: (e: Employee) => void; staff?: boolean }) {
  const [phone, setPhone] = useState(employee.login_phone ?? employee.phone ?? "");
  const [pin, setPin] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);                                           // G31-1
  const [mailing, setMailing] = useState(false);

  // G31-1: a new temporary PIN to the saved e-mail; HR never sees it
  const mail = async () => {
    const to = maskEmail(employee.email);
    const ok = window.confirm(employee.has_login
      ? `Kirim PIN baru ke ${to}? PIN lama ${employee.full_name} tidak bisa dipakai lagi. PIN baru berlaku 72 jam.`
      : `Aktifkan login HP ${employee.full_name} dengan No. HP ${phone} dan kirim PIN ke ${to}? PIN berlaku 72 jam.`);
    if (!ok) return;
    setMailing(true); setError(null); setPin(null); setSent(null);
    try {
      const res = await hrApi.emailPin(employee.id, phone);
      setSent(`PIN baru dikirim ke ${res.email}. Berlaku sampai ${whenText(res.expires_at)}; saat masuk, karyawan wajib membuat PIN sendiri.`);
      onSaved(res.employee);
    } catch (err) {
      setError(readErrors(err).summary);
    } finally {
      setMailing(false);
    }
  };

  const go = async () => {
    const again = employee.has_login
      ? window.confirm(`Atur ulang PIN ${employee.full_name}? PIN lama tidak bisa dipakai lagi.`)
      : true;
    if (!again) return;
    setBusy(true); setError(null); setPin(null); setSent(null);
    try {
      const res = await hrApi.enableLogin(employee.id, phone);
      setPin(res.pin);
      onSaved(res.employee);
    } catch (err) {
      setError(readErrors(err).summary);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ marginTop: 22, paddingTop: 16, borderTop: "1px solid var(--line)" }}>
      <div style={{ fontWeight: 700, marginBottom: 4 }}>Login HP karyawan</div>
      <div style={{ fontSize: 13, color: "var(--steel)", marginBottom: 12 }}>
        {employee.has_login
          ? `Aktif dengan No. HP ${employee.login_phone}.${employee.login_locked ? " Saat ini terkunci karena salah PIN; atur ulang PIN untuk membuka." : ""}`
          : "Belum aktif. Karyawan absen lewat HP dengan No. HP + PIN."}
      </div>
      <label className="label">No. HP untuk login</label>
      <input className="input" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="0812 3456 7890" />
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
      {!staff && (                                                                   /* G38-1: a PIN on screen: HR only */
        <button className="btn-ghost" onClick={go} disabled={busy || employee.status !== "active"}
                style={{ width: "100%", marginTop: 10, display: "flex", justifyContent: "center", alignItems: "center", gap: 6 }}>
          {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <KeyRound size={16} />}
          {employee.has_login ? "Atur ulang PIN" : "Aktifkan login"}
        </button>
      )}
      {/* G31-1 */}
      {employee.email ? (
        <button className="btn-ghost" onClick={mail} disabled={mailing || busy || employee.status !== "active"}
                style={{ width: "100%", marginTop: 8, display: "flex", justifyContent: "center", alignItems: "center", gap: 6 }}>
          {mailing ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Mail size={16} />}
          Kirim PIN ke email ({maskEmail(employee.email)})
        </button>
      ) : (
        <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 8 }}>
          {staff ? "Belum ada email karyawan. Minta HR mengisinya, atau HR yang mencetak slip PIN."
                 : <>Mau kirim PIN lewat email? Isi <b>Email</b> karyawan di atas, simpan, lalu tombolnya muncul di sini.</>}
        </div>
      )}
      {!sent && employee.must_change_pin && employee.pin_expires_at && (
        <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 6 }}>
          {new Date(employee.pin_expires_at) > new Date()
            ? `PIN dari email berlaku sampai ${whenText(employee.pin_expires_at)} (belum diganti karyawan).`
            : "PIN dari email sudah tidak berlaku dan belum dipakai. Kirim PIN baru bila perlu."}
        </div>
      )}
      {sent && (
        <div style={{ marginTop: 10, padding: "10px 12px", background: "var(--workshop-lt)", color: "var(--workshop)", borderRadius: 6, fontSize: 13 }}>
          {sent}
        </div>
      )}
      {pin && (
        <div style={{ marginTop: 12, padding: 14, background: "var(--hazard-light)", borderRadius: 6 }}>
          <div style={{ fontSize: 13 }}>Berikan PIN ini ke {employee.full_name}. PIN hanya ditampilkan sekali:</div>
          <div className="mono" style={{ fontSize: 28, fontWeight: 700, letterSpacing: "0.2em", margin: "6px 0" }}>{pin}</div>
          <div style={{ fontSize: 12.5, color: "var(--ink-soft)" }}>
            Karyawan membuka <b>{window.location.host}/karyawan</b>, login dengan No. HP {employee.login_phone ?? phone} dan PIN ini, lalu wajib membuat PIN baru.
          </div>
        </div>
      )}
    </div>
  );
}
