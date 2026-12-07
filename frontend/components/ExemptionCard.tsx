"use client";
// =============================================================================
// ExemptionCard — "Tidak wajib absen" on the Karyawan panel (G12i, 11 Nov 2026).
// For people paid every working day without tapping: off-site with no machine (DKCB: Marganda, "Kerja di
// Lobam") or a role that doesn't tap (sales). A dated period with a reason; saved straight away (not with the
// panel's Simpan), audited, and refused when it would change a locked payroll. Ending a period changes only
// the days after its new end, never a month already paid.
//
// G27-9 (7 Des 2026): one-day periods ("Tugas luar" from Perlu Tinjau, G17-3) can run to 20 a month for a
// logistics person (DKCB: Feny). They are grouped by month under one collapsed line ("Tugas luar 1 hari ·
// 19 hari"), each month collapsible again, each day a compact row with the same "Hapus (salah isi)". Real
// periods (more than one day, or open-ended) stay on top, always visible.
// =============================================================================
import { Exemption, exemptionApi } from "@/lib/api/exemptions";
import { readErrors } from "@/lib/api/hr";
import { todayISO } from "@/lib/format";
import { ChevronDown, ChevronRight, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
  "November", "Desember"];
const SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

function d(iso: string | null): string {
  if (!iso) return "seterusnya";
  const [y, m, day] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat("id-ID", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" })
    .format(new Date(Date.UTC(y, m - 1, day)));
}

/** "2026-11-25" → "25 Nov" (the month is in the group heading). */
function dayMonth(iso: string): string {
  const [, m, day] = iso.split("-").map(Number);
  return `${day} ${SHORT[m - 1]}`;
}

/** "2026-11" → "November 2026". */
function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
}

/** A one-day period: what "Tugas luar" in Perlu Tinjau creates. */
export function isOneDay(x: Exemption): boolean {
  return !!x.end && x.end === x.start;
}

/** One-day periods grouped by month, newest month first, days newest first. */
export function groupByMonth(items: Exemption[]): { month: string; items: Exemption[] }[] {
  const by = new Map<string, Exemption[]>();
  for (const x of items) {
    const ym = x.start.slice(0, 7);
    by.set(ym, [...(by.get(ym) ?? []), x]);
  }
  return [...by.entries()]
    .sort((a, b) => b[0].localeCompare(a[0]))
    .map(([month, xs]) => ({ month, items: xs.sort((a, b) => b.start.localeCompare(a.start)) }));
}

const linkBtn = { background: "none", border: "none", padding: 0, cursor: "pointer", fontSize: 13 } as const;

