"use client";
// =============================================================================
// === frontend/app/absen/slip/page.tsx ===
// G42 (24 Des 2026): Slip gaji di HP. /absen/slip = the list (amounts hidden), /absen/slip?run=<id> = one slip.
// Only the worker's own slips of locked payrolls, when the company switched it on (Pengaturan payroll). «Unduh PDF»
// prints the same slip HR prints (components/payroll/SlipPaper.tsx); "Save as PDF" in the print dialog makes the PDF.
// =============================================================================
import SlipPaper, { SLIP_PAPER_CSS, rp } from "@/components/payroll/SlipPaper";
import { PhoneSlip, PhoneSlipRow, phoneSlipsApi } from "@/lib/api/phoneSlips";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { ArrowLeft, ChevronRight, Download, Eye, EyeOff, Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const PAGE_ONLY_CSS = `
  .slip-print { display: none; }
  @media print {
    @page { size: A5 portrait; margin: 7mm 9mm; }
    .slip-screen, .phone-top, .phone-nav { display: none !important; }
    .slip-print { display: block; }
    .slip-print .sheet { display: flex; justify-content: center; }
  }
`;

function Header({ title, sub, back }: { title: string; sub: string; back: { href: string; label: string } }) {
  return (
    <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
      <Link href={back.href} style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
        <ArrowLeft size={16} /> {back.label}
      </Link>
      <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>{title}</div>
      <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{sub}</div>
    </div>
  );
}

export default function SlipPhonePage() {
  const [run, setRun] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/karyawan"; return; }
    const read = () => setRun(new URLSearchParams(window.location.search).get("run"));
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, []);
  const open = (id: string | null) => {
    try { window.history.pushState(null, "", id ? `/absen/slip?run=${id}` : "/absen/slip"); } catch { /* the page still shows it */ }
    setRun(id);
    window.scrollTo(0, 0);
  };
  if (run === undefined) return null;
  return run ? <OneSlip runId={run} onBack={() => open(null)} /> : <SlipList onOpen={open} />;
}

function SlipList({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<PhoneSlipRow[] | null>(null);
  const [enabled, setEnabled] = useState(true);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    phoneSlipsApi.list().then((d) => { setRows(d.slips); setEnabled(d.enabled); }).catch((e) => setError(errorMessage(e, "Slip tidak bisa dimuat. Periksa sinyal.")));
  }, []);
  return (
    <div className="slip-screen">
      <Header title="Slip gaji" sub="Slip dari payroll yang sudah dikunci HR" back={{ href: "/absen", label: "Absen" }} />
      {error && <div className="card" style={{ color: "var(--danger)" }}>{error}</div>}
      {!rows && !error && <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />}
      {rows && !enabled && <div className="card" style={small}>Slip gaji di HP belum dipakai di perusahaan Anda. Slip tetap dibagikan HR.</div>}
      {rows && enabled && rows.length === 0 && <div className="card" style={small}>Belum ada slip. Slip muncul setelah HR mengunci payroll.</div>}
      {rows && rows.length > 0 && (
        <>
          <div style={{ ...small, margin: "0 2px 10px" }}>Hanya Anda yang melihat slip Anda. Angka disembunyikan di daftar.</div>
          {rows.map((r) => (
            <button key={r.run_id} onClick={() => onOpen(r.run_id)} className="card"
                    style={{ width: "100%", textAlign: "left", padding: "13px 14px", marginBottom: 8, display: "flex", alignItems: "center",
                             gap: 10, border: "none", cursor: "pointer" }}>
              <div style={{ flexGrow: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 800, color: "var(--midnight)", fontSize: 15 }}>
                  {r.name}{r.new && <span style={{ marginLeft: 6, background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999,
                                                   padding: "1px 8px", fontSize: 11.5, fontWeight: 800 }}>Baru</span>}
                </div>
                <div style={small}>{r.period}{r.pay_date ? ` · dibayar ${r.pay_date}` : ""}</div>
              </div>
              <div style={{ textAlign: "right" }}>
                <div className="mono" style={{ fontWeight: 800, letterSpacing: 1, whiteSpace: "nowrap" }}>Rp ••••••</div>
                <div style={{ fontSize: 12, color: "var(--action)", fontWeight: 700 }}>Lihat</div>
              </div>
              <ChevronRight size={18} style={{ color: "var(--steel)" }} />
            </button>
          ))}
        </>
      )}
    </div>
  );
}

