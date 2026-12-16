// =============================================================================
// === frontend/components/payroll/SlipTop.tsx ===
// G33-1 (16 Des 2026): the top of a pay slip: logo + "SLIP GAJI", then the company and whose slip it is. Used by the
// printed slip (/cetak/slip) and by the example in Profil perusahaan, so the example can never differ from the print.
// Put it inside <div className="slip"> with SLIP_TOP_CSS on the page. Without a logo it looks as it always did.
// =============================================================================
export interface SlipCompany { name: string; address: string; phone: string; logo: string | null }

export const SLIP_TOP_CSS = `
  .slip { width: 130mm; background: #fff; color: #111; border: 1px solid #013D5A; box-sizing: border-box;
          font-size: 9.5pt; line-height: 1.35; position: relative; }
  .slip .head { text-align: center; font-weight: 800; font-size: 11pt; padding: 6px 0; border-bottom: 1px solid #013D5A; letter-spacing: .04em; }
  .slip .head.logo { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 10px; padding: 3px 10px; }
  .slip .head img { max-height: 10.5mm; max-width: 42mm; justify-self: start; display: block;
                    -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .slip .top { display: flex; justify-content: space-between; gap: 10px; padding: 8px 10px; border-bottom: 1px solid #013D5A; }
  .slip .top td { vertical-align: top; }
  .slip .top td:nth-child(1), .slip .top td:nth-child(2) { white-space: nowrap; }
`;

export default function SlipTop({ company, period, employee }: {
  company: SlipCompany; period: string; employee: { full_name: string; position: string; employee_no: string };
}) {
  const colon = <td style={{ padding: "0 4px" }}>:</td>;
  return (
    <>
      {company.logo ? (
        <div className="head logo"><img src={company.logo} alt="" /><span>SLIP GAJI</span><span /></div>
      ) : (
        <div className="head">SLIP GAJI</div>
      )}
      <div className="top">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 700 }}>{company.name}</div>
          <div style={{ whiteSpace: "pre-line" }}>{company.address}</div>
          {company.phone && <div>Telp. {company.phone}</div>}
        </div>
        <table style={{ fontSize: "9pt", borderCollapse: "collapse" }}>
          <tbody>
            <tr><td>Periode</td>{colon}<td>{period}</td></tr>
            <tr><td>Karyawan</td>{colon}<td>{employee.full_name}</td></tr>
            <tr><td>Jabatan</td>{colon}<td>{employee.position || "-"}</td></tr>
            <tr><td>No. karyawan</td>{colon}<td>{employee.employee_no}</td></tr>
          </tbody>
        </table>
      </div>
    </>
  );
}
