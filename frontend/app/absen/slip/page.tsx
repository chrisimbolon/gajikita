"use client";
// =============================================================================
// === frontend/app/absen/slip/page.tsx ===
// G42 (24 Des 2026): Slip gaji di HP. /absen/slip = the list (amounts hidden), /absen/slip?run=<id> = one slip.
// Only the worker's own slips of locked payrolls, when the company switched it on (Pengaturan payroll). «Unduh PDF»
// prints the same slip HR prints (components/payroll/SlipPaper.tsx); "Save as PDF" in the print dialog makes the PDF.
// G49b (30 Des 2026): tapping a line shows where the amount comes from (/absen/slip?run=<id>&baris=e0; e = pendapatan,
// d = potongan, m = not on the slip), see components/payroll/SlipExplain.tsx. The phone's back button works.
// =============================================================================
import { SlipLines, SlipPartView } from "@/components/payroll/SlipExplain";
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
  const [part, setPart] = useState<string | null>(null);                                              // G49b
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/karyawan"; return; }
    const read = () => {
      const q = new URLSearchParams(window.location.search);
      setRun(q.get("run"));
      setPart(q.get("baris"));
    };
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, []);
  const open = (id: string | null, baris: string | null = null) => {
    const url = id ? `/absen/slip?run=${id}${baris ? `&baris=${baris}` : ""}` : "/absen/slip";
    try { window.history.pushState(null, "", url); } catch { /* the page still shows it */ }
    setRun(id);
    setPart(baris);
    window.scrollTo(0, 0);
  };
  if (run === undefined) return null;
  return run ? <OneSlip runId={run} part={part} onPart={(baris) => open(run, baris)} onBack={() => open(null)} /> : <SlipList onOpen={(id) => open(id)} />;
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

function OneSlip({ runId, part, onPart, onBack }: {
  runId: string; part: string | null; onPart: (baris: string | null) => void; onBack: () => void;
}) {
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
  const why = data.explain;                                                                            // G49b
  const picked = why && part ? { e: why.earnings, d: why.deductions, m: why.missing }[part[0]]?.[Number(part.slice(1))] : undefined;
  if (picked) return (
    <SlipPartView part={picked} slipName={`Slip ${data.run.name}`} period={data.run.period} minus={part?.[0] === "d"} absent={part?.[0] === "m"}
                  hide={hide} onBack={() => onPart(null)} />
  );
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
          {why && <div style={{ fontSize: 13, fontWeight: 700, color: "var(--action)", marginTop: 8 }}>Tekan satu baris untuk melihat dasarnya.</div>}
          <SlipLines title="PENDAPATAN" rows={s.earnings} parts={why?.earnings ?? null} hide={hide} onOpen={(i) => onPart(`e${i}`)} />
          <SlipLines title="POTONGAN" rows={s.deductions} parts={why?.deductions ?? null} minus hide={hide} onOpen={(i) => onPart(`d${i}`)} />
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
        {why && why.missing.length > 0 && (
          <div className="card" style={{ padding: 14, marginTop: 10 }}>
            <div style={{ fontSize: 11, fontWeight: 800, letterSpacing: ".08em", color: "var(--steel)" }}>TIDAK ADA DI SLIP INI</div>
            {why.missing.map((m, i) => (
              <button key={m.code} onClick={() => onPart(`m${i}`)}
                      style={{ width: "100%", minHeight: 44, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, padding: "6px 0",
                               background: "none", border: "none", textAlign: "left", color: "inherit", font: "inherit", fontSize: 14, cursor: "pointer" }}>
                <span>{m.label}</span>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "var(--action)", fontWeight: 700, fontSize: 13 }}>Kenapa? <ChevronRight size={16} /></span>
              </button>
            ))}
          </div>
        )}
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