function Lines({ title, rows, minus, hide }: { title: string; rows: { label: string; amount: string }[]; minus?: boolean; hide?: boolean }) {
  return (
    <>
      <div style={{ fontSize: 11, fontWeight: 800, letterSpacing: ".08em", color: "var(--steel)", marginTop: 12 }}>{title}</div>
      {rows.length === 0 && <div style={small}>-</div>}
      {rows.map((l, i) => (
        <div key={i} style={{ display: "flex", justifyContent: "space-between", gap: 10, fontSize: 14, padding: "5px 0", borderBottom: "1px dashed #E3E9EE" }}>
          <span>{l.label}</span><span className="mono" style={{ whiteSpace: "nowrap" }}>{hide ? "••••" : `${minus ? "-" : ""}${rp(l.amount)}`}</span>
        </div>
      ))}
    </>
  );
}

function OneSlip({ runId, onBack }: { runId: string; onBack: () => void }) {
  const [data, setData] = useState<PhoneSlip | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hide, setHide] = useState(false);
  useEffect(() => {
    setData(null);
    phoneSlipsApi.one(runId).then(setData).catch((e) => setError(errorMessage(e, "Slip tidak bisa dimuat. Periksa sinyal.")));
  }, [runId]);
  const mask = (v: string) => (hide ? "••••••" : rp(v));
  if (error) return (
    <div className="slip-screen">
      <button onClick={onBack} className="btn-ghost" style={{ marginBottom: 12 }}><ArrowLeft size={15} /> Slip gaji</button>
      <div className="card" style={{ color: "var(--danger)" }}>{error}</div>
    </div>
  );
  if (!data) return <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />;
  const s = data.slip;
  return (
    <>
      <style>{SLIP_PAPER_CSS + PAGE_ONLY_CSS}</style>
      <div className="slip-screen">
        <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
          <button onClick={onBack} style={{ background: "none", border: "none", padding: 0, color: "#FFFFFF", fontSize: 13.5, fontWeight: 600,
                                            display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
            <ArrowLeft size={16} /> Slip gaji
          </button>
          <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Slip {data.run.name}</div>
          <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{s.employee.full_name} · {s.employee.employee_no}</div>
        </div>
        <div className="card" style={{ padding: 14 }}>
          <div style={{ fontWeight: 800, color: "var(--midnight)" }}>{data.company.name}</div>
          <div style={small}>{data.run.period}{data.run.pay_date ? ` · dibayar ${data.run.pay_date}` : ""}</div>
          <Lines title="PENDAPATAN" rows={s.earnings} hide={hide} />
          <Lines title="POTONGAN" rows={s.deductions} minus hide={hide} />
          <div style={{ display: "flex", justifyContent: "space-between", marginTop: 12, background: "var(--midnight)", color: "#FFFFFF",
                        borderRadius: 12, padding: "12px 14px" }}>
            <b>Gaji bersih</b><b className="mono" style={{ fontSize: 18 }}>Rp {mask(s.net)}</b>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 10 }}>
            <div style={{ background: "var(--paper)", borderRadius: 10, padding: "8px 10px" }}>
              <div style={{ fontSize: 11, color: "var(--steel)", fontWeight: 700 }}>SISA PINJAMAN</div>
              <b className="mono">{s.loan_balance && Number(s.loan_balance) ? `Rp ${mask(s.loan_balance)}` : "-"}</b>
            </div>
            <div style={{ background: "var(--paper)", borderRadius: 10, padding: "8px 10px" }}>
              <div style={{ fontSize: 11, color: "var(--steel)", fontWeight: 700 }}>SISA CUTI</div>
              <b>{s.leave_left === null ? "-" : `${String(s.leave_left).replace(".", ",")} hari`}</b>
            </div>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
          <button className="btn-rust" onClick={() => window.print()} style={{ flex: 1, justifyContent: "center", display: "flex", alignItems: "center", gap: 6 }}>
            <Download size={15} /> Unduh PDF
          </button>
          <button className="btn-ghost" onClick={() => setHide(!hide)} style={{ flex: 1, justifyContent: "center", display: "flex", alignItems: "center", gap: 6 }}>
            {hide ? <><Eye size={15} /> Tampilkan</> : <><EyeOff size={15} /> Sembunyikan</>}
          </button>
        </div>
        <div style={{ ...small, marginTop: 10 }}>
          Sama dengan slip yang dicetak HR. «Unduh PDF»: pilih «Simpan sebagai PDF» di layar cetak. Ada yang salah? Tanyakan ke HR;
          slip tidak bisa diubah dari HP.
        </div>
      </div>
      <div className="slip-print"><div className="sheet"><SlipPaper book={data} slip={s} /></div></div>
    </>
  );
}