export default function ExemptionCard({ employeeId, onChanged }: {
  employeeId: string; onChanged: (current: Exemption | null) => void;
}) {
  const [list, setList] = useState<Exemption[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [start, setStart] = useState(todayISO());
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState("");
  const [ending, setEnding] = useState<string | null>(null);        // id of the period being ended
  const [removing, setRemoving] = useState<string | null>(null);    // id of the period about to be deleted
  const [endDate, setEndDate] = useState(todayISO());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [daysOpen, setDaysOpen] = useState(false);                  // G27-9: the "Tugas luar 1 hari" line
  const [monthsOpen, setMonthsOpen] = useState<Set<string>>(new Set());

  useEffect(() => {
    exemptionApi.list(employeeId).then((r) => setList(r.exemptions)).catch(() => setList([]));
    setDaysOpen(false);
    setMonthsOpen(new Set());
  }, [employeeId]);

  const apply = async (call: () => Promise<{ exemptions: Exemption[]; current: Exemption | null }>) => {
    setBusy(true);
    setError(null);
    try {
      const r = await call();
      setList(r.exemptions);
      onChanged(r.current);
      setAdding(false);
      setEnding(null);
      setRemoving(null);
      setReason("");
      setEnd("");
    } catch (err) {
      setError(readErrors(err).summary);
    } finally {
      setBusy(false);
    }
  };

  if (list === null) return null;
  const spin = { animation: "spin 1s linear infinite" };
  const periods = list.filter((x) => !isOneDay(x));
  const days = list.filter(isOneDay);
  const groups = groupByMonth(days);
  const toggleMonth = (ym: string) => setMonthsOpen((s) => {
    const n = new Set(s);
    if (n.has(ym)) n.delete(ym); else n.add(ym);
    return n;
  });

  const remove = (x: Exemption) => removing === x.id ? (
    <span style={{ fontSize: 13 }}>
      {isOneDay(x) ? "Hapus? Hari ini kembali dihitung dari tap." : "Hapus periode ini? Hari-harinya kembali dihitung dari tap."}{" "}
      <button onClick={() => apply(() => exemptionApi.remove(x.id))} disabled={busy}
              style={{ ...linkBtn, color: "var(--danger)", fontWeight: 700 }}>
        Ya, hapus
      </button>{" · "}
      <button onClick={() => setRemoving(null)} style={{ ...linkBtn, color: "var(--steel)" }}>Batal</button>
    </span>
  ) : (
    <button onClick={() => setRemoving(x.id)} style={{ ...linkBtn, color: "var(--steel)" }}>Hapus (salah isi)</button>
  );

  return (
    <div style={{ marginBottom: 12 }}>
      <label className="label">Tidak wajib absen</label>
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginBottom: 6 }}>
        Untuk karyawan yang bekerja di tempat tanpa mesin (mis. di proyek lain) atau yang memang tidak absen (mis. sales).
        Selama periode ini setiap hari kerja dihitung <b>hadir</b> (kode <b>DL</b> di Rekap): tanpa denda telat, tanpa lembur
        dan uang makan otomatis. Cuti tetap dicatat. Langsung tersimpan.
      </div>

      {list.length === 0 && !adding && <div style={{ fontSize: 13, color: "var(--steel)" }}>Tidak ada. Karyawan ini wajib absen.</div>}
      {periods.map((x) => (
        <div key={x.id} style={{ border: "1px solid var(--line)", borderRadius: 8, padding: "8px 10px", marginBottom: 6, fontSize: 13.5 }}>
          <div><b>{d(x.start)} – {d(x.end)}</b> · {x.reason}</div>
          {ending === x.id ? (
            <div style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 6, flexWrap: "wrap" }}>
              <span>Hari terakhir tidak wajib absen:</span>
              <input className="input" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} style={{ width: "auto" }} />
              <button className="btn-rust" disabled={busy || !endDate} onClick={() => apply(() => exemptionApi.update(x.id, { end: endDate }))}>
                {busy && <Loader2 size={14} style={spin} />} Simpan
              </button>
              <button className="btn-ghost" onClick={() => setEnding(null)}>Batal</button>
            </div>
          ) : (
            <div style={{ display: "flex", gap: 10, marginTop: 4 }}>
              {!x.end && <button onClick={() => { setEnding(x.id); setEndDate(todayISO()); }}
                                 style={{ ...linkBtn, color: "var(--rust)", fontWeight: 600 }}>
                Akhiri (sudah kembali absen)
              </button>}
              {remove(x)}
            </div>
          )}
        </div>
      ))}

      {days.length > 0 && (                                                                  /* G27-9 */
        <div style={{ border: "1px solid var(--line)", borderRadius: 8, marginBottom: 6, fontSize: 13.5 }}>
          <button onClick={() => setDaysOpen(!daysOpen)} aria-expanded={daysOpen}
                  style={{ ...linkBtn, fontSize: 13.5, width: "100%", display: "flex", alignItems: "center", gap: 6,
                           padding: "8px 10px", color: "inherit", textAlign: "left" }}>
            {daysOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
            <b>Tugas luar 1 hari</b>
            <span style={{ color: "var(--steel)" }}>· {days.length} hari{groups.length > 1 ? ` dalam ${groups.length} bulan` : ""}</span>
          </button>
          {daysOpen && groups.map((g) => {
            const open = monthsOpen.has(g.month);
            return (
              <div key={g.month} style={{ borderTop: "1px solid var(--line)" }}>
                <button onClick={() => toggleMonth(g.month)} aria-expanded={open}
                        style={{ ...linkBtn, fontSize: 13.5, width: "100%", display: "flex", alignItems: "center", gap: 6,
                                 padding: "7px 10px 7px 24px", color: "inherit", textAlign: "left" }}>
                  {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  <span style={{ fontWeight: 600 }}>{monthLabel(g.month)}</span>
                  <span style={{ color: "var(--steel)" }}>· {g.items.length} hari</span>
                </button>
                {open && g.items.map((x) => (
                  <div key={x.id} style={{ display: "flex", gap: 10, alignItems: "baseline", flexWrap: "wrap",
                                           padding: "5px 10px 5px 44px", borderTop: "1px dashed var(--line)" }}>
                    <b style={{ minWidth: 52 }}>{dayMonth(x.start)}</b>
                    <span style={{ flex: 1, minWidth: 140 }}>{x.reason.replace(/^Tugas luar:\s*/, "")}</span>
                    {remove(x)}
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}

      {adding ? (
        <div style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 10, background: "var(--paper)" }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 10px" }}>
            <div><label className="label">Mulai</label>
              <input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></div>
            <div><label className="label">Sampai (kosong = seterusnya)</label>
              <input className="input" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></div>
          </div>
          <label className="label" style={{ marginTop: 8 }}>Alasan</label>
          <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="mis. Kerja di Lobam, Sales lapangan" />
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <button className="btn-rust" disabled={busy || !start || reason.trim().length < 3}
                    onClick={() => apply(() => exemptionApi.create(employeeId, { start, end: end || null, reason }))}>
              {busy && <Loader2 size={14} style={spin} />} Simpan periode
            </button>
            <button className="btn-ghost" onClick={() => { setAdding(false); setError(null); }}>Batal</button>
          </div>
        </div>
      ) : (
        <button className="btn-ghost" onClick={() => { setAdding(true); setStart(todayISO()); }} style={{ fontSize: 13.5, marginTop: 4 }}>
          + Tambah periode tidak wajib absen
        </button>
      )}
      {error && <div style={{ color: "var(--danger)", fontSize: 13, marginTop: 6 }}>{error}</div>}
    </div>
  );
}
