"use client";
// =============================================================================
// === frontend/components/payroll/SlipPaper.tsx ===
// G42 (24 Des 2026): one printed pay slip, taken out of /cetak/slip unchanged so the worker's phone prints exactly
// the slip HR prints (same rows, same words, same layout). SLIP_PAPER_CSS = the slip's styles + print rules.
// =============================================================================
import SlipTop, { SLIP_TOP_CSS } from "@/components/payroll/SlipTop";                              // G33-1
import type { SlipBook } from "@/lib/api/payroll";

export function rp(value: string): string {
  return new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 }).format(Number(value));
}

function qty(q: string | null, unit: string): string {
  if (!q || !unit) return "";
  return `${Number(q).toLocaleString("id-ID")} ${unit}`;
}

const PRINT_CSS = `
  .sheet { display: flex; justify-content: center; gap: 8mm; margin: 0 auto 10mm; break-after: page; page-break-after: always; }
  .sheet:last-child { break-after: auto; page-break-after: auto; }
  .slip .body { padding: 8px 10px; }
  .slip .row { display: flex; gap: 6px; }
  .slip .row .l { flex: 1; } .slip .row .q { width: 70px; font-style: italic; color: #444; } .slip .row .a { width: 90px; text-align: right; }
  .slip .sum { display: flex; justify-content: space-between; font-weight: 700; border-top: 1px solid #111; margin-top: 2px; padding-top: 2px; }
  .slip .title { font-weight: 800; margin: 6px 0 2px; }
  .slip .net { display: flex; justify-content: space-between; align-items: center; font-weight: 800; margin-top: 10px; }
  .slip .net .box { background: #E3EAF0; border: 1px solid #013D5A; padding: 3px 10px; min-width: 110px; text-align: right; }
  .slip .red { color: #B42318; font-weight: 700; }
  .slip .sign { display: flex; justify-content: space-around; text-align: center; border-top: 1px solid #013D5A; padding: 8px 10px 10px; }
  .slip .sign .gap { height: 38px; }
  .slip .draft { position: absolute; top: 40%; left: 0; right: 0; text-align: center; font-size: 46pt; font-weight: 800;
                 color: rgba(180, 35, 24, .12); transform: rotate(-18deg); pointer-events: none; }
  @media print {
    body { background: #fff !important; }
    .no-print { display: none !important; }
    .sheet { margin: 0 auto; }
    .slip-page { padding: 0 !important; background: #fff !important; min-height: 0 !important; }
    .slip { border-color: #013D5A; }
  }
`;

export const SLIP_PAPER_CSS = SLIP_TOP_CSS + PRINT_CSS;

type Head = Pick<SlipBook, "company" | "run" | "place" | "signer">;

export default function SlipPaper({ book, slip: s }: { book: Head; slip: SlipBook["slips"][number] }) {
  return (
        <div className="slip">
          {book.run.draft && <div className="draft">DRAFT</div>}
          <SlipTop company={book.company} period={book.run.period} employee={s.employee} />
          <div className="body">
            <div className="title">PENERIMAAN</div>
            {s.earnings.map((l, n) => (
              <div key={`e${n}`} className="row"><span className="l">- {l.label}</span><span className="q">{qty(l.quantity, l.unit)}</span><span className="a">{rp(l.amount)}</span></div>
            ))}
            <div className="sum"><span>Total Penghasilan Bruto</span><span>{rp(s.gross)}</span></div>

            <div className="title">PENGURANGAN</div>
            {s.deductions.length === 0 && <div className="row"><span className="l">-</span></div>}
            {s.deductions.map((l, n) => (
              <div key={`d${n}`} className="row"><span className="l">- {l.label}</span><span className="q">{qty(l.quantity, l.unit)}</span><span className="a">({rp(l.amount)})</span></div>
            ))}
            <div className="sum"><span>Total Pengurangan</span><span>({rp(s.deductions_total)})</span></div>

            <div className="net"><span>TOTAL DITERIMA KARYAWAN</span><span className="box">{rp(s.net)}</span></div>
            {Number(s.company_tax ?? 0) > 0 && (                                                    /* G23-2 */
              <div className="row" style={{ marginTop: 4 }}>
                <span className="l">PPh 21 ditanggung perusahaan (tidak dipotong)</span><span className="a">{rp(s.company_tax!)}</span>
              </div>
            )}

            <div style={{ marginTop: 12 }}>
              <div className="row"><span className="l red">SISA PINJAMAN</span><span className="a red">{s.loan_balance ? rp(s.loan_balance) : "-"}</span></div>
              <div className="row"><span className="l red">SISA CUTI</span><span className="a red">{s.leave_left === null ? "-" : `${String(s.leave_left).replace(".", ",")} HARI`}</span></div>
            </div>
          </div>
          <div style={{ textAlign: "center", padding: "4px 0 2px" }}>
            {book.place ? `${book.place}, ` : ""}{book.run.pay_date}
          </div>
          <div className="sign">
            <div><div>Penerima</div><div className="gap" /><div>{s.employee.full_name}</div></div>
            <div><div>{book.company.name}</div><div className="gap" /><div>{book.signer}</div></div>
          </div>
        </div>
  );
}
