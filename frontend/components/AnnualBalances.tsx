"use client";
// =============================================================================
// === frontend/components/AnnualBalances.tsx ===
// =============================================================================
// G41c (23 Des 2026): Cuti & Izin → «Sisa cuti». Everyone's cuti tahunan today and (a rule still coming) on its first
// day; click a row: where the number comes from (+ given, − taken, − gone, = left). Days only, so Staf HR sees it too.
// The numbers come from the same count as the phone, the form and the slip (backend/apps/leave/annual_list.py).

import { BalanceRow, BalancesPage, Ledger, ShortBalance, annualLeaveApi } from "@/lib/api/annualLeave";
import { readErrors } from "@/lib/api/hr";
import { Download, Loader2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

const SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const day = (iso: string) => { const [y, m, d] = iso.split("-").map(Number); return `${d} ${SHORT[m - 1]} ${y}`; };
const n = (x: number) => String(x).replace(".", ",");
const sub = { fontSize: 12, color: "var(--steel)" } as const;

function jarsText(b: ShortBalance): string {
  if (b.needs_opening) return "saldo awal belum diisi";
  if (b.not_yet) return "belum 12 bulan";
  return b.jars.map((j) => `cuti ${j.year} · s/d ${day(j.until)}`).join(" + ");
}

function Left({ b, year, green, compact }: { b: ShortBalance; year?: number; green?: boolean; compact?: boolean }) {
  // compact (G41c-2): the jar's year only, so a row stays two lines; the panel says until when
  const words = (compact && !b.not_yet && !b.needs_opening ? b.jars.map((j) => `cuti ${j.year}`).join(" + ") : jarsText(b))
                || (year ? `cuti ${year}` : "");
  return (
    <>
      <b className="mono" style={{ fontSize: 16, color: b.not_yet ? "var(--steel)" : green ? "var(--workshop)" : "var(--midnight)" }}>
        {n(b.left)}</b> <span style={sub}>hari</span>
      {words && <div style={sub}>{words}</div>}
    </>
  );
}

export default function AnnualBalances({ q }: { q: string }) {
  const [page, setPage] = useState<BalancesPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<BalanceRow | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    annualLeaveApi.balances().then((p) => { setPage(p); setError(null); }).catch((e) => setError(readErrors(e).summary));
  }, []);

  const rows = useMemo(() => {
    const words = q.trim().toLowerCase();
    return (page?.rows ?? []).filter((r) => !words || r.employee.full_name.toLowerCase().includes(words)
                                            || r.employee.employee_no.toLowerCase().includes(words));
  }, [page, q]);

  if (error) return <div className="card" style={{ color: "var(--danger)" }}>{error}</div>;
  if (!page) return <div style={{ padding: 24, color: "var(--steel)" }}><Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /></div>;

  const coming = page.coming;
  const zeroed = page.rows.find((r) => r.zeroed_on)?.zeroed_on;
  const download = async () => {
    setBusy(true);
    try { await annualLeaveApi.download(page.today); } catch (e) { setError(readErrors(e).summary); } finally { setBusy(false); }
  };

  return (
    <div className="split" style={{ display: "grid", gridTemplateColumns: open ? "minmax(0, 1fr) 440px" : "minmax(0, 1fr)", gap: 16, alignItems: "start" }}>
      <div className="card" style={{ padding: 0 }}>
        <div style={{ padding: "16px 20px", display: "flex", gap: 12, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
          <div>
            <div style={{ fontWeight: 800, color: "var(--midnight)", fontSize: 16 }}>Sisa cuti tahunan semua karyawan</div>
            <div style={{ fontSize: 12.5, color: "var(--steel)" }}>Per <b>{day(page.today)}</b>. Klik baris untuk melihat dari mana angkanya.</div>
          </div>
          <button className="btn-ghost" onClick={download} disabled={busy} style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Download size={15} />} Unduh Excel
          </button>
        </div>
        {coming && (
          <div style={{ margin: "0 20px 14px", padding: "10px 12px", borderRadius: 10, background: "var(--info-soft)",
                        border: "1px solid var(--info-line)", fontSize: 12.5, color: "var(--ink-soft)" }}>
            Aturan cuti baru mulai <b>{day(coming.date)}</b>.
            {coming.zero && (zeroed ? ` Sisa cuti lama sudah 0 sejak ${day(zeroed)} (mulai dari 0 untuk semua).`
                                     : " Sisa cuti lama tidak dibawa (mulai dari 0 untuk semua).")}
            {" "}Kolom «{day(coming.date)}» = sisa pada hari itu. SeeGaji hanya tahu cuti yang dicatat di SeeGaji.
          </div>
        )}
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead><tr>
              <th>Karyawan</th><th>Sisa hari ini</th><th>Dipakai {page.rows[0]?.year ?? ""}</th><th>Dipesan</th>
              {coming && <th>Mulai {day(coming.date)}</th>}<th>Berikutnya</th><th></th>
            </tr></thead>
            <tbody>
              {rows.map((r) => {
                const on = open?.employee.id === r.employee.id;
                const nxt = (coming && r.coming ? r.coming.next : r.next);
                const starts = r.not_yet && (!r.coming || r.coming.not_yet);
                return (
                  <tr key={r.employee.id} onClick={() => setOpen(on ? null : r)} style={{ cursor: "pointer",
                      ...(on ? { background: "#F2F7FB", boxShadow: "inset 3px 0 0 var(--marigold)" } : {}) }}>
                    <td>
                      <b>{r.employee.full_name}</b>
                      {starts && <span className="pill soon" style={{ marginLeft: 6 }}>Belum 12 bulan</span>}
                      {r.needs_opening && <span className="pill due" style={{ marginLeft: 6 }}>Saldo awal belum diisi</span>}
                      <div className="mono" style={sub}>{r.employee.employee_no}</div>
                    </td>
                    <td>{r.zeroed_on && !r.not_yet ? <><b className="mono" style={{ fontSize: 16 }}>0</b> <span style={sub}>hari</span>
                          <div style={sub}>sisa lama tidak dibawa</div></>
                        : <Left b={r} year={r.mode === "year" ? r.year : undefined} />}</td>
                    <td className="mono">{n(r.used)}</td>
                    <td className="mono">{r.booked ? n(r.booked) : "-"}</td>
                    {coming && <td>{r.coming ? <Left b={r.coming} green compact /> : "-"}</td>}
                    <td style={{ fontSize: 13 }}>
                      {starts ? `Mulai ${day(r.from_date)}` : nxt ? `+${n(nxt.days)} · ${day(nxt.date)}` : "-"}
                    </td>
                    <td style={{ color: "var(--action)", fontSize: 13, fontWeight: 700, whiteSpace: "nowrap" }}>Rincian →</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div style={{ padding: "12px 20px", ...sub }}>{rows.length} dari {page.rows.length} karyawan</div>
      </div>
      {open && <LedgerPanel row={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

const COLOR = { add: "var(--workshop)", use: "var(--steel)", lost: "var(--danger)", total: "var(--midnight)", info: "var(--steel)" };

function LedgerPanel({ row, onClose }: { row: BalanceRow; onClose: () => void }) {
  const [data, setData] = useState<Ledger | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setData(null);
    annualLeaveApi.ledger(row.employee.id).then((d) => { setData(d); setError(null); }).catch((e) => setError(readErrors(e).summary));
  }, [row.employee.id]);

  return (
    <div className="card" style={{ padding: 20, position: "sticky", top: 16, maxHeight: "calc(100vh - 32px)", overflowY: "auto" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <div>
          <div style={{ fontWeight: 800, color: "var(--midnight)", fontSize: 17 }}>{row.employee.full_name}</div>
          <div style={sub}>{row.employee.employee_no}{row.employee.join_date && ` · mulai bekerja ${day(row.employee.join_date)}`}</div>
        </div>
        <button aria-label="Tutup" onClick={onClose} style={{ background: "none", border: "none", color: "var(--steel)", padding: 4 }}><X size={18} /></button>
      </div>
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 10 }}>{error}</div>}
      {!data ? !error && <div style={{ padding: 16, color: "var(--steel)" }}><Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /></div> : (
        <>
          <div style={{ display: "grid", gridTemplateColumns: data.coming ? "1fr 1fr" : "1fr", gap: 10, margin: "14px 0" }}>
            <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 12px" }}>
              <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--steel)" }}>SISA HARI INI</div>
              <div className="display" style={{ fontSize: 22 }}>{n(data.left)} hari</div>
              <div style={sub}>{data.zeroed_on ? `0 sejak ${day(data.zeroed_on)}` : jarsText(data)}</div>
            </div>
            {data.coming && (
              <div style={{ background: "var(--workshop-lt)", borderRadius: 10, padding: "10px 12px", color: "#1E6B44" }}>
                <div style={{ fontSize: 11.5, fontWeight: 700 }}>{day(data.coming.date).toUpperCase()}</div>
                <div className="display" style={{ fontSize: 22, color: "#1E6B44" }}>{n(data.coming.left)} hari</div>
                <div style={{ fontSize: 12 }}>{jarsText(data.coming) || "aturan baru"}</div>
              </div>
            )}
          </div>
          <div className="label">Dari mana angkanya</div>
          {data.lines.map((l, i) => (
            <div key={i} style={{ display: "grid", gridTemplateColumns: "88px 52px 1fr", gap: 8, padding: "8px 6px",
                                   borderBottom: "1px solid #E6EDF2", fontSize: 13, opacity: l.later ? 0.6 : 1,
                                   ...(l.kind === "total" ? { background: "var(--paper)", borderRadius: 8, fontWeight: 800 } : {}) }}>
              <div style={{ color: "var(--steel)" }}>{l.date ? day(l.date) : ""}</div>
              <div className="mono" style={{ fontWeight: 800, color: COLOR[l.kind] }}>
                {l.days === null ? "" : l.kind === "total" ? `= ${n(l.days)}` : `${l.days > 0 ? "+" : "−"}${n(Math.abs(l.days))}`}
              </div>
              <div>{l.text}{l.later && <span style={{ color: "var(--steel)" }}> · akan datang</span>}</div>
            </div>
          ))}
          <div style={{ ...sub, marginTop: 10 }}>
            Yang paling dulu hangus dipakai paling dulu. Baris abu-abu belum terjadi (cuti yang dipesan, hari cuti berikutnya).
          </div>
        </>
      )}
    </div>
  );
}
